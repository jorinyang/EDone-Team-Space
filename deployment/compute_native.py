"""Install the dedicated EDone gateway on the Ubuntu amd64 host from verified assets.

Run as root only on the designated host. This script never edits the EDone application,
the distribution packages, public listeners, or existing systemd units. It does not
accept operator terms, register a provider, or authorize a member.
"""
from pathlib import Path
import hashlib
import os
import pwd
import secrets
import subprocess
import time

ROOT = Path("/opt/edone-compute")
CONF = Path("/etc/edone-compute")
LIB = ROOT / "runtime/usr/lib/x86_64-linux-gnu"
PG = ROOT / "runtime/usr/lib/postgresql/18/bin"
REDIS = ROOT / "runtime/usr/bin/redis-server"
GATEWAY = ROOT / "sub2api"
PGDIR = Path("/var/lib/edone-pg/data")
UNITS = Path("/etc/systemd/system")
BINARY_SHA256 = "cee74fab0a1d5a424673792cda244d1816a8d1ad37684d8f1314fe0be4f58607"
NAMES = {"db": "edone-pg", "cache": "edone-kv", "gateway": "edone-gw"}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args, capture=False, sql=None):
    return subprocess.run(args, input=sql, text=True, stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.DEVNULL if sql else None, check=True).stdout


def file(path, data, mode=0o600, group=None):
    # Never overwrite the initial passwords, or a different site configuration.
    if path.exists() or path.is_symlink():
        require(path.is_file() and not path.is_symlink() and path.stat().st_uid == 0
                and path.stat().st_mode & 0o777 == mode and path.read_text() == data
                and (group is None or path.group() == group), f"unexpected existing {path}")
        return
    with path.open("x") as out:
        out.write(data)
        if group:
            os.fchown(out.fileno(), -1, pwd.getpwnam(group).pw_gid)
        os.fchmod(out.fileno(), mode)


def identity(name):
    home = Path("/var/lib") / name
    try:
        pw = pwd.getpwnam(name)
    except KeyError:
        require(not home.exists(), f"unexpected {home}")
        run("useradd", "--system", "--user-group", "--no-create-home", "--home-dir", home,
            "--shell", "/usr/sbin/nologin", name)
        pw = pwd.getpwnam(name)
    import grp
    require(pw.pw_shell == "/usr/sbin/nologin" and pw.pw_dir == str(home)
            and grp.getgrgid(pw.pw_gid).gr_name == name and 0 < pw.pw_uid < 1000, "unexpected service user")
    if not home.exists():
        run("install", "-d", "-o", name, "-g", name, "-m", "0700", home)
    require(home.resolve() == home and home.owner() == name and home.stat().st_mode & 0o777 == 0o700,
            f"unexpected state directory {home}")


def secrets_file(path, values):
    if not path.exists():
        file(path, "".join(f"{k}={v}\n" for k, v in values.items()))
    require(not path.is_symlink() and path.stat().st_uid == 0
            and path.stat().st_mode & 0o777 == 0o600, f"check {path}")
    saved = dict(line.split("=", 1) for line in path.read_text().splitlines() if line)
    require(set(values) <= saved.keys(), f"missing entries in {path}")
    return saved


def unit(which, command, memory, extra="", after=""):
    user = NAMES[which]
    body = f"""[Unit]
Description=EDone private compute {which}
After=network.target {after}
{('Wants=' + after) if after else ''}
StartLimitIntervalSec=300
StartLimitBurst=12

[Service]
User={user}
Group={user}
WorkingDirectory=/var/lib/{user}
UMask=0077
{extra}
ExecStart={command}
Restart=on-failure
RestartSec=6
TimeoutStopSec=90
MemoryMax={memory}
LimitNOFILE=32768
LimitCORE=0
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
RestrictSUIDSGID=true
CapabilityBoundingSet=
ReadWritePaths=/var/lib/{user}

[Install]
WantedBy=multi-user.target
"""
    file(UNITS / f"edone-compute-{which}.service", body, 0o644)


def wait(*cmd):
    for _ in range(90):
        if subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return
        time.sleep(1)
    raise SystemExit(f"{Path(cmd[0]).name} health check failed")


