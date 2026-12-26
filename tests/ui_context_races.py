"""Race the real UI with delayed local responses, using only disposable data."""
import argparse
from pathlib import Path

from ui_collaboration import preview, click, button, refresh
from ui_file_memory import check


def hold(page, tool):
    # The API request reaches FastAPI; delay only delivery of the successful reply to React.
    page.evaluate("""tool => {
        const original = window.fetch.bind(window);
        window.replyHeld = false;
        window.fetch = async (...args) => {
            const res = await original(...args);
            if(res.ok && res.url.endsWith("/api/tools/"+tool) && !window.replyHeld) {
                window.replyHeld = true;
                await new Promise(resolve => {window.releaseReply=resolve});
                window.fetch=original;
            }
            return res;
        }
    }""",tool)


def release(page):
    page.evaluate("""async () => {
        window.releaseReply();
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
    }""")


def touch(page):
    page.bring_to_front()
    page.evaluate("window.dispatchEvent(new Event('focus'))")


def start(page):
    click(page,"预检并领取")
    page.get_by_label("本机名称").fill("演示终端")
    click(page,"预检交接材料")
    check(page,"已核对 8 条原文")
    page.get_by_label("已核对任务和收到的材料").check()
    click(page,"确认领取")
    button(page,"执行与交付").wait_for()
    page.get_by_role("dialog").wait_for(state="hidden")


def fill(page,attach=False):
    click(page,"执行与交付")
    click(page,"重读领取材料")
    check(page,"已核对 8 条原文")
    page.get_by_label("成果正文").fill("MX-02 订购 100 件，已签收 60 件，差额 40 件待核。")
    page.get_by_label("验证方法和结果").fill("已按原始约束验算，100 减 60 等于 40。")
    if attach:
        page.locator("dialog input[type=file]").set_input_files(
            dict(name="proof.csv",mimeType="text/csv",buffer=b"order,count\nMX-02,60\n"))
        button(page,"移除关联").wait_for()
    page.get_by_label("已复验实际成果").check()


def new_revision(actor,ids,previous):
    from server import core as C
    goal=dict(ids["goal"],task=ids["task"],previous=previous)
    proof=C.dispatch(actor,"collab.preview",dict(goal=goal))["proof"]
    return C.dispatch(actor,"collab.confirm",dict(goal=goal,proof=proof,confirmed=True))


def stale_attempt(page,actor,ids,kind):
    start(page)
    fill(page)
    hold(page,"collab."+kind)
    if kind=="submit":
        click(page,"提交成果")
    else:
        page.get_by_label("更新执行状态").select_option("cancelled")
        page.get_by_label("确认原端已停止").check()
        page.locator("dialog").get_by_role("button",name="确认更新为",exact=False).click()
    page.wait_for_function("window.replyHeld===true")
    if kind=="submit":
        new_revision(actor,ids,1)
    touch(page)
    page.get_by_role("dialog").wait_for(state="hidden")
    button(page,"预检并领取").wait_for()
    start(page)
    release(page)
    fill(page)
    page.get_by_label("更新执行状态").select_option("waiting_input")
    click(page,"确认更新为等候输入")
    button(page,"确认更新为等候输入").wait_for(state="detached")
    click(page,"提交成果")
    button(page,"撤回成果").wait_for()
    print("New attempt preserved after delayed",kind,flush=True)


def stale_exports(pages,people,ids):
    from server import core as C
    owner,reviewer=pages["owner"],pages["reviewer"]
    downloads=[]
    for page in (owner,reviewer):
        page.on("download",lambda item:downloads.append(item.suggested_filename))
        refresh(page)
    click(owner,"成果")
    hold(owner,"collab.file")
    owner.get_by_role("button",name="proof.csv").click()
    owner.wait_for_function("window.replyHeld===true")
    click(reviewer,"开始复核")
    reviewer.get_by_text("用 Codex 辅助检查",exact=True).click()
    reviewer.get_by_label("确认在本机保存本轮文字核对包").check()
    hold(reviewer,"collab.review_pack")
    click(reviewer,"下载文字核对包")
    reviewer.wait_for_function("window.replyHeld===true")
    task=C.dispatch(people["demo"],"collab.get",dict(id=ids["task"]))
    item=next(i for i in task["slots"] if i["slot"]=="demo")
    C.dispatch(people["demo"],"collab.withdraw",dict(id=task["id"],revision=task["revision"],
               slot="demo",output=item["output"]))
    for page in (reviewer,owner):
        touch(page)
        page.get_by_role("dialog").wait_for(state="hidden")
        page.locator(".co-banner").get_by_text("已阻断",exact=True).wait_for()
        release(page)
    for page in (reviewer,owner):
        page.wait_for_function("document.fonts.status==='loaded'")
        assert not page.get_by_role("button",name="proof.csv").count()
    assert not downloads,downloads
    print("No late attachment or review export after withdrawal",flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--shots",type=Path)
    folder=parser.parse_args().shots
    if folder:folder.mkdir(exist_ok=False,parents=True)
    with preview() as (pages,ids,errors,logs,people):
        try:
            stale_attempt(pages["proposal"],people["owner"],ids,"submit")
            second=pages["demo"]
            refresh(second)
            start(second)
            fill(second,True)
            click(second,"提交成果")
            button(second,"撤回成果").wait_for()
            stale_exports(pages,people,ids)
            new_revision(people["owner"],ids,2)
            refresh(pages["proposal"])
            stale_attempt(pages["proposal"],people["owner"],ids,"signal")
            assert not errors,errors[:3]
            print("Browser races OK",len(logs),"local requests")
        except Exception:
            for actor,p in pages.items():
                print(actor,p.locator("body").inner_text()[-200:])
                if folder:p.screenshot(path=folder/("debug-"+actor+".png"))
            print(errors[:3],logs[-8:])
            raise


if __name__=="__main__":
    main()
