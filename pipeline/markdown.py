"""Create an isolated workspace from reviewed UTF-8 Markdown. No network or embeddings.

The input directory layout is contributor/category/title.md. Optional metadata
lives in adjacent title.json, never in YAML supplied by an untrusted document.
A new destination is required. The program will not overwrite a live catalog.
"""
import argparse,json,hashlib,os
from pathlib import Path
from . import catalog
from server.skillpack import SECRET

MAX=4*1024*1024
def check(condition,reason):
    if not condition:raise ValueError(reason)
def write(path,data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    path.write_text(catalog.join(data),encoding="utf8")
def compile_folder(source,target):
    check(source.is_dir() and not source.is_symlink(),"Provide a local content directory.")
    check(not target.exists() and not target.is_symlink(),"Choose an unused output path.")
    source=source.resolve()
    check(source not in target.resolve().parents,"Output must live outside the input tree.")

    prepared=[]
    for file in sorted(source.glob('*/*/*.md')):
        check(file.is_file() and all(not p.is_symlink() for p in (file,file.parent,file.parent.parent))
              and source in file.resolve().parents,"Only regular files inside the content root are accepted.")
        author,kind,title=file.relative_to(source).parts
        check(kind in ('案例','课程','方法论'),"Choose 案例, 课程 or 方法论 for the category.")
        check(0<file.stat().st_size<=MAX and len(title)<=140 and len(author)<=80,"Invalid document name or size.")
        raw=file.read_bytes()
        body=raw.decode('utf-8-sig')
        check(body.strip() and '\0' not in body,"Each document needs non-empty UTF-8 text.")
        sid='doc_'+hashlib.sha256(file.relative_to(source).as_posix().encode()).hexdigest()[:20]
        sha=hashlib.sha256(raw).hexdigest()
        path=file.with_suffix('.json')
        meta={}
        if path.exists():
            check(path.is_file() and not path.is_symlink() and path.stat().st_size<=24000 and source in path.resolve().parents,"Invalid metadata sidecar.")
            meta=json.loads(path.read_text(encoding='utf-8-sig'))
            check(isinstance(meta,dict) and set(meta)<={'company','industry','role','stage','featured','summary','kind','boundary','title'}
                  and all(isinstance(v,str) for v in meta.values()),"Unexpected case metadata.")
        check(not SECRET.search(raw+catalog.join(meta).encode()+file.relative_to(source).as_posix().encode()),
              "Possible credential detected. Inspect the export before indexing.")
        record=dict(id=sid,sha=sha,size=len(raw),name=file.stem,path=[author,kind],source='',
                    updated=int(file.stat().st_mtime*1000),format='md',original_format='md',thumb=0,restricted=0)
        prepared.append((record,raw,body,meta))
    check(prepared,"No contributor/category/*.md files found.")
    target.mkdir(mode=0o700,parents=True,exist_ok=False)
    evidence=target/'evidence'
    for row,raw,body,meta in prepared:
        sha=row['sha']
        p=target/'blobs'/sha[:2]/sha
        p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not p.exists():p.write_bytes(raw)
        write(evidence/'text'/(sha+'.json'),dict(sha=sha,phase='markdown',chars=len(body),sections=[['正文',body]]))
        if meta:write(evidence/'cases'/(row['id']+'.json'),meta)
    write(evidence/'catalog.json',[r for r,*_ in prepared])
    write(evidence/'abilities.json',{})
    write(evidence/'quarantine.json',[])
    catalog.compile(evidence,target/'knowledge')
    return len(prepared)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    opts=parser.parse_args()
    if os.name!='nt':os.umask(0o077)
    compile_folder(opts.input,opts.output)
