"""Compile the business map to one offline page without a server, SDK or web font."""
import argparse, json, re
from pathlib import Path
root=Path(__file__).resolve().parent

def read(name):
    return (root/name).read_text(encoding='utf-8').strip()

def build(manual=False):
    records=json.loads(read('journeys.json'))
    assert len(set(r['id'] for r in records))==len(records)
    for row in records:
        assert len(row["steps"])>1 and row["shape"]
        for step in row['steps']:
            assert step['act'] and step['op']
            if 'dest' in step:
                assert step['dest'] in {'skills','services','oss','contest','catering','tokens','memory','incoming','outgoing','removals','collab'} and 'ref' not in step
            elif 'entry' in step:
                assert step['entry'] in {'mine','keys','team','models'} and 'ref' not in step
            else:
                assert re.fullmatch(r'\d\d\.\d+',step['ref'])
            assert not step["go"] or any(q["id"]==step["go"] for q in records)
    assert sum(r["group"]=="协作全景" for r in records)==1
    data=json.dumps(records,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    js='\n'.join(('const PAIRED='+str(manual).lower()+';', 'const ROUTES='+data+';',read('sketches.js'),read('structure.js'),read('atlas.js')))
    assert '</script' not in js.lower() and '</style' not in read('atlas.css')
    return read('template.html').replace('/* INLINE_CSS */',read('atlas.css')).replace('/* INLINE_JS */',js)+'\n'

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    p.add_argument('--manual',action='store_true',help='include links to the accompanying chapter player')
    args=p.parse_args()
    html=build(args.manual)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(html.encode('utf8'))
    print(args.output.name,len(html.encode('utf8')),'bytes')
