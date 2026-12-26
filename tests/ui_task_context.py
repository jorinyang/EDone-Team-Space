"""Exercise the built local browser with four disposable identities. No provider calls."""
import argparse
import json
from pathlib import Path

from ui_file_memory import URL, check
from ui_collaboration import preview, button, click, loaded, refresh


def capture(page,name,folder,focus=None):
    if focus:
        focus.first.evaluate("(e)=>e.scrollIntoView({block:'center',behavior:'instant'})")
    page.wait_for_function("document.fonts.status === 'loaded'")
    page.wait_for_function("document.documentElement.scrollWidth<=innerWidth+1")
    dialogs=page.locator("dialog[open]")
    if dialogs.count():
        assert dialogs.last.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),name
    if folder:
        page.locator(".toasts").wait_for(state="detached")
        target=dialogs.last if dialogs.count() else page
        target.screenshot(animations="disabled",path=folder/(name+".png"))


def launch(page,people,folder):
    # The planner supplies visible instructions, and excludes private section 5.
    page.goto(URL)
    click(page,"新建记忆册")
    dialog=page.get_by_role("dialog")
    dialog.get_by_label("记忆册名称").fill("青瓷体验课 · 教学核对")
    dialog.get_by_label("原始目标").fill("交付课表和备课单，复核最终时长与所需器材。")
    click(dialog,"创建记忆册")
    for i,(kind,text,summary) in enumerate((
        ("constraint","第六课原排 90 分钟",""),
        ("correction","第六课调整为 45 分钟，覆盖旧安排。",""),
        ("note","备课时检查投影和备用讲义。","备课器材清单"),
        ("decision","仅本人留存的其他信息","")
    ),2):
        page.get_by_label("记录类型").select_option(kind)
        page.get_by_label("记录正文").fill(text)
        if summary:
            page.get_by_label("目录摘要").fill(summary)
        if kind=="correction":
            page.get_by_label("取代的条目序号").fill("2")
        click(page,"保存记录")
        if kind=="note":
            check(page,"等待整理成段")
            click(page,"立即整理")
        button(page,"读取第 "+str(i)+" 段").wait_for()
    page.get_by_label("选择第 4 段",exact=True).check()
    page.get_by_role("link",name="用所选 1 段新建协作").click()
    dialog=page.get_by_role("dialog")
    dialog.get_by_role("button",name="星舟 · 交付口径核对").click()
    click(dialog,"录入会话")
    child=page.get_by_role("dialog",name="录入会话")
    child.get_by_label("原始框架").select_option("Antigravity")
    child.get_by_label("会话名称").fill("青瓷体验课 · 备课计划")
    child.get_by_label("设备别名").fill("演示工作台")
    child.get_by_label("第 1 条内容").fill("按最新课时制作教案并验证各环节时长。列出所需器材，两份交付都写明演示预约码 Q45。")
    child.get_by_label("我已逐条检查").check()
    click(child,"保存到我的会话")
    check(dialog,"青瓷体验课 · 备课计划 · v1")
    assert page.get_by_label("引用记忆第 4 段",exact=True).is_checked()
    assert not page.get_by_label("引用记忆第 5 段",exact=True).is_checked()
    capture(page,"1-choose",folder,page.get_by_label("引用记忆第 4 段",exact=True))
    click(page,"设置分工")
    page.get_by_label("协作名称").fill("青瓷体验课 · 教案与时长复测")
    page.get_by_label("目标和验收标准").fill("交付教案，按分钟复算各环节，核对器材。两份交付都要写明演示预约码 Q45。")
    click(page,"DSH 执行与验证记录")
    for n in (1,2):
        page.get_by_label("执行者 "+str(n)).select_option(people["proposal"].uid)
    check(dialog,"同一成员要分别领取两项工作")
    page.get_by_label("执行方式 2").select_option("DSH")
    check(dialog,"请选择两种不同的执行方式")
    page.get_by_label("执行方式 2").select_option("manual")
    page.get_by_label("执行者 2").select_option(people["demo"].uid)
    assert "同一成员要分别领取" not in dialog.inner_text()
    page.get_by_label("独立复核人").select_option(people["reviewer"].uid)
    page.get_by_label("允许复核人导出").check()
    assert page.get_by_label("第二项验证第一项").is_checked()
    capture(page,"2-order",folder,page.get_by_label("第二项验证第一项"))
    click(page,"预览交接")
    check(dialog,"备课时检查投影")
    assert "仅本人留存" not in dialog.inner_text()
    assert "90 分钟" not in dialog.inner_text()
    page.get_by_label("已核对范围与人员").check()
    capture(page,"3-preview",folder,dialog.locator(".co-memory"))
    click(page,"确认发起")
    dialog.wait_for(state="hidden")
    loaded(page)
    return page.url


