"""Bounded extraction of the original text of a single contributed file."""
from __future__ import annotations
from pathlib import Path
import io, re, subprocess, tempfile, zipfile, shutil
from xml.etree import ElementTree as ET
from .core import Problem, require

MAX_TEXT=2_000_000
MAX_XML=16*1024*1024
MAX_ROWS=16000

def xml(z,name):
    meta=z.getinfo(name)
    require(meta.file_size<=MAX_XML,"Office XML 过大，请拆分后上传",413)
    raw=z.read(meta)
    # Office parts must be UTF-8, without entities or DTDs. Never follow relationships.
    require(b"\0" not in raw and not re.search(br"<!\s*(DOCTYPE|ENTITY)",raw,re.I)
            and not re.search(br"<\?xml[^>]*encoding\s*=\s*['\"](?!utf-8['\"])",raw,re.I),
            "请使用无外部实体的标准 Office 格式",422)
    return ET.fromstring(raw)

def _strings(node):
    return ''.join(v.text or '' for v in node.iter() if v.tag.split('}')[-1]=='t')

def _col(ref,index):
    m=re.fullmatch(r"([A-Z]{1,3})[0-9]{1,8}",ref)
    if not m:return index
    n=0
    for x in m[1]:n=n*26+ord(x)-64
    return n-1

def _table(z,names):
    strings=[]
    if 'xl/sharedStrings.xml' in names:
        strings=[_strings(x) for x in xml(z,'xl/sharedStrings.xml').findall('{*}si')]
    total=0
    for path in sorted((n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)),
                       key=lambda n:int(re.search(r'\d+',n)[0])):
        idx=int(re.search(r'\d+',path)[0])
        for rn,row in enumerate(xml(z,path).iterfind('.//{*}row'),1):
            total+=1
            require(total<=MAX_ROWS,'表格超过 16,000 行，请按工作表拆分',413)
            data=[]
            for cell in row.findall('{*}c'):
                v=cell.findtext('{*}v') or ''
                if cell.get('t')=='s':v=strings[int(v)]
                elif cell.get('t')=='inlineStr':v=_strings(cell)
                if not v:continue
                idx_col=_col(cell.get('r',''),len(data))
                require(idx_col<256 and len(data)<256,"表格有效列超过 256 列",413)
                data.extend(['']*max(0,idx_col-len(data)))
                data.append(v.replace('\n',' ').replace('\t',' '))
            if data:yield f'表 {idx} · 第 {row.get("r",rn)} 行','\t'.join(data)

def _office(data,ext):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names=set(z.namelist())
        require(len(z.infolist())==len(names)<=5000 and sum(v.file_size for v in z.infolist())<=80*1024*1024,
                'Office 文件包含过多内容或重复条目',413)
        if ext=='.xlsx':
            yield from _table(z,names)
        elif ext=='.docx':
            for i,node in enumerate(xml(z,"word/document.xml").iterfind('.//{*}p'),1):
                yield f'段落 {i}',_strings(node)
        else:
            for p in sorted((p for p in names if re.fullmatch(r'ppt/slides/slide\d+\.xml',p)),
                            key=lambda p:int(re.search(r'\d+',p)[0])):
                text='\n'.join(_strings(el) for el in xml(z,p).iterfind('.//{*}p'))
                yield '幻灯片 '+re.search(r'\d+',p)[0],text

def _sections(data,ext):
    if ext in ('.md','.csv','.txt'):
        yield '原文',data.decode('utf-8-sig')
    elif ext in ('.docx','.xlsx','.pptx'):
        yield from _office(data,ext)
    elif ext=='.pdf':
        exe=shutil.which('pdftotext')
        require(bool(exe),'此服务器暂时不能提取 PDF，请改用文本版',503)
        with tempfile.TemporaryFile() as dest:
            run=subprocess.run([exe,'-q','-layout','-enc','UTF-8','-','-'],input=data,stdout=dest,
                               stderr=subprocess.DEVNULL,timeout=15,check=False)
            require(run.returncode==0,'无法读取 PDF，请解密或另存为普通 PDF 后再试',422)
            require(dest.tell()<=MAX_TEXT*4,'PDF 正文过大，请拆分',413)
            dest.seek(0)
            for n,page in enumerate(dest.read().decode('utf8').split('\f'),1):yield f'第 {n} 页',page

def extract(data,filename):
    blocks=[];at=1;count=0
    try:
        for mark,raw in _sections(data,Path(filename).suffix.lower()):
            raw=raw.replace('\r\n','\n').replace('\r','\n').replace('\0','')
            if not raw.strip():continue
            count+=len(raw)
            require(count<=MAX_TEXT,'正文超过 200 万字，请按章节拆分',413)
            for pos in range(0,len(raw),16000):
                value=raw[pos:pos+16000]
                end=at+value.count('\n')
                blocks.append((mark if not pos else f'{mark} · 续 {pos//16000}',value,at,end))
                at=end+1
                require(len(blocks)<=MAX_ROWS,'段落过多，请拆分上传',413)
    except Problem:raise
    except (ET.ParseError,UnicodeError,KeyError,IndexError,RuntimeError,ValueError,OverflowError,
            zipfile.BadZipFile,NotImplementedError,subprocess.SubprocessError,OSError) as exc:
        raise Problem(422,'文档格式异常或无法完成文字提取，请检查文件') from exc
    return blocks
