"""Offline four-person workspace. Run in a fresh process after building web/.

The browser has no route to the network. Real FastAPI endpoints run through
TestClient with independent short-lived logins and a disposable SQLite store.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

PERSONAS = {"owner": "负责人 · 青禾", "proposal": "方案 · 知远",
            "demo": "演示 · 小满", "reviewer": "复核 · 立秋"}
ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def sandbox():
    if "server.core" in sys.modules:
        raise RuntimeError("Use a fresh Python process for the disposable workspace.")
    with tempfile.TemporaryDirectory(prefix="edone-collab-") as folder:
        root = Path(folder)
        os.environ.update(EDONE_ROOT=str(root / "data"), EDONE_DOMAIN="team.example.test",
                          EDONE_BIN=str(root / "bin"), EDONE_SYNC_DIR=str(root / "sync"),
                          EDONE_FRONTEND=str(ROOT / "web/dist"), EDONE_COLLAB="1",
                          DING_ADMIN="sample-owner", DING_KEY="sample-app", DING_CORP="sample-corp",
                          DING_SECRET="disabled")
        for name in ("EDONE_MCP_TOKEN", "EDONE_YSCOT_SECRET"):
            os.environ.pop(name, None)
        from server import app, auth, core as C

        C.init()
        assert C.STATE.resolve().is_relative_to(root.resolve())
        with C.connection() as db:
            persons = {k: C.Context(db, auth.ensure_user(db, dict(userid="sample-" + k, name=v.split(" · ")[-1])))
                       for k, v in PERSONAS.items()}
            yield C, persons


def seed(C, people):
    owner = people["owner"]

    def send(tool, **arguments):
        return C.dispatch(owner, tool, arguments)

    def passage(title, text):
        draft = send("kb.prepare", filename=title+".md",
                     data_base64=base64.b64encode(text.encode()).decode("ascii"))
        doc = send("kb.submit", upload_id=draft["upload_id"], scope="team", confirm=True, confirm_team=True,
                   details=dict(draft["suggested"], title=title, source="合成样例", category="方法论",
                                version="1", license="允许团队复用"))
        return {"id": doc["id"], "part": 1}

    project = send("project.create", title="星舟 · 交付口径核对", progress=30)
    send("collab.configure", project=project["id"], lead=owner.uid,
         enabled=True, generation=0, confirmed=True)
    src = send("collab.capture", host="DSH", device="项目电脑", title="交付复盘 · 订单签收口径",
               source_key=C.digest("synthetic-intake"), confirmed=True, events=[
                   dict(kind="user", text="先用发货日计算交付完成情况，核对 MX-02。"),
                   dict(kind="assistant", text="初稿按发货单汇总。"),
                   dict(kind="correction", text="更正。以足量签收为准。部分签收或缺少凭证都要列为待核。"),
                   dict(kind="constraint", text="MX-02 订购 100 件，签收 60 件。不要虚构剩余凭证。"),
                   dict(kind="failure", text="按发货日标记完成会忽略未签收的数量。"),
                   dict(kind="next", text="分别交付说明和演示，各自列出差额与验证办法。")])
    refs = [passage("签收标准", "按订单的明细行核对凭证。分批交货时，按实际签收数量累计。"),
            passage("差额处理", "将订单数量减去已签收数量。存在正差额时，保留待核记录和跟进人。")]
    goal = dict(project=project["id"], title="订单签收复核与交付演示",
                purpose="给客户一份规则说明和一份可核对的表格。逐项列出订单、应收、已收、差额和判定依据。",
                source=src["id"], version=src["version"], sha=src["sha"], include=[2],
                corrections=[dict(by=3, previous=1, resolution="只有足量签收才算完成")], knowledge=refs,
                proposal=dict(actor=people["proposal"].uid, host="manual", deliverable="客户规则说明"),
                demo=dict(actor=people["demo"].uid, host="manual", deliverable="签收判定表"),
                reviewer=people["reviewer"].uid, expires=C.now()+86400, progress=80, files=True, review_export=True,
                required_terms=["MX-02", "待核"])
    result = send("collab.preview", goal=goal)
    task = send("collab.confirm", goal=goal, proof=result["proof"], confirmed=True)
    return dict(project=project["id"], task=task["id"], source=src["id"], goal=goal)


@contextmanager
def preview(headless=True, width=1440, *, drop_once=None):
    import httpx
    from fastapi.testclient import TestClient
    from playwright.sync_api import Error, sync_playwright
    with sandbox() as (C, people):
        from server import app, auth

        if not (C.FRONTEND / "index.html").is_file():
            raise RuntimeError("Build web/ first.")
        ids = seed(C, people)
        sessions = {k: {host: auth.open_login(person.db, person.uid, host, "demo-"+k, C.now()+3600)
                        for host in auth.WEB_HOSTS} for k, person in people.items()}
        pages, errors, logs = {}, [], []
        identities = {}

        def serve(route):
            req = route.request
            url = urlsplit(req.url)
            try:
                page = req.frame.page
                actor = identities.get(page)
            except Exception:
                actor = None
            if not actor or url.scheme != "https" or url.netloc not in sessions[actor]:
                if req.is_navigation_request():
                    route.fulfill(status=403, content_type="text/plain; charset=utf-8",
                                  body="离线样例不访问外部站点。请在原标签页继续。")
                else:
                    route.abort()
                return
            if url.path == "/sso/login":
                target = parse_qs(url.query).get("next", ["/"])[0]
                route.fulfill(status=303, headers={"Location": auth.safe_next(target)})
                return
            if url.path != "/" and not url.path.startswith(("/api/", "/assets/", "/brand/", "/files/kb/")):
                route.fulfill(status=404, body="Unavailable in offline preview.")
                return
            headers = {k: v for k, v in req.headers.items() if k in
                       {"origin", "x-edone-csrf", "content-type", "idempotency-key"}}
            headers["cookie"] = auth.COOKIE + "=" + sessions[actor][url.netloc]
            method, body = req.method, req.post_data_buffer

            def local():
                with TestClient(app.app, base_url="https://"+url.netloc, follow_redirects=False) as client:
                    return client.request(method, url.path+("?"+url.query if url.query else ""),
                                          headers=headers, content=body)

            res = pool.submit(local).result(timeout=30)
            if url.path.startswith(("/api/", "/files/")):
                logs.append((actor, url.path, res.status_code))
            if res.status_code >= 400:
                errors.append((actor, url.path, res.status_code, res.text[:160]))
            if res.is_success and drop_once and (actor, url.path) in drop_once:
                drop_once.remove((actor, url.path))
                route.abort("failed")
                return
            route.fulfill(status=res.status_code, body=res.content, headers={k: v for k, v in res.headers.items()
                          if k in {"content-type", "cache-control", "content-disposition", "x-sha256"}})

        def isolated(*args, **kwargs):
            raise httpx.ConnectError("External services are disabled in this preview.")

        with concurrent.futures.ThreadPoolExecutor(3) as pool, sync_playwright() as pw, \
                patch.object(httpx.HTTPTransport, "handle_request", isolated):
            browser = pw.chromium.launch(
                executable_path=os.environ.get("EDONE_DEMO_CHROMIUM") or None, headless=headless,
                args=["--disable-background-networking", "--disable-extensions", "--disable-sync",
                      "--host-resolver-rules=MAP * ~NOTFOUND"])
            context = browser.new_context(viewport={"width": width, "height": 960} if headless else None,
                                          no_viewport=not headless, locale="zh-CN", timezone_id="Asia/Shanghai",
                                          reduced_motion="reduce", service_workers="block", accept_downloads=True)
            context.route("**/*", serve)
            # Register the disposable identity before the first HTTP request.
            # Opening another page inside a sync exposed binding can deadlock.
            # Only a blank child created by this page may inherit its persona.
            def open_reference(child, role):
                if child.url != "about:blank":
                    return
                href = child.evaluate("() => window.offlineReference")
                if not isinstance(href, str):
                    return
                url = urlsplit(href)
                if url.scheme != "https" or url.netloc not in auth.WEB_HOSTS or url.path != "/sso/login":
                    return
                target = auth.safe_next(parse_qs(url.query).get("next", ["/"])[0])
                prepare(child, role)
                try:
                    child.goto("https://"+url.netloc+target, wait_until="commit")
                    child.bring_to_front()
                except Error:
                    if not child.is_closed():
                        raise

            def prepare(page, actor):
                label = PERSONAS[actor]
                page.on("popup", lambda child: open_reference(child, actor))
                identities[page] = actor
                page.on("close", lambda: identities.pop(page, None))
                page.on("pageerror", lambda exc, role=actor: errors.append((role, str(exc)[:240])))
                page.set_default_timeout(18000)
                page.add_init_script("""(() => {
                  const label = """+json.dumps("[离线] "+label)+""";
                  addEventListener('click', event => {
                    const a = event.target.closest?.('a[href]');
                    if (!a || event.defaultPrevented || a.protocol !== 'https:') return;
                    // Native download links can bypass browser routing. Let
                    // the local FileResponse supply Content-Disposition.
                    if (a.origin === location.origin && a.pathname.startsWith('/files/kb/')) {
                      a.removeAttribute('download');
                      return;
                    }
                    if (a.pathname !== '/sso/login') return;
                    const site = a.hostname.split('.')[0];
                    if (!['project', 'context', 'kb', 'work'].includes(site)) return;
                    const local = new URL('https://' + site + '.team.example.test/sso/login' + a.search);
                    if (a.target === '_blank' || event.ctrlKey || event.metaKey || event.shiftKey) {
                      event.preventDefault();
                      const child = window.open('about:blank', '_blank');
                      if (child) {
                        child.offlineReference = local.href;
                        child.opener = null;
                      }
                    } else {
                      a.href = local.href;
                    }
                  }, true);
                  addEventListener('DOMContentLoaded', () => {
                    const setLabel = () => { if (document.title !== label) document.title = label };
                    setLabel();
                    new MutationObserver(setLabel).observe(document.head,
                      {childList: true, subtree: true, characterData: true});
                  }, {once:true});
                })()""")
                return page

            try:
                for actor, label in PERSONAS.items():
                    page = pages[actor] = prepare(context.new_page(), actor)
                    page.goto("https://"+auth.HOSTS["work"]+"/?tab=collab&job="+ids["task"])
                    page.locator(".co-banner").wait_for()
                    assert page.title() == "[离线] "+label
                pages["owner"].bring_to_front()
                yield pages, ids, errors, logs, people
            finally:
                if browser.is_connected():
                    browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Load all four actors without opening a window.")
    args = parser.parse_args()
    with preview(args.check) as (pages, _, errors, _, _):
        if args.check:
            if errors:
                raise RuntimeError(errors[:4])
            print("Loaded owner, two workers and reviewer in the local app.")
            return
        print("四个标签页分别对应负责人、两位执行者和复核人。登录有效一小时，正常关闭会清除临时项目。")
        print("仅用于虚构资料。两份成果均需包含 MX-02 和 待核。")
        from playwright.sync_api import Error
        while any(not page.is_closed() for page in pages.values()):
            try:
                next(p for p in pages.values() if not p.is_closed()).wait_for_timeout(400)
            except Error:
                if all(p.is_closed() for p in pages.values()):
                    break


if __name__ == "__main__":
    main()