def assign(page,role,folder,*,again=False):
    manual=role=="demo"
    click(page,"预检并领取")
    page.get_by_label("本机名称").fill("演示验证端" if manual else "演示执行端")
    if not manual:
        page.get_by_label("宿主窗口容量").fill("64000")
        page.get_by_label("已用量").fill("1200")
    click(page,"预检交接材料")
    dlg=page.get_by_role("dialog")
    check(dlg,"第六课调整为 45 分钟")
    if again:
        check(dlg,"补上预约码")
        assert "仅供负责人" not in dlg.inner_text()
    check(dlg,"备课器材清单")
    assert "备用讲义" not in dlg.inner_text() and dlg.locator(".co-memory-lines").count()==0
    assert "仅本人留存" not in dlg.inner_text()
    click(dlg,"读取第 4 段")
    check(dlg.locator(".co-memory-lines"),"备用讲义")
    page.get_by_label("已核对任务和收到的材料").check()
    if not manual and not again:
        check(dlg,"展开过的选段正文不会打包")
        capture(page,"4-read",folder,dlg.locator(".co-memory-lines"))
        with page.expect_download() as saved:
            click(dlg,"保存交接文件")
        packet=Path(saved.value.path()).read_text(encoding="utf8")
        assert "备课器材清单" in packet and "备用讲义" not in packet and "仅本人留存" not in packet
    click(page,"确认领取")
    button(page,"执行与交付").wait_for()
    click(page,"执行与交付")
    click(page,"重读领取材料")
    check(dlg,"已核对 1 条原文")
    if not manual:
        page.get_by_label("原生会话编号").fill("synthetic-execution-no-provider")
    else:
        page.get_by_label("已核对上述第一项成果").check()
        assert "独有教案说明" not in dlg.inner_text()
    page.get_by_label("成果正文").fill(("核算总长 45 分钟，投影和备用讲义已列明。" if manual else
        "独有教案说明。导入 5 分钟，制作 30 分钟，交流 10 分钟。准备投影和备用讲义。")+("演示预约码 Q45。" if again else ""))
    page.get_by_label("验证方法和结果").fill("5 + 30 + 10 = 45 分钟。器材清单逐项核对通过，教室现场待确认。")
    page.get_by_label("已复验实际成果").check()
    if manual and not again:
        capture(page,"5-target",folder,dlg.get_by_text("本次验证对象",exact=False))
        capture(page,"5-record",folder,page.get_by_label("已核对上述第一项成果"))
    click(page,"提交成果")
    button(page,"撤回成果").wait_for()
    dlg.wait_for(state="hidden")


