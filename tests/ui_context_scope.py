"""Exercise a real two-slot browser editor and a separately revocable file handoff."""
import argparse
from pathlib import Path

from ui_file_memory import create, send, receive, check, tab
from ui_collaboration import preview, button, click, loaded, refresh, shot


def two_assignments(pages, ids, people, folder):
    from server import core as C
    worker, owner = pages["proposal"], pages["owner"]
    # The seeded second assignee is replaced. Leave the old view before it polls again.
    pages["demo"].goto("about:blank")
    lead = people["owner"]
    goal = dict(ids["goal"], task=ids["task"], previous=1)
    goal["proposal"] = dict(goal["proposal"], host="DSH")
    goal["demo"] = dict(goal["demo"], actor=people["proposal"].uid)
    proof = C.dispatch(lead,"collab.preview",dict(goal=goal))["proof"]
    C.dispatch(lead,"collab.confirm",dict(goal=goal, proof=proof, confirmed=True))
    job="https://work.team.example.test/?tab=collab&job="+ids["task"]
    worker.goto(job)
    loaded(worker)
    for n in (0,1):
        row = worker.locator(".co-slot").nth(n)
        click(row, "预检并领取")
        worker.get_by_label("本机名称").fill("演示终端")
        if n==0:
            worker.get_by_label("宿主窗口容量").fill("64000")
            worker.get_by_label("已用量").fill("1000")
        click(worker,"预检交接材料")
        check(worker,"已核对 8 条原文")
        worker.get_by_label("已核对任务和收到的材料").check()
        click(worker,"确认领取")
        button(row,"执行与交付").wait_for()
        refresh(worker)
    click(worker.locator(".co-slot").nth(1),"执行与交付")
    click(worker,"重读领取材料")
    check(worker,"已核对 8 条原文")
    worker.get_by_label("成果正文").fill("保留本人的第二份草稿")
    worker.get_by_label("验证方法和结果").fill("保留第二项核对记录")
    owner.goto(job)
    loaded(owner)
    for n in (0,1):
        click(owner.locator(".co-slot").nth(n),"停止本项执行")
        owner.get_by_label("仅停止本轮此项执行").check()
        click(owner.get_by_role("dialog"),"停止本项执行")
        check(owner,"执行已停止" if n else "部分停止")
        worker.bring_to_front()
        worker.evaluate("window.dispatchEvent(new Event('focus'))")
        if n==0:
            check(worker,"条移除指令")
            assert worker.get_by_label("成果正文").input_value()=="保留本人的第二份草稿"
            assert worker.get_by_label("验证方法和结果").input_value()=="保留第二项核对记录"
            shot(worker,"retained",folder)
        else:
            worker.get_by_role("dialog").wait_for(state="hidden")
            check(worker,"执行已停止")
            assert "第二份草稿" not in worker.locator("body").inner_text()
    assert not C.dispatch(lead,"context.removals",dict(ref=ids["task"]))["counts"].get("queued")