def main():
    import re
    require(os.getuid() == 0 and ROOT.resolve() == ROOT and ROOT.stat().st_uid == 0
            and not ROOT.stat().st_mode & 0o022 and (ROOT / ".edone-bootstrap").is_file(), "invalid root")
    os.umask(0o077)
    os.chdir(ROOT)
    with GATEWAY.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == BINARY_SHA256, "unexpected gateway")
    require(PG.is_dir() and REDIS.is_file(), "missing extracted packages")
    subprocess.run(["sha256sum", "--check", "--status", ROOT / "debs.sha256"],
                   check=True, cwd=ROOT / "debs")
    if not CONF.exists():
        run("install", "-d", "-m", "0711", CONF)
    require(CONF.resolve() == CONF and CONF.stat().st_uid == 0
            and CONF.stat().st_mode & 0o777 == 0o711, "unexpected configuration directory")
    for name in NAMES.values():
        identity(name)
    env = secrets_file(CONF / "gateway.env", {
        "DATA_DIR": "/var/lib/edone-gw", "SERVER_HOST": "127.0.0.1", "SERVER_PORT": "19326",
        "SERVER_MODE": "release", "RUN_MODE": "standard", "TZ": "Asia/Shanghai", "LOG_LEVEL": "warn",
        "LOG_OUTPUT_TO_FILE": "false", "DATABASE_HOST": "127.0.0.1", "DATABASE_PORT": "19324",
        "DATABASE_USER": "sub2api", "DATABASE_PASSWORD": secrets.token_hex(32),
        "DATABASE_DBNAME": "sub2api", "DATABASE_SSLMODE": "disable",
        "DATABASE_MAX_OPEN_CONNS": 20, "DATABASE_MAX_IDLE_CONNS": 4,
        "REDIS_HOST": "127.0.0.1", "REDIS_PORT": "19325", "REDIS_DB": 0,
        "REDIS_PASSWORD": secrets.token_hex(32), "REDIS_POOL_SIZE": 48, "REDIS_MIN_IDLE_CONNS": 2,
        "JWT_SECRET": secrets.token_hex(32), "TOTP_ENCRYPTION_KEY": secrets.token_hex(32),
        "SECURITY_URL_ALLOWLIST_ENABLED": "true", "SECURITY_URL_ALLOWLIST_ALLOW_PRIVATE_HOSTS": "false",
        "SECURITY_URL_ALLOWLIST_ALLOW_INSECURE_HTTP": "false",
        "SECURITY_URL_ALLOWLIST_UPSTREAM_HOSTS": "api.deepseek.com",
        "SECURITY_TRUST_FORWARDED_IP_FOR_API_KEY_ACL": "false", "GATEWAY_LOG_UPSTREAM_ERROR_BODY": "false",
        "NO_PROXY": "*", "no_proxy": "*",
    })
    require(env["SERVER_HOST"] == "127.0.0.1" and env["SERVER_PORT"] == "19326"
            and all(re.fullmatch("[0-9a-f]{64}", env[k]) for k in ("DATABASE_PASSWORD", "REDIS_PASSWORD")),
            "invalid private settings")
    setup = CONF / "bootstrap.env"
    admin = CONF / "operator.env"
    if not admin.exists():
        require(not PGDIR.exists() and not setup.exists(), "missing initial administrator settings")
        secrets_file(admin, {"AUTO_SETUP": "true", "ADMIN_EMAIL": "operator@edone.invalid",
                             "ADMIN_PASSWORD": "Ed1-" + secrets.token_urlsafe(30)})
    if not Path("/var/lib/edone-gw/.installed").exists():
        file(setup, admin.read_text())
    file(CONF / "redis.conf", f"""bind 127.0.0.1
protected-mode yes
port 19325
dir /var/lib/edone-kv
requirepass {env["REDIS_PASSWORD"]}
appendonly yes
appendfsync everysec
loglevel warning
maxmemory 128mb
maxmemory-policy noeviction
""", 0o640, "edone-kv")
    library = f"Environment=LD_LIBRARY_PATH={LIB}"
    unit("db", f"{PG}/postgres -D {PGDIR} -h 127.0.0.1 -p 19324 -k /run/edone-pg"
         " -c max_connections=48 -c shared_buffers=96MB -c jit=off -c log_min_error_statement=panic",
         "768M", library + "\nRuntimeDirectory=edone-pg\nRuntimeDirectoryMode=0700\nKillSignal=SIGINT")
    unit("cache", f"{REDIS} {CONF}/redis.conf", "320M", library)
    unit("gateway", GATEWAY, "1200M",
         f"EnvironmentFile={CONF}/gateway.env\nEnvironmentFile=-{setup}",
         "edone-compute-db.service edone-compute-cache.service")
    pg = ["runuser", "-u", "edone-pg", "--", "env", f"LD_LIBRARY_PATH={LIB}"]
    if not (PGDIR / "PG_VERSION").exists():
        run(*pg, PG / "initdb", "-D", PGDIR, "--auth-local=peer", "--auth-host=scram-sha-256",
            "--encoding=UTF8", "--locale=C.UTF-8", capture=True)
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "--now", "edone-compute-db", "edone-compute-cache")
    endpoint = ["-h", "/run/edone-pg", "-p", "19324", "-d", "postgres"]
    wait(*pg, PG / "pg_isready", *endpoint)
    psql = [*pg, PG / "psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", *endpoint]
    if not run(*psql, sql="SELECT 1 FROM pg_roles WHERE rolname='sub2api';", capture=True).strip():
        run(*psql, sql=f"CREATE ROLE sub2api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{env['DATABASE_PASSWORD']}';")
    if not run(*psql, sql="SELECT 1 FROM pg_database WHERE datname='sub2api';", capture=True).strip():
        run(*psql, sql="CREATE DATABASE sub2api OWNER sub2api;")
    require(run(*psql, sql="SELECT 1 FROM pg_roles WHERE rolname='sub2api' AND NOT rolsuper "
                "AND NOT rolcreatedb AND NOT rolcreaterole;", capture=True).strip() == "1", "unexpected role")
    run("systemctl", "enable", "--now", "edone-compute-gateway")
    probe = ["curl", "-fsS", "--noproxy", "*", "--max-time", "3", "http://127.0.0.1:19326/health"]
    wait(*probe)
    if setup.exists():
        require(Path("/var/lib/edone-gw/.installed").is_file(), "setup did not complete")
        setup.unlink()
        run("systemctl", "restart", "edone-compute-gateway")
        wait(*probe)
    print("Private gateway ready. Operator action is required before any upstream is connected.")


if __name__ == "__main__":
    main()