def review(page,passed,folder):
    refresh(page)
    click(page,"开始复核")
    dialog=page.get_by_role("dialog")
    click(dialog,"读取第 4 段")
    check(dialog.locator(".co-memory-lines"),"备用讲义")
    check(dialog,"本项验证第一项")
    if not passed:
        page.get_by_text("用 Codex 辅助检查",exact=True).click()
        page.get_by_label("确认在本机保存本轮文字核对包").check()
        with page.expect_download() as saved:
            click(page,"下载文字核对包")
        pack=json.loads(Path(saved.value.path()).read_text(encoding="utf8"))
        assert "仅本人留存" not in str(pack) and "备用讲义" not in str(pack["memory"])
        assert pack["memory"]["parts"][0]["part"]==4
        assert pack["deliveries"][1]["validated_sha"]==pack["deliveries"][0]["output_sha"]
        click(page,"退回修改")
        page.get_by_label("复核意见").fill("仅供负责人核对的退回说明。遗漏预约码。")
        page.get_by_label("退回本轮").check()
        click(page,"确认退回")
        page.locator(".co-banner").get_by_text("已退回",exact=True).wait_for()
        return
    click(page,"复核通过")
    page.get_by_label("已对照原件").check()
    page.get_by_label("已独立验证").check()
    page.get_by_label("复核意见").fill("两项交付均列出演示预约码 Q45，课时合计 45 分钟。")
    dialog.get_by_text("补充复验证据与边界",exact=True).click()
    dialog.get_by_label("辅助检查建议").fill("核对预约码是否在两份交付中同时出现。")
    dialog.get_by_label("人工复验记录").fill("逐项核算 5、30、10 分钟，并核对投影与备用讲义。")
    dialog.get_by_label("尚未验证").fill("教室现场安装由授课老师开课前确认。")
    page.get_by_label("同意将两份成果").check()
    capture(page,"6-review",folder,dialog.get_by_label("人工复验记录"))
    click(page,"提交复核")
    page.locator(".co-banner").get_by_text("待验收",exact=True).wait_for()


def run(pages,people,folder):
    owner,writer,tester,reviewer=(pages[k] for k in ("owner","proposal","demo","reviewer"))
    url=launch(owner,people,folder)
    for p in (writer,tester,reviewer):
        p.goto(url)
        loaded(p)
    check(tester,"等待第一项提交")
    assert not button(tester,"预检并领取").count()
    click(owner,"上下文")
    check(owner,"验证第一项")
    path=owner.locator(".co-graph>svg>path").last
    assert path.get_attribute("marker-end") and path.evaluate("p=>p.getBoundingClientRect().height>35")
    capture(owner,"graph",folder,owner.locator(".co-board"))
    assign(writer,"proposal",folder)
    refresh(tester)
    assign(tester,"demo",folder)
    review(reviewer,False,folder)
    refresh(owner)
    click(owner,"建立新修订")
    click(owner,"设置分工")
    field=owner.get_by_label("本轮对外修订要求")
    assert field.input_value()=="" and field.get_attribute("required") is not None
    field.fill("补上预约码 Q45，复核教案和验算记录里是否都有对应说明。")
    capture(owner,"6-rework",folder,field)
    click(owner,"预览交接")
    owner.get_by_label("已核对范围与人员").check()
    click(owner,"确认发起")
    owner.get_by_role("dialog").wait_for(state="hidden")
    check(owner,"第 2 版")
    for p in (writer,tester,reviewer):
        refresh(p)
        check(p,"第 2 版")
    assign(writer,"proposal",folder,again=True)
    refresh(tester)
    assign(tester,"demo",folder,again=True)
    review(reviewer,True,folder)
    refresh(owner)
    click(owner,"核对并验收")
    check(owner.get_by_role("dialog"),"教室现场安装由授课老师")
    click(owner,"批准")
    owner.get_by_label("验收意见").fill("同意归档。")
    owner.get_by_label("批准上述变更").check()
    click(owner,"确认批准")
    button(owner,"执行已批准操作").wait_for()
    owner.set_viewport_size({"width":390,"height":840})
    capture(owner,"approval-mobile",folder)
    click(owner,"执行已批准操作")
    owner.get_by_label("确认立即按上述范围执行").check()
    click(owner.get_by_role("dialog"),"执行已批准操作")
    owner.locator(".co-banner").get_by_text("已归档",exact=True).wait_for()


def main():
    args=argparse.ArgumentParser()
    args.add_argument("--shots",type=Path)
    folder=args.parse_args().shots
    if folder:folder.mkdir(exist_ok=False,parents=True)
    with preview(width=1330) as (pages,ids,errors,logs,people):
        try:
            run(pages,people,folder)
            assert not errors,errors
            print("Four roles, two revisions, evidence, correction, linked validation and approval OK",
                  len(logs),"in-process requests")
        except Exception:
            for actor,p in pages.items():
                print(actor,p.locator("body").inner_text()[-360:])
                if folder:p.screenshot(path=folder/("debug-"+actor+".png"))
            print(errors[:3],logs[-5:])
            raise


if __name__=="__main__":
    main()