def handoff(pages,people,folder):
    owner,worker,peer=pages["owner"],pages["proposal"],pages["reviewer"]
    create(owner,None)
    owner.get_by_role("checkbox",name="选择第 4 段").check()
    owner.get_by_role("button",name="交接所选").click()
    dlg=owner.get_by_role("dialog")
    assert dlg.get_by_label("用途").locator("option").all_text_contents()==["规划","执行","独立复核"]
    dlg.get_by_label("接收编号").fill(people["proposal"].uid)
    click(dlg,"预览交接内容")
    click(dlg,"展开第 4 段原文")
    check(dlg,"已核对文件内容和 SHA-256")
    assert "备用讲义" in dlg.locator(".fm-event").inner_text()
    assert "仅本人留存" not in dlg.inner_text() and not button(dlg,"撤下记录").count()
    click(dlg,"收起第 4 段原文")
    assert dlg.locator(".fm-event").count()==0
    click(dlg,"返回修改")
    owner.keyboard.press("Escape")
    dlg.wait_for(state="hidden")
    send(owner,people["proposal"].uid,True,None)
    receive(worker,None,"executor")
    send(worker,people["reviewer"].uid,False,None)
    receive(peer,None,"reader")
    # Exiting the downstream grant does not revoke the upstream reference.
    peer.keyboard.press("Escape")
    tab(peer,"收到的交接")
    click(peer,"退出交接")
    check(peer.get_by_role("dialog"),"第 4 段")
    click(peer.get_by_role("dialog"),"确认撤回")
    check(peer,"暂无有效交接")
    check(peer,"条移除指令")
    click(worker,"读取第 4 段")
    check(worker.get_by_role("dialog"),"备用讲义")
    owner.set_viewport_size({"width":1120,"height":664})
    tab(owner,"发出的交接")
    source = owner.locator(".fm-item").filter(has=button(owner,"撤回交接"))
    check(source,"第 4 段")
    owner.locator(".toasts").wait_for(state="detached")
    shot(owner,"outgoing",folder)
    click(source,"撤回交接")
    check(owner.get_by_role("dialog"),"第 4 段")
    owner.set_viewport_size({"width":790,"height":420})
    if folder:
        owner.screenshot(path=folder/"confirm.png",animations="disabled")
    owner.set_viewport_size({"width":1120,"height":950})
    click(owner.get_by_role("dialog"),"确认撤回")
    check(worker,"条移除指令")
    worker.get_by_role("dialog").wait_for(state="hidden")
    # After revocation identify the original grant by its position in the chain.
    original=owner.locator(".fm-item").filter(has_not_text="下游转交")
    click(original,"本次撤回回执")
    check(owner,"本次交接及下游")
    check(owner,"2 / 2")
    assert owner.locator(".fm-item").count()==2
    owner.get_by_text("指令和处理记录").first.click()
    check(owner,"REMOVE_CONTEXT")
    owner.locator(".toasts").wait_for(state="detached")
    shot(owner,"scoped",folder)
    owner.set_viewport_size({"width":375,"height":820})
    shot(owner,"scoped-mobile",folder)
    click(owner,"查看全部回执")
    check(owner,"以上统计包含")


def receipt_retry(pages,people,drops):
    from server import core as C
    owner,worker=people["owner"],people["proposal"]
    page=pages["proposal"]
    # Resolve two unrelated grants through the same real UI receiver.
    receiver=page.evaluate("id=>sessionStorage.getItem('edone.receiver.'+id)",worker.uid)
    assert receiver
    book=C.dispatch(owner,"memory.start",dict(title="回执重试演示",goal="核对每条指令"))
    grants=[]
    for role in ("plan","execute"):
        data=dict(id=book["id"],head=book["head"],parts=[1],recipient=worker.uid,role=role)
        proof=C.dispatch(owner,"memory.preview",data)["proof"]
        g=C.dispatch(owner,"memory.share",dict(data,proof=proof,confirmed=True))
        C.dispatch(worker,"memory.index",dict(id=g["id"],receiver=receiver))
        grants.append(g["id"])
    drops.add(("proposal","/api/tools/context.receipt"))
    C.dispatch(owner,"memory.close",dict(id=book["id"],head=book["head"],confirmed=True))
    page.bring_to_front()
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    check(page,"1 份清理或回执待重试")
    assert not drops
    def states():
        records=[C.dispatch(owner,"context.removals",dict(ref=g))["items"][0] for g in grants]
        return [i["status"] for i in sorted(records,key=lambda v:v["seq"])]
    assert states()==["received","removed"]
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.get_by_text("1 份清理或回执待重试",exact=False).wait_for(state="detached")
    assert states()==["removed","removed"]


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--shots",type=Path)
    args=cli.parse_args()
    if args.shots:args.shots.mkdir(exist_ok=False,parents=True)
    drops=set()
    with preview(drop_once=drops) as (pages,ids,errors,logs,people):
        try:
            two_assignments(pages,ids,people,args.shots)
            print("Separate browser drafts OK",flush=True)
            handoff(pages,people,args.shots)
            receipt_retry(pages,people,drops)
            print("One receipt lost, other processed, retry succeeded",flush=True)
            assert not errors,errors
            print("Scoped receipts and downstream exit OK",len(logs),"local HTTP calls")
        except Exception:
            for k,page in pages.items():
                print(k,page.locator("body").inner_text()[-300:])
            print(errors[:3],logs[-4:])
            raise


if __name__=="__main__":
    main()
