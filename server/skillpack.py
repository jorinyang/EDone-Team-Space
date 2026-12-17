"""Offline-only Skill package inspection. No extraction to the host or script execution."""
from __future__ import annotations
import base64, hashlib, io, json, mimetypes, re, stat, tarfile, unicodedata, zipfile
from pathlib import PurePosixPath
from urllib.parse import quote

import yaml

MAX_BYTES = 16 * 1024 * 1024
MAX_FILES = 512
EXCLUDE = {".git", "__MACOSX", ".DS_Store", "__pycache__", "node_modules", ".venv", ".idea"}
SECRET = re.compile(rb"(?i)(?:\bLTAI[A-Za-z0-9]{15,}|\bed_[a-zA-Z0-9_-]{43}(?![a-zA-Z0-9_-])|sk-(?:proj-)?[A-Za-z0-9_-]{23,}|-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY|(?:accesskeysecret|appsecret|bearer|password|api_key|token)\s*[:= ]\s*['\"]?[a-z0-9/+_.-]{24,})")
KEYFILE = re.compile(r"(?i)(?:^|/)(?:\.env(?:\..*)?|id_rsa|id_ed25519|\.npmrc|\.netrc|credentials?\.json|[^/]+\.(?:key|pem|pfx|p12))$")
EXEC = {".dll", ".scr", ".exe", ".so", ".dylib", ".msi", ".lnk", ".com", ".chm", ".sys", ".jar", ".vbs"}
SCRIPT = {".py", ".ps1", ".sh", ".cmd", ".bat", ".ts", ".js", ".mjs", ".cjs", ".rb", ".php", ".bash"}
RESERVED = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$",re.I)
sha = lambda data: hashlib.sha256(data).hexdigest()

def check(ok, error):
    if not ok:
        raise ValueError(error)

def safe_path(path: str) -> str:
    check(0 < len(path) <= 600 and unicodedata.normalize("NFC", path) == path, "请规范文件名")
    check(not re.search(r'[\\:\x00-\x1f\x7f*?"<>|\u202a-\u202e\u2066-\u2069]',path), "文件名含非法字符")
    for p in path.split("/"):
        check(p and p not in (".","..") and not p.endswith((".", " ")) and
              not RESERVED.fullmatch(p) and len(p.encode()) <= 240, "包含不安全的文件路径")
    return path

def zip_members(z:zipfile.ZipFile, multi=False):
    seen, total = set(), 0
    check(len(z.filelist) <= (12000 if multi else MAX_FILES*3), "压缩包条目过多")
    for info in z.infolist():
        if info.is_dir() or set(info.filename.split("/")) & EXCLUDE:
            continue
        name = safe_path(info.filename)
        check(not stat.S_ISLNK(info.external_attr >> 16) and not info.flag_bits & 1,"不支持链接或加密文件")
        check(name.casefold() not in seen,"含同名文件")
        seen.add(name.casefold())
        check(info.file_size <= max(1024*1024,info.compress_size*400), "压缩比例过高")
        total += info.file_size
        check(total <= MAX_BYTES*(10 if multi else 1), "解压后超过大小限制")
        yield name, z.read(info)

def parse_md(data:bytes):
    check(len(data) <= 1048576, "SKILL.md 不能大于 1 MiB")
    raw = data.decode("utf-8-sig").replace("\r\n","\n")
    match = re.match(r"\A---[ \t]*\n(.+?)\n---[ \t]*(?:\n|$)",raw,re.S)
    check(match and len(match[1]) <= 32768, "SKILL.md 需要 YAML 头部")
    front = match[1]
    for token in yaml.scan(front,Loader=yaml.SafeLoader):
        check(not isinstance(token,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken,yaml.tokens.TagToken)), "不支持 YAML 引用或标签")
    node=yaml.compose(front,Loader=yaml.SafeLoader)
    check(isinstance(node,yaml.nodes.MappingNode),"头部格式错误")
    names=[k.value for k,_ in node.value]
    check(len(names)==len(set(names)),"头部字段重复")
    info = yaml.safe_load(front)
    check(isinstance(info,dict) and all(isinstance(k,str) for k in info),"头部应为键值对")
    json.dumps(info,allow_nan=False)
    name=info.get("name")
    check(isinstance(name,str) and len(name)<=64 and bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",name)), "名称必须是小写英文、数字与连字符，最长 64 个字符")
    check(isinstance(info.get("description"),str) and 0 < len(info["description"].strip())<=1024,"请填写 1–1024 字的 description")
    check(raw[match.end():].strip(),"SKILL.md 缺少使用说明")
    return info

def validate(files:dict):
    check("SKILL.md" in files and len(files)<=MAX_FILES, "需要 SKILL.md，最多 512 份文件")
    check(sum(map(len,files.values())) <= MAX_BYTES, "能力包总大小超过 16 MiB")
    check(len(set(n.casefold() for n in files))==len(files),"文件名冲突")
    for name,data in files.items():
        safe_path(name)
        check(not set(name.split("/")) & EXCLUDE, "请移除缓存与依赖目录")
        check(not KEYFILE.search(name) and not SECRET.search(data), "检测到疑似凭证，请脱敏后上传")
        check(PurePosixPath(name).suffix.lower() not in EXEC and not data.startswith((b"MZ\x90",b"\x7fELF")), "不接收可执行二进制")
    return parse_md(files["SKILL.md"])

def read_package(data:bytes, filename:str):
    check(len(data)<=MAX_BYTES+65536,"文件过大")
    if filename.lower().endswith(".md"):
        files={"SKILL.md":data}
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files=dict(zip_members(z))
        roots=[n[:-8] for n in files if n.split("/")[-1]=="SKILL.md"]
        check(len(roots)==1, "每次提交一份 Skill，请检查 SKILL.md 的位置")
        root=roots[0]
        check(all(n.startswith(root) for n in files), "请将文件放在同一技能目录下")
        files={n[len(root):]:v for n,v in files.items()}
    validate(files)
    return files

def make_zip(files):
    # Use stable timestamps for byte-identical repeated downloads.
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        for name in sorted(files):
            item=zipfile.ZipInfo(name,(2020,1,1,0,0,0))
            item.external_attr=0o100644<<16
            z.writestr(item,files[name],compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()

def manifest(files):
    meta=validate(files)
    entries=[{"name":name,"digest":"sha256:"+sha(data),"size":len(data)}
             for name,data in sorted(files.items())]
    digest=sha(json.dumps(entries,sort_keys=True,separators=(",",":")).encode())
    return {"id":digest[:24],"digest":digest, "name":meta["name"],"description":meta["description"],
            "frontmatter":meta,"script":any(PurePosixPath(n).suffix.lower() in SCRIPT for n in files),
            "size":sum(map(len,files.values())),"files":entries}

def protocol_skill(meta):
    prefix="skill://edone/"+meta["id"]+"/"+meta["name"]+"/"
    return {"uri":prefix+"SKILL.md","frontmatter":meta["frontmatter"],
            "resources":[{"uri":prefix+quote(r["name"],safe="/-._~"),"digest":r["digest"],"size":r["size"]}
                         for r in meta["files"]]}

def resource(uri, data):
    mime=mimetypes.guess_type(uri)[0] or "application/octet-stream"
    result={"uri":uri,"mimeType":mime}
    if mime.startswith('text/') or mime in ('application/json','application/yaml','application/javascript'):
        try:return {**result,"text":data.decode('utf8')}
        except UnicodeError:pass
    return {**result,"blob":base64.b64encode(data).decode('ascii')}
