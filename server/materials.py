"""Original files are immutable, private at creation and served only as attachments."""
from .core import *
from . import handoffs as h
import base64, binascii, io, zipfile, unicodedata

MAX_FILE=16*1024*1024
SIGNATURES={".pdf":b"%PDF-",".jpg":b"\xff\xd8\xff",".jpeg":b"\xff\xd8\xff",".png":b"\x89PNG\r\n\x1a\n"}
OFFICE={".docx":"word/document.xml",".xlsx":"xl/workbook.xml",".pptx":"ppt/presentation.xml"}
Encoded=Annotated[RawText,Field(min_length=4,max_length=22369624)]

def check_file(name,data):
    require(len(data)>0 and len(data)<=MAX_FILE,"文件为空或超过 16 MiB",413)
    require(not re.search(r'[/\\:<>"|?*\x00-\x1f]',name) and not name.startswith(".") and
            not any(unicodedata.category(x)=="Cf" for x in name) and len(name.encode())<=230,"请简化文件名，去掉路径与特殊字符",422)
    ext=Path(name).suffix.lower()
    if ext in SIGNATURES:
        require(data.startswith(SIGNATURES[ext]),"文件类型不符",422)
        if ext==".pdf":require(b"%%EOF" in data[-4096:],"PDF 文件不完整",422)
    elif ext in OFFICE:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names=set(z.namelist())
                require(len(names)<15000 and "[Content_Types].xml" in names and OFFICE[ext] in names and
                    not any("vbaproject" in p.lower() or "/activex/" in p.lower() for p in names)
                    and all(not e.flag_bits & 1 for e in z.infolist()),"只接受未加密且不含宏的 Office 文档",422)
        except (zipfile.BadZipFile,ValueError,RuntimeError,NotImplementedError):
            raise Problem(422,"无法识别此 Office 文档") from None
    elif ext in (".txt",".md",".csv"):
        try:body=data.decode("utf-8-sig")
        except UnicodeError:raise Problem(422,"文本文件需使用 UTF-8") from None
        require("\0" not in body,"请使用普通文本文件",422)
        h.confidential(body)
    else:raise Problem(422,"支持 PDF、DOCX、XLSX、PPTX、PNG、JPG、MD、TXT、CSV")
    h.confidential(name)

def path(sid,sha):return STATE/"handoffs"/sid/("asset-"+sha)
def meta(c,id):
    r=one(c.db,"SELECT filename,sha,size FROM materials WHERE session=?",(id,))
    if r and c.can("material.download"):r.update(url="/files/material/"+id)
    return r

@tool("material.upload","将单份原件与用途说明保存为私有素材卡。16 MiB 内 PDF、无宏 Office、PNG/JPEG 或 UTF-8 文本。MCP 需 agent、device，公开需另行确认 session.publish。",True,source_schema=True)
def upload(c,title:Title,filename:Title,body:h.Body,data_base64:Encoded,agent:h.Framework="文件素材",device:h.Device="Web"):
    c.need("session.register")
    try:data=base64.b64decode(data_base64,validate=True)
    except (binascii.Error,ValueError):raise Problem(422,"请传纯 Base64 数据") from None
    check_file(filename,data)
    used=scalar(c.db,"SELECT coalesce(sum(m.size),0) FROM materials m JOIN sessions s ON s.id=m.session WHERE s.owner=?",(c.uid,))
    require(used+len(data)<=1024**3,"个人素材文件已达 1 GiB，请联系管理员",413)
    sha=digest(data)
    r=h.register_session(c,title,body,kind="material",agent=agent,device=device)
    atomic(path(r["id"],sha),data)
    insert(c.db,"materials",dict(session=r["id"],filename=filename,size=len(data),sha=sha))
    return dict(r,material=dict(filename=filename,size=len(data),sha=sha))

@tool("material.download","获取可见素材卡的原件下载地址、文件名与摘要。下载需本人认证，撤回后团队无法再次获取。",False)
def download(c,id:Identifier):
    c.need("session.get")
    h.session(c,id)
    r=found(meta(c,id))
    f=path(id,r["sha"])
    require(f.is_file() and f.stat().st_size==r["size"] and digest(f.read_bytes())==r["sha"],"原件缺失或校验失败",503)
    return dict(id=id,filename=r["filename"],sha=r["sha"],size=r["size"],url="https://api.team.example.test"+r["url"])
