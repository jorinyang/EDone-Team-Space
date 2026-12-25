"""Browser acceptance for 算力中心. Run explicitly with pytest after web build.

Each browser request is intercepted and sent to the local ASGI app with synthetic
accounts. The model edge is a stub by default. A separate opt-in test exercises
the same flow via the loopback gateway from compute_live.
"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect
import pytest

from server import core as C, auth
from server.app import app
from test_compute import mock_gateway
from test_compute_direct import MODEL, SECRET, URL, provider, synthetic_dns
from compute_live import synthetic

ROOT="https://work.team.example.test"
CENTER=ROOT+"/compute"


def exercise(users, tmp_path, model, engine="chromium", *, direct=False):
    admin,member,other=users
    shots=Path(os.environ.get("EDONE_COMPUTE_SHOTS",tmp_path/"render"))
    shots.mkdir(parents=True,exist_ok=True)
    errors=[]
    assert (C.FRONTEND/"index.html").is_file(), "Build the web app first"
    with ThreadPoolExecutor(4) as pool,sync_playwright() as pw:
        browser=getattr(pw,engine).launch(headless=True,executable_path=os.getenv("EDONE_COMPUTE_BROWSER_PATH"))

        def serve(route):
            req=route.request
            url=urlsplit(req.url)
            if url.scheme!="https" or url.netloc!="work.team.example.test":
                errors.append(("out-of-scope",url.netloc))
                route.abort()
                return
            headers={k:v for k,v in req.all_headers().items() if k in {
                "content-type","origin","x-edone-csrf","idempotency-key","cookie","accept"}}
            # WebKit can omit Cookie in the intercepted request headers. Use
            # only the cookies the current isolated context has for this URL.
            if "cookie" not in headers:
                cookies=req.frame.page.context.cookies(req.url)
                headers["cookie"]="; ".join(c["name"]+"="+c["value"] for c in cookies)
            payload=req.post_data_buffer
            method=req.method
            path=url.path+("?"+url.query if url.query else "")
            def local():
                http=TestClient(app,base_url=ROOT,follow_redirects=False)
                try:
                    return http.request(method,path,headers=headers,content=payload)
                finally:
                    http.close()
            res=pool.submit(local).result(timeout=25)
            if res.status_code>=400:errors.append((path,res.status_code,res.json().get("error")))
            keep={k:v for k,v in res.headers.items() if k in {"content-type","content-security-policy",
                  "cache-control","x-content-type-options","content-disposition"}}
            route.fulfill(status=res.status_code,headers=keep,body=res.content)

        def login(c,theme="light"):
            context=browser.new_context(viewport={"width":1410,"height":1000},locale="zh-CN",
                color_scheme=theme,timezone_id="Asia/Shanghai",service_workers="block")
            session=auth.open_login(c.db,c.uid,"work.team.example.test","family-"+c.uid,C.now()+3600)
            context.add_cookies([dict(name=auth.COOKIE,value=session,domain="work.team.example.test",path="/",
                                      sameSite="Lax",secure=True,httpOnly=True)])
            context.route("**/*",serve)
            page=context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror",lambda e:errors.append(str(e)))
            return page

        def btn(page,label):
            return page.get_by_role("button",name=label,exact=True)
        def line(page,label):
            return page.locator(".cc-line").filter(has_text=label).first
        def snap(page,name):
            expect(page.locator(".toasts")).to_have_count(0,timeout=6000)
            page.mouse.move(1,1)
            page.evaluate("document.fonts.ready")
            overflow=page.evaluate("""() => Array.from(document.querySelectorAll('html,main,.cc-page,.cc-content,.cc-line,.sheet-body,.cc-fields,.cc-meter,.cc-intro,.cc-model,.cc-bars,.cc-split,.cc-url')).filter(e=>e.scrollWidth>e.clientWidth+2).map(e=>[e.className,e.scrollWidth,e.clientWidth])""")
            if overflow:
                page.screenshot(path=shots/(engine+"-"+name+"-overflow.png"),animations="disabled")
                diagnostics=page.evaluate("""() => Array.from(document.querySelectorAll('.sheet-body,.sheet-body *')).filter(e=>e.getBoundingClientRect().right>innerWidth-16 || e.scrollWidth>e.clientWidth+2).slice(0,14).map(e=>[e.tagName,e.className,e.clientWidth,e.scrollWidth,e.getBoundingClientRect().right])""")
                raise AssertionError((name,overflow,diagnostics))
            assert not page.locator(".cc-secret").count()
            page.screenshot(path=shots/(engine+"-"+name+".png"),full_page=True,animations="disabled")
        def submit(page,label):
            btn(page,label).click()
            expect(page.get_by_role("dialog")).to_have_count(0)

        a=login(admin)
        a.goto(ROOT)
        nav=a.locator("nav").get_by_role("link",name="算力中心")
        expect(nav).to_have_attribute("href","/compute")
        nav.click()
        expect(a).to_have_url(CENTER)
        expect(a).to_have_title("算力中心 · EDone Team Space")
        diagram='/compute/flows#compute'
        expect(a.get_by_role("link",name="协作流程图",exact=True)).to_have_attribute("href",diagram)
        btn(a,"使用说明").click()
        expect(a.get_by_role("link",name="查看算力中心协作流程图")).to_have_attribute("href",diagram)
        a.keyboard.press("Escape")
        btn(a,"配置模型").click()
        btn(a,"价格换算").click()
        a.locator(".cc-price-form select").select_option("deepseek:deepseek-flash")
        expect(a.locator(".cc-quotes")).to_contain_text("¥0.018")
        expect(a.locator(".cc-quotes")).to_contain_text("¥0.036")
        a.get_by_label("其中缓存命中").fill("4000")
        expect(a.locator(".cc-quotes")).to_contain_text("¥0.02816")
        snap(a,"deepseek")
        a.locator(".cc-price-form select").select_option("openai:gpt-5.4-mini")
        expect(a.locator(".cc-price")).to_contain_text("6.7060")
        a.locator(".cc-price-form select").select_option("aliyun:qwen3.5-plus")
        a.get_by_label("总输入（含缓存）").fill("128001")
        expect(a.locator(".cc-quotes")).to_contain_text("128K–256K")
        a.keyboard.press("Escape")
        btn(a,"添加模型").click()
        if direct:
            expect(btn(a,"API 直连")).to_have_attribute("aria-pressed","true")
            address=a.locator("input[name=base_url]")
            secret=a.locator("input[name=api_key]")
            expect(secret).to_have_attribute("type","password")
            address.fill(URL)
            expect(btn(a,"读取模型列表")).to_be_disabled()
            secret.fill(SECRET)
            btn(a,"读取模型列表").click()
            chooser=a.get_by_label("从服务商选择模型")
            expect(chooser).to_be_visible()
            snap(a,"direct-add")
            chooser.select_option(model)
            address.fill(URL+"/v1")
            expect(secret).to_have_value("")
            expect(chooser).to_have_count(0)
            expect(a.locator("input[name=id]")).to_have_value("")
            secret.fill(SECRET)
            btn(a,"读取模型列表").click()
        else:
            btn(a,"Sub2API 通道").click()
            if model=="gpt-4o":a.locator("#cc-model select").first.select_option("demo")
            btn(a,"读取通道模型").click()
            chooser=a.get_by_label("从通道选择模型")
        expect(chooser).to_be_visible()
        if chooser.locator("option").filter(has_text=model).count():
            chooser.select_option(value=model)
        else:
            # A gateway may omit a routable legacy model from its default catalog.
            a.get_by_placeholder("如 deepseek-chat").fill(model)
        a.get_by_label("显示名称",exact=True).fill("课堂演示模型")
        a.locator("select[name=provider]").select_option("openai")
        expect(btn(a,"保存模型")).to_be_disabled()
        a.locator("select[name=pricing]").select_option("manual")
        for k,v in dict(input="1",output="4",read="0.02",write="1",long_write="1").items():
            a.locator("input[name=price_"+k+"]").fill(v)
        submit(a,"保存模型")
        expect(line(a,"课堂演示模型")).to_be_visible()
        if direct:
            assert SECRET not in a.content()
            assert not a.evaluate("s=>JSON.stringify([localStorage,sessionStorage]).includes(s)",SECRET)
            a.set_viewport_size({"width":390,"height":844})
            line(a,"课堂演示模型").click()
            expect(secret).to_have_value("")
            expect(address).to_have_value(URL+"/v1")
            btn(a,"读取模型列表").click()
            expect(a.locator("#cc-model [role=status]")).to_contain_text("包含当前模型")
            snap(a,"direct-edit-mobile")
            secret.fill("synthetic-rotated-provider-key")
            expect(btn(a,"保存模型")).to_be_disabled()
            a.get_by_label("我已确认数据处理范围",exact=False).check()
            submit(a,"保存模型")
            a.set_viewport_size({"width":1410,"height":1000})
        btn(a,"团队管理").click()
        line(a,"全团队").click()
        a.get_by_label("启用全团队").check()
        a.locator("input[name=month_fen]").fill("3.50")
        submit(a,"保存设置")
        expect(line(a,"全团队")).to_contain_text("已启用")
        line(a,"课堂运行").click()
        a.get_by_label("启用课堂运行").check()
        a.locator("#cc-policy select").select_option(model)
        submit(a,"保存设置")
        expect(line(a,"课堂运行")).to_contain_text("已启用")
        line(a,member.user["name"]).click()
        a.get_by_label("开通个人算力").check()
        a.locator("#cc-policy").get_by_label("个人工具").check()
        a.locator("#cc-policy").get_by_label("课堂运行").check()
        a.locator(".cc-choices input").check()
        a.locator("input[name=day_fen]").fill("0.29")
        a.locator("input[name=week_fen]").fill("1.23")
        snap(a,"policy")
        submit(a,"保存设置")
        expect(line(a,member.user["name"])).to_contain_text("已开通")
        snap(a,"team")
        b=login(member)
        b.goto(CENTER)
        expect(btn(b,"团队管理")).to_have_count(0)
        expect(b.locator(".cc-meters")).to_contain_text("¥0.29")
        expect(b.locator(".cc-meters")).to_contain_text("¥1.23")
        btn(b,"价格换算").click()
        expect(b.locator(".cc-quotes")).to_contain_text("¥0.018")
        b.keyboard.press("Escape")
        btn(b,"试用").click()
        b.locator("textarea").fill("演示提问")
        btn(b,"发送").click()
        expect(b.locator(".cc-reply p")).to_have_text("ok" if direct else "83")
        b.locator("dialog .sheet-footer").get_by_text("关闭").click()
        expect(b.locator(".cc-log").first).to_contain_text("成功")
        b.locator(".cc-log").first.click()
        expect(b.locator(".cc-details")).to_contain_text("人民币用量")
        expect(b.locator(".cc-details")).to_contain_text("缓存命中")
        snap(b,"details")
        b.keyboard.press("Escape")
        snap(b,"personal")
        btn(b,"个人密钥").click()
        b.locator("details summary").click()
        expect(b.locator(".cc-code pre")).to_contain_text("EDONE_API_KEY")
        snap(b,"connection")
        btn(b,"创建个人密钥").click()
        b.get_by_label("名称",exact=True).fill("演示设备")
        btn(b,"创建密钥").click()
        expect(b.locator(".cc-secret")).to_be_visible()
        value=b.locator(".cc-secret").inner_text()
        assert value.startswith("sk-edc-")
        btn(b,"已保存，关闭").click()
        expect(line(b,"演示设备")).to_be_visible()
        assert value not in b.content()
        assert not b.evaluate("s=>JSON.stringify([localStorage,sessionStorage]).includes(s)",value)
        btn(b,"撤销").click()
        submit(b,"确认撤销")
        expect(line(b,"演示设备")).to_have_count(0)
        b.get_by_label("显示已失效").check()
        expect(line(b,"演示设备")).to_contain_text("已撤销")
        btn(b,"我的算力").click()
        b.set_viewport_size({"width":390,"height":844})
        b.emulate_media(color_scheme="dark")
        expect(b.locator(".cc-page")).to_be_visible()
        expect(btn(b,"试用")).to_be_visible()
        snap(b,"mobile")
        btn(b,"价格换算").click()
        snap(b,"price-mobile")
        b.keyboard.press("Escape")
        b.set_viewport_size({"width":320,"height":740})
        snap(b,"small")
        a.set_viewport_size({"width":390,"height":844})
        snap(a,"team-mobile")
        btn(a,"团队用量").click()
        btn(a,"时段").click()
        expect(a.locator(".cc-split")).to_contain_text("不分时")
        expect(a.locator(".cc-log").first).to_contain_text(member.user["name"])
        snap(a,"usage-mobile")
        a.goto(CENTER+"?tab=models")
        btn(a,"价格换算").click()
        a.locator(".cc-price-form select").select_option("deepseek:deepseek-flash")
        snap(a,"deepseek-mobile")
        a.keyboard.press("Escape")
        c=login(other)
        c.goto(CENTER+"?tab=team")
        expect(c.get_by_text("个人算力尚未开通")).to_be_visible()
        expect(btn(c,"团队管理")).to_have_count(0)
        assert member.user["name"] not in c.locator("main").inner_text()
        browser.close()
    assert not errors,errors


def test_ui_synthetic(users,mock_gateway,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_COMPUTE_COURSES","1")
    exercise(users,tmp_path,"test-model",os.getenv("EDONE_COMPUTE_BROWSER","chromium"))


def test_ui_direct(users,provider,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_COMPUTE_COURSES","1")
    exercise(users,tmp_path,MODEL,os.getenv("EDONE_COMPUTE_BROWSER","chromium"),direct=True)
    assert [req.method for req in provider]==["GET","GET","GET","POST"]
    assert provider[-1].headers["Authorization"]=="Bearer synthetic-rotated-provider-key"


def test_ui_loopback(users,synthetic,tmp_path,monkeypatch):
    monkeypatch.setenv("EDONE_COMPUTE_COURSES","1")
    exercise(users,tmp_path,"gpt-4o",os.getenv("EDONE_COMPUTE_BROWSER","chromium"))


def test_ui_compute_handbook(tmp_path):
    from handbook import build
    engine=os.getenv("EDONE_COMPUTE_BROWSER","chromium")
    shots=Path(os.environ.get("EDONE_COMPUTE_SHOTS",tmp_path/"render"))
    shots.mkdir(parents=True,exist_ok=True)
    errors=[]
    with sync_playwright() as pw:
        browser=getattr(pw,engine).launch(headless=True,executable_path=os.getenv("EDONE_COMPUTE_BROWSER_PATH"))
        page=browser.new_page(viewport={"width":1440,"height":1000},reduced_motion="reduce",
                              color_scheme="light",locale="zh-CN")
        page.set_default_timeout(5000)
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.route("**/*",lambda r:r.fulfill(content_type="text/html; charset=utf-8",body=build.build())
                   if r.request.url.split("#")[0]==CENTER+"/flows" else r.abort())
        page.goto(CENTER+"/flows#meeting")
        f=page
        def shot(name):
            page.mouse.move(0,0)
            page.screenshot(path=shots/(engine+"-diagram-"+name+".png"),animations="disabled")
        expect(f.locator("#stage [data-i]")).to_have_count(23)
        expect(f.locator("#stage")).to_contain_text("模型 API")
        assert not f.locator("#related").evaluate("e=>Array.from(e.childNodes).some(n=>n.nodeType===3&&n.textContent.trim())")
        shot("overview")
        f.locator('#stage [data-i="22"]').click()
        f.locator("#facts .jump").click()
        expect(f.locator("#title")).to_have_text("算力中心")
        expect(f.locator("#stage [data-i]")).to_have_count(9)
        shot("compute")
        for i,entry in enumerate(("mine","keys","mine","mine","team","team","models","mine","mine")):
            f.locator(f'#stage [data-i="{i}"]').click()
            if i==0:
                expect(f.locator("#facts")).to_contain_text("上传与清洗")
                expect(f.locator("#facts")).to_contain_text("识别上下文")
            if i==5:expect(f.locator("#facts")).to_contain_text("按元设置")
            if i==7:expect(f.locator("#facts")).to_contain_text("高峰价")
            if i==8:expect(f.locator("#facts")).to_contain_text("人民币费用")
            expect(f.locator("#facts .goto")).to_have_attribute("href",
                "/compute?tab="+entry)
            expect(f.locator("#facts .goto")).to_have_attribute("target","_top")
        f.locator("#arch").click()
        expect(f.locator('#stage svg [data-hub="compute"]')).to_have_attribute("aria-pressed","true")
        expect(f.locator("#line")).to_contain_text("Sub2API")
        expect(f.locator("#facts .links button")).to_have_count(4)
        shot("architecture")
        f.locator("#facts .jump").click()
        expect(f.locator("#stage [data-i]")).to_have_count(9)
        f.locator('#stage [data-i="2"]').click()
        f.locator("#facts .jump").click()
        expect(f.locator("#title")).to_have_text("课堂")
        f.locator('#stage [data-i="3"]').click()
        f.locator("#facts .jump").click()
        expect(f.locator("#title")).to_have_text("算力中心")
        page.emulate_media(color_scheme="dark")
        page.set_viewport_size({"width":390,"height":844})
        f.locator('#nodes [data-i="6"]').click()
        expect(f.locator('#stage [data-i="6"]')).to_be_in_viewport()
        expect(f.locator('#chapters [data-route="compute"]')).to_be_in_viewport()
        assert f.locator("html").evaluate("h=>h.scrollWidth<=h.clientWidth+1")
        shot("mobile")
        f.locator("#alternate").click()
        expect(f.locator("#line")).to_contain_text("额度")
        page.set_viewport_size({"width":1440,"height":1000})
        page.goto(CENTER+"/flows#compute/7/info")
        expect(f.locator("#facts")).to_contain_text("私有网关")
        f.locator("#theme").click()
        expect(f.locator("html")).to_have_class("light")
        shot("gateway")
        browser.close()
    assert not errors,errors
