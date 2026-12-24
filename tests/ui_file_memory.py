"""Run the built React workspace with disposable EDone accounts and no external services."""
from __future__ import annotations
import argparse
from pathlib import Path
from ui_collaboration import button, claim, click, loaded, preview, refresh, shot

URL="https://work.team.example.test/?tab=memory"


def tab(p,name):
    p.locator(".fm-head").get_by_role("button",name=name,exact=True).click()


def check(p,words):
    p.get_by_text(words,exact=False).first.wait_for()


def create(page,folder):
    page.goto(URL)
    click(page,"新建记忆册")
    dlg=page.get_by_role("dialog")
    dlg.get_by_label("记忆册名称").fill("青瓷体验课 · 教学核对")
    dlg.get_by_label("原始目标").fill("交付课表和备课单，复核最终时长与所需器材。")
    click(dlg,"创建记忆册")
    def add(kind,text):
        page.get_by_label("记录类型").select_option(kind)
        page.get_by_label("记录正文").fill(text)
        if kind=="correction":
            page.get_by_label("取代的条目序号").fill("2")
        click(page,"保存记录")
        check(page,text)
    add("constraint","第六课原排 90 分钟")
    add("correction","第六课调整为 45 分钟，覆盖旧安排。")
    add("note","备课时检查投影和备用讲义。")
    click(page,"立即整理")
    button(page,"读取第 4 段").wait_for()
    add("decision","仅本人留存的其他信息")
    button(page,"读取第 5 段").wait_for()
    shot(page,"owner-book",folder)
    page.set_viewport_size({"width":390,"height":860})
    shot(page,"mobile-owner",folder)
    page.set_viewport_size({"width":1400,"height":960})


def send(page,target,first,folder):
    page.get_by_role("checkbox",name="选择第 4 段").check()
    page.get_by_role("button",name="交接所选").click()
    dlg=page.get_by_role("dialog")
    dlg.get_by_label("接收编号").fill(target)
    dlg.get_by_label("交接说明").fill("先查看常驻纠偏，再复核第四段原件。")
    if first:
        dlg.get_by_label("允许接收人再转交一层").check()
    click(dlg,"预览交接内容")
    check(dlg,"确认披露范围")
    assert "仅本人留存" not in dlg.inner_text()
    if first:
        shot(page,"share",folder)
    dlg.get_by_label("确认向此人披露").check()
    click(dlg,"确认交接")
    dlg.wait_for(state="hidden")


def receive(page,folder,stage):
    page.goto(URL+"&view=incoming")
    click(page,"打开目录")
    check(page,"第六课调整为 45 分钟")
    assert "仅本人留存" not in page.locator("main").inner_text()
    assert "90 分钟" not in page.locator("main").inner_text()
    assert page.locator(".fm-part").count()==1
    click(page,"读取第 4 段")
    dlg=page.get_by_role("dialog")
    check(dlg,"备课时检查投影和备用讲义。")
    shot(page,stage,folder)
    if stage=="executor":
        page.keyboard.press("Escape")
        dlg.wait_for(state="hidden")


def run(pages,people,folder):
    owner,a,b=pages["owner"],pages["proposal"],pages["reviewer"]
    create(owner,folder)
    send(owner,people["proposal"].uid,True,folder)
    receive(a,folder,"executor")
    send(a,people["reviewer"].uid,False,folder)
    b.set_viewport_size({"width":390,"height":840})
    receive(b,folder,"reviewer")
    tab(owner,"发出的交接")
    original=owner.locator(".fm-item").filter(has_text="知远")
    click(original,"撤回交接")
    click(owner.get_by_role("dialog"),"确认撤回")
    check(owner,"已撤回")
    for p in [a,b]:
        check(p,"条移除指令")
        check(p,"暂无有效交接")
        assert not p.get_by_role("dialog").count()
        assert "45 分钟" not in p.locator("main").inner_text()
        assert "备用讲义" not in p.locator("main").inner_text()
    tab(owner,"撤回回执")
    check(owner,"2 / 2")
    shot(owner,"removals",folder)
    owner.set_viewport_size({"width":360,"height":820})
    shot(owner,"mobile-removals",folder)
    tab(b,"收到的交接")
    check(b,"暂无有效交接")


def auto_record_and_stop(pages,ids,folder):
    owner,worker=pages["owner"],pages["proposal"]
    owner.set_viewport_size({"width":1400,"height":960})
    owner.goto("https://context.team.example.test/?session="+ids["source"])
    click(owner,"启用文件记忆")
    check(owner,"可见记录保存到本人记忆册")
    click(owner,"确认启用")
    check(owner,"已启用会话自动记录")
    check(owner,"共 6 条可见事件")
    shot(owner,"automatic",folder)
    click(owner,"停止自动记录")
    click(owner,"确认停止")
    check(owner,"已停止自动记录")
    job="https://work.team.example.test/?tab=collab&job="+ids["task"]
    worker.goto(job)
    loaded(worker)
    claim(worker,"测试终端",folder)
    owner.goto(job)
    loaded(owner)
    slot=owner.locator(".co-slot").filter(has_text="客户规则说明")
    click(slot,"停止本项执行")
    owner.get_by_label("仅停止本轮此项执行").check()
    click(owner.get_by_role("dialog"),"停止本项执行")
    check(owner,"本轮已停止执行")
    check(worker,"条移除指令")
    refresh(worker)
    assert not button(worker,"预检并领取").count()
    click(worker,"查阅本人依据")
    click(worker,"核对本人材料")
    check(worker,"已核对 8 条原文")
    assert not button(worker,"确认领取").count()
    shot(worker,"read-only",folder)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--shots",type=Path)
    args=parser.parse_args()
    if args.shots:args.shots.mkdir(parents=True,exist_ok=False)
    with preview() as (pages,ids,errors,logs,people):
        try:
            run(pages,people,args.shots)
            auto_record_and_stop(pages,ids,args.shots)
            assert not errors,errors
            print(f"Memory handoff and recall, desktop and mobile: ok ({len(logs)} local HTTP calls)")
        except Exception:
            for who,p in pages.items():
                if not p.is_closed():
                    print(who,p.locator("body").inner_text()[-420:])
                    if args.shots:shot(p,"debug-"+who,args.shots)
            print(errors[:3],logs[-5:])
            raise

if __name__=="__main__":
    main()
