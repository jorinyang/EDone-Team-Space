"""Fuse SAG-Wiki lexical and multi-hop results with the immutable source catalog.

This module is text-only. It never calls a model or stores the user's query.
"""
import re, unicodedata

def fold(value):
    return re.sub(r'[^a-z0-9\u3400-\u9fff]','',unicodedata.normalize('NFKC',value).casefold())

def tokens(q):
    parts=re.findall(r'[a-z0-9]+|[\u3400-\u9fff]+',unicodedata.normalize('NFKC',q).casefold())
    ignored={'怎么','如何','一下','我们','时候','什么','请问','有没有','有关','哪些','关于','几号','哪里','介绍','查找','这里','了解','帮我','帮忙','相关','是否'}
    terms=set()
    for p in parts:
        if len(p)<3 or p.isascii():terms.add(p)
        else:terms.update(p[i:i+2] for i in range(len(p)-1))
    return (terms-ignored) or terms

def coverage(features,value):
    return sum(1 for a in features if a in value)/max(len(features),1)

def source_group(title):
    # Preserve versions in the catalog. Present a different source before another file with the same title.
    title=re.sub(r'^[Ff]\d+[_\- ]','',title)
    title=re.sub(r'\s*[（(]\d+[)）]$','',title)
    return fold(title)

def score(q,terms,r):
    title=fold(r["name"]);path=fold(r.get("path",""));head=fold(r.get("heading",""))
    passage=fold(r.get('excerpt',''))
    if not q:return 0
    matches=1 if q==title else .74 if q in title else 0
    points=matches+coverage(terms,title)*.71+coverage(terms,head)*.14+coverage(terms,passage)*.22+coverage(terms,path)*.15
    if len(q)>=3 and q in passage:points+=.15
    if re.search('日期|时间|日程|安排|何时|什么时候|几号|哪天|排期|几点',q):
        if re.search('日程表|日期表|正式日程|时间安排|议程表|活动安排|排期',title):points+=.32
        if re.search('相册|照片|花絮',title):points-=.20
    if re.search('讲师|分工|人员|人时|谁讲',q) and re.search('讲师|分工|复盘|排期|手册',title):points+=.14
    if re.search('复盘|培训总结|执行结果|回顾',q) and re.search('复盘|结项|总结',title):points+=.15
    if re.search('课纲|大纲',q) and re.search('课纲|大纲',title):points+=.12
    if '备份' not in q and re.search(r'wpp_backup|\.wppsnapshot|[/ ]备份',r.get('path','')+'/'+r['name'],re.I):points-=.31
    if re.match(r'^[Ff]\d+[_\- ]',r["name"]):points-=.14
    if title.isdigit() and not q.isdigit():points-=.22
    if r.get('format') in ('zip','skill') and not re.search('zip|skill|完整包|打包|脚本|技能',q):points-=.10
    if r.get('quality') in ('仅元数据','钉钉入口'):points-=.08
    return points

def merge(query,batches,limit):
    """One result per SHA, one leading result per normalized title. Preserve evidence line anchors."""
    q=fold(query);terms=tokens(query)
    buckets={}
    for kind,weight,items in batches:
        for pos,r in enumerate(items):
            if not r:continue
            key=r.get('sha') or r['id']
            row=buckets.setdefault(key,dict(record=None,rank={},value=-999.0))
            contribution=weight/(1.0+pos/7.0)
            row['rank'][kind]=max(contribution,row['rank'].get(kind,0))
            value=score(q,terms,r)
            if r.get('start_line'):value+=.06
            # Multiple chunks within one document must not crowd out other sources.
            if value+.4*contribution>row['value']:
                row.update(record=r,value=value+.4*contribution)
    def ranking(entry):
        return entry['value']+sum(entry['rank'].values())*.6,entry['record'].get('updated',0)
    first=[];later=[];seen=set()
    for row in sorted(buckets.values(),key=ranking,reverse=True):
        r=row['record'];name=source_group(r['name'])
        dest=later if name in seen else first
        seen.add(name)
        dest.append(r)
    return (first+later)[:limit]
