"""Run a disposable offline browser demo. No listener and no production auth bypass.

Usage: python -m demo.studio, or python -m demo.studio --shots=new-output
"""
from __future__ import annotations
import argparse,concurrent.futures,os,sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from .workspace import workspace,seed_ui

def go(page,view):
    from server import auth
    host,_,query=view.partition('?')
    page.goto('https://'+auth.HOSTS[host]+'/'+('?'+query if query else ''),wait_until="domcontentloaded")
    page.locator('main').wait_for(state='attached',timeout=5000)
    page.wait_for_function("!document.querySelector('main .loading')",timeout=6000)
    page.wait_for_timeout(450)

@contextmanager
def browser_demo(shots=False,executable=None):
    from playwright.sync_api import sync_playwright
    from fastapi.testclient import TestClient
    import httpx
    from unittest.mock import patch
    with workspace() as (C,owner,other):
        from server import auth,app
        if not (C.FRONTEND/'index.html').is_file():raise SystemExit('Build the web client first. See README.')
        ids=seed_ui(C,owner,other)
        sessions={domain:auth.open_login(owner.db,owner.uid,domain,'sample',C.now()+1800)
                  for domain in auth.WEB_HOSTS if domain!=auth.HOSTS['courses']}
        errors=[]
        def serve(route):
            req=route.request
            u=urlsplit(req.url)
            if u.scheme!='https' or u.netloc not in sessions:
                if req.is_navigation_request():
                    route.fulfill(status=200,content_type='text/html',body='<meta charset="utf-8"><p>External services and the separate course runtime are disabled in the offline preview.</p>')
                else:route.abort()
                return
            if u.path=='/sso/login':
                path=parse_qs(u.query).get('next',['/'])[0]
                route.fulfill(status=303,headers={'Location':auth.safe_next(path)})
                return
            if u.path!="/" and not u.path.startswith(('/api/','/assets/','/brand/','/files/','/case/','/show/','/.well-known/oauth-protected-resource')):
                route.fulfill(status=404,body="No external requests in a local demo.")
                return
            h={k:v for k,v in req.headers.items() if k in {'content-type','origin','x-edone-csrf','idempotency-key'}}
            h['cookie']=auth.COOKIE+'='+sessions[u.netloc]
            # Capture request bytes in the main Playwright thread.
            method,body=req.method,req.post_data_buffer
            def local():
                with TestClient(app.app,base_url='https://'+u.netloc,follow_redirects=False) as client:
                    return client.request(method,u.path+('?'+u.query if u.query else ''),headers=h,content=body)
            res=pool.submit(local).result(timeout=12)
            if res.status_code>=400:errors.append((u.path,res.status_code))
            route.fulfill(status=res.status_code,body=res.content,headers={k:v for k,v in res.headers.items() if k in {'content-type','content-disposition','cache-control','x-sha256'}})
        def isolated(*args,**kwargs):raise httpx.ConnectError("External services are disabled in the preview.")
        with concurrent.futures.ThreadPoolExecutor(3) as pool,sync_playwright() as pw,patch.object(httpx.HTTPTransport,'handle_request',isolated):
            browser=pw.chromium.launch(executable_path=executable,headless=shots,args=['--disable-background-networking','--disable-extensions','--disable-sync'])
            context=browser.new_context(viewport={'width':1440,'height':920},device_scale_factor=1,locale='zh-CN',
                         timezone_id='Asia/Shanghai',service_workers='block',reduced_motion='reduce',accept_downloads=False)
            context.route('**/*',serve)
            page=context.new_page()
            page.on('pageerror',lambda e:errors.append(str(e)[:100]))
            try:yield page,ids,errors
            finally:browser.close()

def screenshots(page,ids,errors,output):
    output.mkdir(parents=True,exist_ok=False)
    for slug,view in [('space','work'),('map','context'),('process','context?session='+ids['cards'][1]),
                       ('topic','context?topic='+ids['topic']),('library','kb'),('case','case'),('gallery','case?browse=1'),('minutes','kb?tab=minutes'),
                       ('projects','project'),('skills','ability'),('registry','mcp')]:
        go(page,view)
        if slug=='process':page.locator('.process-view').wait_for(timeout=5500)
        if page.evaluate('document.documentElement.scrollWidth>innerWidth'):errors.append((view,'overflow'))
        page.screenshot(path=output/(slug+'.png'),animations='disabled')
        print(slug,flush=True)
    if errors:raise RuntimeError(errors[:8])
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--shots',type=Path,help='Check the interface in headless mode and save synthetic screenshots to a new directory.')
    args=p.parse_args()
    with browser_demo(bool(args.shots),os.environ.get('EDONE_DEMO_CHROMIUM') or None) as (page,ids,errors):
        if args.shots:screenshots(page,ids,errors,args.shots)
        else:
            go(page,'work')
            print("Temporary demo · close the preview window to remove the generated data.")
            try:page.wait_for_event('close',timeout=1800_000)
            except Exception:
                if not page.is_closed():raise
if __name__=='__main__':main()
