"""Private same-host backup for the native EDone gateway. Never restores over live data.

Run as root on the dedicated host. Use --check ID to verify a saved copy and
read the complete database archive through pg_restore, without connecting to a DB.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile

from compute_native import CONF, PG, LIB, UNITS, NAMES, ROOT, require

VAULT=Path("/var/backups/edone-compute")
GW=Path("/var/lib/edone-gw")
SOURCES=[*(CONF/name for name in ("gateway.env","operator.env","service.env","channels.json","redis.conf")),
         GW/".installed",GW/"config.yaml",ROOT/"debs.sha256",
         *(UNITS/f"edone-compute-{name}.service" for name in NAMES)]
OVERRIDES=[UNITS/f"edone-{site}.service.d/30-compute.conf" for site in ("web","courses")]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def pgtool(command,*args,destination):
    subprocess.run(["runuser","-u","edone-pg","--","env",f"LD_LIBRARY_PATH={LIB}",PG/command,*args],
                   check=True,cwd="/",stdin=subprocess.DEVNULL,stdout=destination)


def check(snapshot):
    require(snapshot.resolve()==snapshot and snapshot.is_dir() and snapshot.stat().st_uid==0
            and not snapshot.stat().st_mode&0o077,"unexpected backup directory")
    manifest=snapshot/"manifest.json"
    require(not manifest.is_symlink() and manifest.stat().st_uid==0, "unexpected manifest")
    files=json.loads(manifest.read_text())
    names={str(s.relative_to("/")) for s in SOURCES} | {"gateway.dump"}
    require(names <= files.keys() <= (names | {str(x.relative_to("/")) for x in OVERRIDES}),"backup contents")
    for name,expected in files.items():
        path=snapshot/name
        require(path.resolve()==path and path.is_file() and path.stat().st_uid==0 and
                not path.stat().st_mode&0o077 and digest(path)==expected, "backup verification failed")
    # The dump stays private to root. Feed an open descriptor to the unprivileged reader.
    with (snapshot/"gateway.dump").open("rb") as src:
        subprocess.run(["runuser","-u","edone-pg","--","env",f"LD_LIBRARY_PATH={LIB}",
                        PG/"pg_restore","--no-owner","--no-privileges","--file=-"],
                       cwd="/",stdin=src,stdout=subprocess.DEVNULL,check=True)
    return digest(manifest)


def create():
    sid=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")+secrets.token_hex(3)
    require(not (VAULT/sid).exists(), "backup already exists")
    with tempfile.TemporaryDirectory(dir=VAULT) as t:
        tmp=Path(t)
        stage=tmp/"set"
        stage.mkdir()
        paths=[*SOURCES,*(s for s in OVERRIDES if s.exists())]
        files={}
        for p in paths:
            name=str(p.relative_to("/"))
            require(p.resolve()==p and p.is_file() and p.owner()==("edone-gw" if p.parent==GW else "root")
                    and not p.stat().st_mode&0o022,"unexpected source file")
            out=stage/name
            out.parent.mkdir(parents=True,exist_ok=True)
            with os.fdopen(os.open(p,os.O_NOFOLLOW|os.O_RDONLY|os.O_NONBLOCK),"rb") as stream:
                st=os.fstat(stream.fileno())
                require(stat.S_ISREG(st.st_mode) and st.st_size<1024*1024,"unexpected configuration size")
                out.write_bytes(stream.read(1024*1024))
            files[name]=digest(out)
        with (stage/"gateway.dump").open("xb") as out:
            pgtool("pg_dump","-h","/run/edone-pg","-p","19324","-d","sub2api","--format=custom",
                   "--no-owner","--no-privileges",destination=out)
        require(all(digest(p)==files[str(p.relative_to("/"))] for p in paths),"configuration changed")
        files["gateway.dump"]=digest(stage/"gateway.dump")
        (stage/"manifest.json").write_text(json.dumps(files,sort_keys=True))
        check(stage)
        os.rename(stage,VAULT/sid)
    return sid


if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("--check",metavar="ID")
    opt=args.parse_args()
    require(os.geteuid()==0, "run as root")
    os.umask(0o077)
    VAULT.mkdir(exist_ok=True)
    require(VAULT.resolve()==VAULT and VAULT.stat().st_uid==0 and not VAULT.stat().st_mode&0o077,
            "check private vault")
    sid=opt.check if opt.check is not None else create()
    require(re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{6}",sid),"unexpected backup id")
    print(json.dumps({"snapshot":sid,"sha256":check(VAULT/sid),"checked":True}))
