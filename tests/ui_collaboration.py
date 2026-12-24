"""Exercise the actual React interface + HTTP handlers in an isolated workspace.

python tests/ui_collaboration.py [--shots path/to/a/new-directory]
The script must run on its own, outside pytest's shared app process.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo.collaboration import preview


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def click(page, name):
    button(page, name).click()


def loaded(page):
    page.locator(".co-banner").wait_for()
    page.get_by_text("正在核对…", exact=True).wait_for(state="detached")


def refresh(page):
    page.reload(wait_until="domcontentloaded")
    loaded(page)


def shot(page, name, folder):
    page.wait_for_function("document.fonts.status === 'loaded'")
    if folder:
        page.screenshot(path=folder/(name+".png"), animations="disabled", full_page=True)
    if not name.startswith("debug"):
        try:
            page.wait_for_function("document.documentElement.scrollWidth<=innerWidth+1",timeout=2400)
        except Exception as exc:
            offenders = page.evaluate("""Array.from(document.querySelectorAll('main *')).filter(
                e=>e.getBoundingClientRect().right>innerWidth+3).map(e=>e.className).slice(0,8)""")
            raise AssertionError((name,"overflow",offenders)) from exc


def claim(page, device, folder):
    click(page, "预检并领取")
    page.get_by_label("本机名称").fill(device)
    click(page, "预检交接材料")
    page.get_by_text("已核对 8 条原文", exact=True).wait_for()
    page.get_by_label("已核对任务和收到的材料").check()
    shot(page, "claim-"+device, folder)
    click(page, "确认领取")
    button(page, "执行与交付").wait_for()
    refresh(page)
    button(page, "执行与交付").wait_for()


def deliver(page, content, attachment=b"", drops=None):
    click(page, "执行与交付")
    click(page, "重读领取材料")
    page.get_by_text("已核对 8 条原文", exact=True).wait_for()
    page.get_by_label("成果正文").fill(content)
    page.get_by_label("验证方法和结果").fill("检查签收明细，100 减 60 等于 40，仍待核。")
    page.get_by_label("更新执行状态").select_option("waiting_input")
    if drops is not None:
        drops.add(("demo","/api/tools/collab.signal"))
    click(page, "确认更新为等候输入")
    if drops is not None:
        page.locator("dialog .co-error").wait_for()
        click(page, "同步执行状态并保留草稿")
        assert not drops
    button(page, "确认更新为等候输入").wait_for(state="detached")
    page.get_by_label("更新执行状态").select_option("running")
    click(page, "确认更新为执行中")
    page.get_by_role("button", name="确认更新为执行中").wait_for(state="detached")
    assert page.get_by_label("成果正文").input_value() == content
    if attachment:
        page.locator('dialog input[type=file]').set_input_files(
            dict(name="signed.csv", mimeType="text/csv", buffer=attachment))
        button(page, "移除关联").wait_for()
    page.get_by_label("已复验实际成果").check()
    click(page, "提交成果")
    button(page, "撤回成果").wait_for()
    page.locator("dialog").wait_for(state="detached")


def reference(page, anchor, site):
    with page.context.expect_page() as opened:
        anchor.click()
    tab = opened.value
    tab.wait_for_url(f"https://{site}.team.example.test/?**", wait_until="domcontentloaded")
    assert tab.title() == page.title()
    return tab


def verify_delivery(pages, ids, people, folder, drops):
    from server import core as C

    owner, writer = pages["owner"], pages["proposal"]
    builder, reviewer = pages["demo"], pages["reviewer"]
    loaded(owner)
    shot(owner, "owner", folder)
    project_page = reference(owner, owner.get_by_role("link", name="查看项目"), "project")
    assert ids["project"] in project_page.url
    back = project_page.locator(f'a[href*="{ids["project"]}"]').filter(has_text="智能体协作")
    back.wait_for()
    assert ids["project"] in back.get_attribute("href")
    project_page.close()
    click(owner, "会话")
    owner.get_by_text("E3 取代 E1", exact=True).wait_for()
    shot(owner, "trace", folder)
    original = reference(owner, owner.get_by_role("link", name="在上下文地图核对原件"), "context")
    assert ids["source"] in original.url
    original.get_by_text("与我相关的协作 1 项", exact=False).click()
    linked = original.get_by_role("link", name="订单签收复核与交付演示")
    assert ids["task"] in linked.get_attribute("href")
    assert ids["source"] in original.get_by_role("link", name="发起协作").get_attribute("href")
    shot(original, "impact", folder)
    linked.click()
    loaded(original)
    assert ids["task"] in original.url and original.title() == owner.title()
    original.close()
    for number, doc in enumerate(ids["goal"]["knowledge"], 1):
        section = owner.locator(".co-evidence details").filter(has_text=f"K{number}　知识原文")
        section.locator("summary").click()
        text = section.locator("pre").inner_text()
        kb = reference(owner, section.get_by_role("link", name="核对知识库原件"), "kb")
        assert doc["id"] in kb.url
        kb.get_by_text(text, exact=True).first.wait_for()
        with kb.expect_download() as original_file:
            kb.get_by_role("link", name="下载原件", exact=True).click()
        assert original_file.value.path().read_bytes() == text.encode("utf-8")
        kb.close()
    print("Verified project, source round trip and both original files in the same role.", flush=True)
    click(owner, "上下文")
    node = owner.locator(".co-graph button").first
    node.focus()
    x = node.bounding_box()["x"]
    node.press("ArrowRight")
    assert node.bounding_box()["x"] > x
    click(owner, "重排")
    assert round(node.bounding_box()["x"]) == round(x)
    shot(owner, "context", folder)
    click(owner, "任务")
    owner.set_viewport_size({"width": 390, "height": 844})
    shot(owner, "owner-mobile", folder)
    click(owner, "上下文")
    shot(owner, "context-mobile", folder)
    owner.set_viewport_size({"width": 1440, "height": 960})
    claim(writer, "方案端", folder)
    claim(builder, "表格端", folder)
    attachment = ("order,signed\nMX-02,60\n"*12500).encode()
    deliver(builder, "MX-02 应收 100，已收 60，差额 40，待核。\n<script>throw Error(123)</script>", attachment, drops)
    refresh(reviewer)
    click(reviewer, "成果")
    assert reviewer.locator(".co-result").count() == 0
    deliver(writer, "MX-02 应收 100 已签 60 差额 40。规则要求足量签收，故为待核。")
    click(writer, "成果")
    assert writer.locator(".co-result").count() == 1
    refresh(reviewer)
    assert reviewer.locator(".co-result").count() == 2
    assert "<script>" in reviewer.locator(".co-result").last.inner_text()
    with reviewer.expect_download() as received:
        reviewer.get_by_role("button", name="signed.csv").click()
    assert received.value.path().read_bytes() == attachment
    shot(reviewer, "outputs", folder)
    click(reviewer, "开始复核")
    reviewer.get_by_text("用 Codex 辅助检查", exact=True).click()
    reviewer.get_by_label("确认在本机保存本轮文字核对包").check()
    with reviewer.expect_download() as packet:
        click(reviewer, "下载文字核对包")
    import json
    raw = packet.value.path().read_text(encoding="utf-8")
    bundle = json.loads(raw)
    assert bundle["format"] == "edone.review.v1" and len(bundle["deliveries"]) == 2
    assert "signed.csv" not in raw and "MX-02" in raw and bundle["deliveries"][1]["files"]
    reviewer.get_by_text("用 Codex 辅助检查", exact=True).click()
    click(reviewer, "复核通过")
    reviewer.get_by_label("已对照原件").check()
    reviewer.get_by_label("已独立验证").check()
    reviewer.get_by_label("复核意见").fill("两份差额与凭证一致。")
    reviewer.get_by_label("同意将两份成果").check()
    shot(reviewer, "review", folder)
    click(reviewer, "提交复核")
    reviewer.locator(".co-banner").get_by_text("待验收", exact=True).wait_for()
    refresh(owner)
    click(owner, "核对并验收")
    owner.get_by_text("30% → 80%", exact=True).wait_for()
    click(owner, "批准")
    owner.get_by_label("验收意见").fill("同意写入项目。")
    owner.get_by_label("批准上述变更").check()
    shot(owner, "decision", folder)
    click(owner, "确认批准")
    button(owner, "执行已批准操作").wait_for()
    project = lambda: C.dispatch(people["owner"], "project.get", {"id": ids["project"]})
    assert project()["progress"] == 30
    click(owner, "执行已批准操作")
    owner.get_by_label("确认立即按上述范围执行").check()
    click(owner.get_by_role("dialog"), "执行已批准操作")
    owner.locator(".co-banner").get_by_text("已归档", exact=True).wait_for()
    assert project()["progress"] == 80
    click(owner, "任务")
    shot(owner, "archive", folder)
    click(owner, "成果")
    owner.get_by_text("提交经验供复核").click()
    owner.get_by_label("适用经验").fill("核对每行订单的实际签收数")
    owner.get_by_label("反例或边界").fill("退换货需另核凭证")
    owner.get_by_label("确认没有带入").check()
    click(owner, "提交经验")
    owner.get_by_text("待核对 · 核对每行订单").wait_for()
    refresh(reviewer)
    click(reviewer, "核准")
    reviewer.get_by_text("已核准 · 核对每行订单").wait_for()
    refresh(owner)
    click(owner, "撤回经验")
    owner.get_by_text("已核准 · 核对每行订单").wait_for(state="detached")
    print("Verified both workers, reload, status, reverse arrival, attachment, reviewer, two-stage decision and lessons.", flush=True)


def verify_new_plan(pages, ids, people, folder, drops):
    import json
    from server import core as C

    page = pages["owner"]
    owner = people["owner"]
    request = lambda name, **arguments: C.dispatch(owner, "collab."+name, arguments)
    click(page, "全部协作")
    page.get_by_text("订单签收复核与交付演示", exact=True).wait_for()
    click(page, "录入会话")
    click(page, "本机导出")
    selected = {"format":"edone.visible.v1", "host":"DSH", "sourceId":"selected-brief",
                "events":[dict(kind="user", text="工作坊做两小时"),
                          dict(kind="assistant", text="备选路径"*31000),
                          dict(kind="correction", text="改为 45 分钟，预留练习时间")]}
    page.locator("dialog input[type=file]").set_input_files(
        dict(name="agenda.json", mimeType="application/json", buffer=json.dumps(selected).encode()))
    page.get_by_label("第 3 条内容").wait_for()
    page.get_by_label("会话名称").fill("工作坊排期")
    page.get_by_label("设备别名").fill("工作坊本机")
    page.get_by_label("我已逐条检查").check()
    click(page, "保存到我的会话")
    page.get_by_text("工作坊排期 · v1", exact=True).wait_for()
    page.get_by_text("用户输入 2 次 · 可见答复 1 次",exact=False).wait_for()
    page.locator("dialog").get_by_role("button", name="星舟 · 交付口径核对").click()
    page.get_by_label("最终采用的判断").fill("45 分钟")
    page.get_by_text("引用知识段落", exact=False).click()
    page.get_by_role("button", name="签收标准").click()
    click(page, "添加此段")
    click(page, "移除")
    click(page, "设置分工")
    page.get_by_label("协作名称").fill("工作坊试讲")
    page.get_by_label("目标和验收标准").fill("给出教案和演示，各 45 分钟。")
    for i,role in enumerate(["proposal","demo"],1):
        page.get_by_label("执行者 "+str(i)).select_option(people[role].uid)
        page.get_by_label("交付物 "+str(i)).fill("教案" if i==1 else "演示")
    page.get_by_label("独立复核人").select_option(people["reviewer"].uid)
    shot(page, "new-plan", folder)
    click(page, "预览交接")
    page.get_by_label("已核对范围与人员").check()
    shot(page, "scope", folder)
    # Lose exactly the HTTP response after committing. The same open form must replay its key.
    drops.add(("owner","/api/tools/collab.confirm"))
    click(page, "确认发起")
    page.locator("dialog .co-error").wait_for()
    assert request("list")["total"] == 2
    click(page, "确认发起")
    page.locator("dialog").wait_for(state="detached")
    loaded(page)
    assert request("list")["total"] == 2
    tid = request("list",q="工作坊试讲")["items"][0]["id"]
    assert tid in page.url and request("get",id=tid)["revision"]==1
    click(page, "建立新修订")
    page.get_by_text("工作坊排期 · v1", exact=True).wait_for()
    click(page.get_by_role("dialog"), "录入会话")
    nested = page.get_by_role("dialog", name="录入会话")
    nested.get_by_label("原始框架").select_option("Antigravity")
    nested.get_by_label("会话名称").fill("工作坊确认稿")
    nested.get_by_label("设备别名").fill("复核设备")
    nested.get_by_label("第 1 条内容").fill("只讲 45 分钟，含练习")
    nested.get_by_label("我已逐条检查").check()
    click(nested, "保存到我的会话")
    page.get_by_text("工作坊确认稿 · v1", exact=True).wait_for()
    click(page, "设置分工")
    assert page.get_by_label("协作名称").input_value() == "工作坊试讲"
    click(page,"DSH 执行与验证记录")
    assert page.get_by_label("执行方式 1").input_value()=="DSH"
    page.get_by_label("允许复核人导出").check()
    click(page, "预览交接")
    page.get_by_text("已更换来源会话", exact=False).wait_for()
    page.get_by_text("复核包导出权限已变更",exact=True).wait_for()
    shot(page, "revision", folder)
    page.get_by_label("已核对范围与人员").check()
    click(page, "确认发起")
    page.locator("dialog").wait_for(state="detached")
    page.get_by_text("负责人 · 第 2 版",exact=True).wait_for()
    assert request("list")["total"]==2 and request("get",id=tid)["revision"]==2
    button(page,"解除授权").first.click()
    page.get_by_label("操作原因").fill("只取消第一项委派")
    page.get_by_label("解除后该项不能继续").check()
    click(page.get_by_role("dialog"),"解除单项授权")
    page.locator(".co-banner").get_by_text("已阻断",exact=True).wait_for()
    peer = pages["demo"]
    original = peer.url
    peer.goto(page.url)
    loaded(peer)
    click(peer,"查阅本人依据")
    peer.get_by_label("本机名称").fill("复查设备")
    click(peer,"核对本人材料")
    peer.get_by_text("已核对 1 条原文",exact=False).wait_for()
    assert button(peer,"确认领取").count()==0 and button(peer,"提交成果").count()==0
    assert request("get",id=tid)["expenses"]["attempts"]==0
    shot(peer,"retained",folder)
    peer.goto(original)
    loaded(peer)
    click(page,"撤回整轮授权")
    page.get_by_label("操作原因").fill("本轮演练结束")
    page.get_by_label("停止本轮全部授权").check()
    click(page.get_by_role("dialog"),"撤回整轮授权")
    page.locator(".co-banner").get_by_text("已撤回", exact=True).wait_for()
    assert not drops
    print("Verified import, scope, lost response replay, nested source change, revision, limited read after single detachment and withdrawal.", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=False)
    drops=set()
    with preview(drop_once=drops) as (pages, ids, errors, logs, people):
        try:
            verify_new_plan(pages, ids, people, args.shots, drops)
            pages["owner"].goto("https://work.team.example.test/?tab=collab&job="+ids["task"])
            verify_delivery(pages, ids, people, args.shots, drops)
            assert not errors, errors[:5]
        except Exception:
            for who, page in pages.items():
                if page.is_closed():
                    continue
                for el in page.locator(".co-error:visible").all():
                    print(who, el.inner_text()[:180])
                if args.shots:
                    shot(page, "debug-"+who, args.shots)
            print(errors[:5], logs[-7:])
            raise
        print(f"Successful local HTTP calls: {len(logs)}. Real network disabled.")


if __name__ == "__main__":
    main()
