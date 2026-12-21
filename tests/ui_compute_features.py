"""Browser tests against local synthetic accounts only. No external requests."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

from server import auth, core as C
from server.app import app
from test_compute import provision, set_policy, mock_gateway
from test_compute_guard import protect, USD


def test_station_ui(users,mock_gateway,tmp_path,monkeypatch):
    monkeypatch.setattr(auth,"rate",auth.Limiter())
    monkeypatch.setenv("EDONE_COMPUTE_COURSES","1")
    admin,member,other=users
    console,_=provision(admin,member)
    set_policy(console,member.db,member.uid,apps=["center","courses"])
    protect(admin.db,C.now(),160*USD)
    folder=tmp_path/"knowledge"
    folder.mkdir(exist_ok=True)
    with sqlite3.connect(folder/"catalog.sqlite") as cat:
        cat.executescript("""
          CREATE TABLE build(k TEXT,v TEXT);
          CREATE TABLE docs(id TEXT,category TEXT,teacher TEXT,format TEXT,restricted INTEGER, updated INTEGER);
        """)
    cat.close()
    engine=os.environ.get("EDONE_COMPUTE_BROWSER","chromium")
    shots=Path(os.environ.get("EDONE_COMPUTE_SHOTS",tmp_path/"shots"))
    shots.mkdir(exist_ok=True,parents=True)
    errors=[]
    quotes=[]
    with ThreadPoolExecutor(4) as pool,sync_playwright() as pw:
        browser=getattr(pw,engine).launch(headless=True,executable_path=os.getenv("EDONE_COMPUTE_BROWSER_PATH"))

        def local(route):
            req=route.request
            url=urlsplit(req.url)
            if url.scheme!="https" or url.netloc not in auth.HOST_SET:
                errors.append(("Unexpected host",url.netloc))
                route.abort()
                return
            headers={k:v for k,v in req.all_headers().items() if k in {
                "content-type","origin","x-edone-csrf","idempotency-key","cookie","accept"}}
            if "cookie" not in headers:
                cookies=req.frame.page.context.cookies(req.url)
                headers["cookie"]="; ".join(c["name"]+"="+c["value"] for c in cookies)
            payload,method=req.post_data_buffer,req.method
            path=url.path+("?"+url.query if url.query else "")
            if path.endswith("/quote"):
                quotes.append(json.loads(payload))
            def fetch():
                h=TestClient(app,base_url="https://"+url.netloc,follow_redirects=False)
                try:
                    return h.request(method,path,headers=headers,content=payload)
                finally:
                    h.close()
            res=pool.submit(fetch).result(timeout=30)
            if res.status_code>=400 and not (path.startswith("/api/compute/") and res.status_code in (429,403)):
                errors.append((path,res.status_code,res.text[:140]))
            keep={k:v for k,v in res.headers.items() if k in {"content-type","content-security-policy",
                  "cache-control","x-content-type-options","content-disposition"}}
            route.fulfill(status=res.status_code,headers=keep,body=res.content)

        def page_for(person,small=False):
            ctx=browser.new_context(viewport={"width":390,"height":844} if small else {"width":1440,"height":1000},
                locale="zh-CN",color_scheme="dark" if small else "light",timezone_id="Asia/Shanghai",
                service_workers="block",reduced_motion="reduce")
            for site in ("work","kb","context","project"):
                host=auth.HOSTS[site]
                cookie=auth.open_login(person.db,person.uid,host,"test-"+person.uid,C.now()+3600)
                ctx.add_cookies([dict(name=auth.COOKIE,value=cookie,domain=host,path="/",
                                 sameSite="Lax",secure=True,httpOnly=True)])
            ctx.route("**/*",local)
            page=ctx.new_page()
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_default_timeout(9000)
            return page

        def btn(page,label):
            return page.get_by_role("button",name=label,exact=True)

        def visit(page,host,path):
            page.goto("https://"+auth.HOSTS[host]+path)

        def snap(page,label):
            page.mouse.move(2,2)
            page.evaluate("document.fonts.ready")
            page.screenshot(path=shots/(engine+"-station-"+label+".png"),animations="disabled")
            overflow=page.evaluate("""() => Array.from(document.querySelectorAll(
            'html,main,.sheet-body,.sheet-footer,.compute-assist,.assist-budget,.cc-charts,.topbar'
            )).filter(el=>el.scrollWidth>el.clientWidth+2).map(el=>[el.className,el.scrollWidth,el.clientWidth])""")
            assert not overflow,(label,overflow)

        p=page_for(member)
        try:
            visit(p,"kb","/?tab=mine")
            btn(p,"上传与清洗").click()
            doc=BytesIO()
            with ZipFile(doc,"w",compression=ZIP_DEFLATED) as z:
                z.writestr("[Content_Types].xml","<Types/>")
                z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                           '<w:body><w:p><w:r><w:t>课程材料  内容重复  内容重复</w:t></w:r></w:p></w:body></w:document>')
            p.get_by_label("选择知识库原件").set_input_files(dict(name="培训资料.docx",
                mimeType="application/vnd.openxmlformats-officedocument.wordprocessingml.document",buffer=doc.getvalue()))
            field=p.get_by_label("素材正文",exact=True)
            expect(field).to_have_value("课程材料  内容重复  内容重复")
            snap(p,"upload")
            assert not mock_gateway
            btn(p,"清洗文字").click()
            expect(btn(p,"确认发送")).to_be_enabled()
            assert quotes and all(set(q)=={"size","model"} for q in quotes)
            assert not mock_gateway
            p.get_by_label("核对发送内容",exact=True).fill("仅选中的片段")
            expect(btn(p,"确认发送")).to_be_enabled()
            snap(p,"quote")
            btn(p,"确认发送").click()
            expect(btn(p,"替换本页草稿")).to_be_visible()
            assert len(mock_gateway)==1
            assert json.loads(mock_gateway[0].content)["messages"][1]["content"]=="仅选中的片段"
            btn(p,"替换本页草稿").click()
            expect(field).to_have_value("83")
            btn(p,"恢复清洗前文字").click()
            expect(field).to_have_value("课程材料  内容重复  内容重复")
            field.fill("已核对的教学材料")
            p.get_by_role("checkbox").last.check()
            btn(p,"保存到我的素材").click()
            p.locator("button.doc-row").filter(has_text="培训资料").first.click()
            expect(p.locator("dialog")).to_contain_text("已核对的教学材料")
            rec=C.one(member.db,"SELECT id,owner,published FROM sessions WHERE kind='material'")
            assert rec["owner"]==member.uid and rec["published"] is None
            assert C.scalar(member.db,"SELECT count(*) FROM materials")==1
            visit(p,"context","/?session="+rec["id"]+"&view=list")
            btn(p,"识别上下文").click()
            expect(btn(p,"确认发送")).to_be_enabled()
            btn(p,"确认发送").click()
            expect(p.locator(".compute-assist")).to_contain_text("本次用量")
            snap(p,"context")
            assert len(mock_gateway)==2
            visit(p,"work","/compute")
            btn(p,"功能").click()
            expect(p.locator(".cc-split")).to_contain_text("知识库")
            expect(p.locator(".cc-split")).to_contain_text("上下文")
            expect(p.locator(".cc-log")).to_have_count(2)
            snap(p,"ledger")
            set_policy(console,member.db,member.uid,day_requests=2)
            btn(p,"试用").click()
            p.locator("#cc-play textarea").fill("已达到上限")
            btn(p,"发送").click()
            expect(p.locator("#cc-play [role=alert]")).to_contain_text("个人今日请求已达上限")
            p=page_for(member,True)
            visit(p,"kb","/?tab=mine")
            btn(p,"上传与清洗").click()
            p.get_by_label("素材正文",exact=True).fill("测试个人限额")
            btn(p,"清洗文字").click()
            expect(p.locator(".compute-assist [role=alert]")).to_contain_text("个人今日请求已达上限")
            expect(p.locator(".compute-assist [role=alert]")).to_contain_text("北京时间")
            expect(p.locator(".compute-assist [role=alert]")).to_be_in_viewport(ratio=1)
            snap(p,"blocked")
            set_policy(console,member.db,member.uid,day_requests=10)
            btn(p,"重新检查").click()
            expect(btn(p,"确认发送")).to_be_enabled()
            snap(p,"mobile")
            p.keyboard.press("Escape")
            expect(p.get_by_label("素材正文",exact=True)).to_have_value("测试个人限额")
            assert len(mock_gateway)==2
            p=page_for(admin)
            visit(p,"work","/compute?tab=team")
            expect(p.locator("[role=alert]")).to_contain_text("80%")
            btn(p,"团队用量").click()
            expect(p.locator("[role=alert]")).to_contain_text("最近 7 天")
            snap(p,"admin")
            p=page_for(other,True)
            visit(p,"kb","/?tab=mine")
            btn(p,"算力助手").click()
            expect(p.locator(".compute-assist [role=alert]")).to_contain_text("尚未开通")
            assert not C.scalar(member.db,"SELECT count(*) FROM compute_keys")
            assert len(mock_gateway)==2
            assert not errors,errors
        except Exception:
            p.screenshot(path=shots/(engine+"-station-failed.png"),animations="disabled")
            if errors:print("UI errors",errors[:4])
            raise
        finally:
            browser.close()
