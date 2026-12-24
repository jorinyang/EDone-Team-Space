"""Exercise the offline personal sheet. With --team, also import into the built EDone app."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def click(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def receive(page, name):
    with page.expect_download() as ready:
        click(page, name)
    return ready.value.path().read_bytes()


def share(page, name):
    click(page, name)
    assert page.locator("#download").is_disabled()
    assert page.locator("#copy").is_disabled()
    page.locator("#allow").check()
    expected = page.locator("#document").text_content()
    data = receive(page, "下载文件")
    assert data.decode() == expected
    click(page, "关闭")
    return data


def send(data, name="a.json"):
    return dict(name=name, mimeType="application/octet-stream", buffer=data)


def personal(folder):
    width = 1440
    errors, requests = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("EDONE_DEMO_CHROMIUM") or None, headless=True,
            args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
        context = browser.new_context(locale="zh-CN", service_workers="block", accept_downloads=True,
                                      viewport={"width": width, "height": 960})
        context.route(re.compile(r"^https?://"), lambda r: r.abort())
        page = context.new_page()
        page.on("request", lambda req: requests.append(req.url))
        page.on("pageerror", lambda error: errors.append(str(error)[:180]))
        page.on("dialog", lambda d: d.accept())
        page.set_default_timeout(6500)
        page.goto((ROOT / "bridge/Personal-Handoff.html").as_uri())

        def shot(name):
            for width in (390, 1440):
                page.set_viewport_size(dict(width=width, height=960))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), name
                assert page.locator("#saveState").is_visible()
                if folder:
                    page.screenshot(path=folder/f"{name}-{width}.png", full_page=True)

        def confirm(name):
            page.locator("#ack").check()
            click(page, name)

        def field(k, txt):
            page.locator("#f-"+k).fill(txt)

        try:
            click(page, "试填示例")
            shot("plan")
            saved = page.locator("#f-resolution").input_value()
            field("resolution", "")
            confirm("确认计划并准备交接")
            page.get_by_text("有纠偏时", exact=False).wait_for()
            assert page.locator("#exports button").count() == 0
            field("resolution", saved)
            assert not page.locator("#ack").is_checked()
            confirm("确认计划并准备交接")
            page.locator("#f-result").wait_for()
            first = share(page, "预览 DSH 任务单")
            assert "差额 40 件" in first.decode() and "足量签收" in first.decode()
            field("result", "MX-02 已补充状态判断和差额列。")
            field("reference", "虚构版本 7 · 表格第 3 行")
            field("test", "订购 100 件，签收 60 件，仍保留 40 件差额。")
            field("limits", "未查验原始凭证。")
            body = b"item,count\nMX-02,60"
            file = send(body, "data.csv")
            page.locator("#editor input[type=file]").last.set_input_files(file)
            page.get_by_text("已记录文件名", exact=False).wait_for()
            assert page.get_by_text(hashlib.sha256(body).hexdigest()).count() == 1
            original = page.locator("#editor input[type=file]").first
            original.set_input_files(send(body+b"0", "data.csv"))
            page.get_by_text("内容不同", exact=False).wait_for()
            confirm("确认交付并准备复核")
            page.locator("#status").filter(has_text="原件比对存在差异").wait_for()
            assert "查看独立核对单" not in page.locator("#editor").inner_text()
            changed = receive(page, "下载档案")
            assert json.loads(changed)["data"]["versions"][0]["mismatched"] == ["data.csv"]
            original.set_input_files(file)
            page.get_by_text("内容一致", exact=True).wait_for()
            assert not page.locator("#ack").is_checked()
            shot("results")
            confirm("确认交付并准备复核")
            page.locator("#f-findings").wait_for()
            review = share(page, "预览 Codex 核对单").decode()
            assert "虚构版本 7" in review and "data.csv" in review and "item,count" not in review
            assert hashlib.sha256(body).hexdigest() in review and "未查验原始凭证" in review
            assert "足量签收" in review
            field("findings", "仅检查了有凭证的情况，缺少凭证缺失的反例。")
            field("check", "对照原要求，证据不足。")
            page.locator("#f-outcome").select_option("退回修改")
            field("reason", "请补交缺失凭证的验证记录。")
            confirm("记录本次决定")
            page.get_by_text("已记录「退回修改」", exact=False).wait_for()
            shot("review")
            assert share(page, "预览 DSH 任务单") == first
            assert share(page, "预览 Codex 核对单").decode() == review
            team = share(page, "导出 EDone 会话")
            assert "虚构版本 7" not in team.decode() and "证据不足" not in team.decode()
            assert "data.csv" not in team.decode() and "足量签收" in team.decode()
            click(page, "新建修订")
            page.locator("#f-request").wait_for()
            assert page.locator("#exports button").count() == 0
            page.get_by_text("回看上一版意见", exact=False).click()
            assert "补交缺失凭证" in page.locator("#editor").inner_text()
            field("criteria", "新增演练，缺少签收日期时维持待核。")
            saved_file = receive(page, "下载档案")
            assert len(json.loads(saved_file)["data"]["versions"]) == 2
            click(page, "新任务")
            assert page.locator("#f-title").input_value() == ""
            page.locator("#file").set_input_files(send(saved_file))
            page.get_by_text("已载入个人记录", exact=False).wait_for()
            assert "新增演练" in page.locator("#f-criteria").input_value()
            edit = saved_file.replace(b"MX-02", b"MX-03")
            page.locator("#file").set_input_files(send(edit))
            page.get_by_text("档案和保存时的摘要不一致", exact=False).wait_for()
            assert "新增演练" in page.locator("#f-criteria").input_value()
            confirm("确认计划并准备交接")
            page.locator("#status").filter(has_text="请填写本版改动").wait_for()
            shot("rework")
            field("rework", "交付两条缺失凭证的反例。")
            confirm("确认计划并准备交接")
            assert page.locator("#f-result").input_value() == ""
            revised = share(page, "预览 DSH 任务单").decode()
            assert "新增演练" in revised and "虚构版本 7" not in revised and "证据不足" not in revised
            assert "交付两条缺失凭证" in revised and "请补交缺失凭证的验证记录" not in revised
            assert json.loads(share(page, "导出 EDone 会话"))["events"][-1]["kind"] == "next"
            assert not [r for r in requests if not r.startswith(("file:", "blob:"))]
            assert not errors, errors
            print("Personal sheet: confirmed changes, scopes, files, rework, save, reopen, mobile, no HTTP: ok")
            return team
        except Exception:
            print(errors, page.locator("#status").inner_text())
            if folder:
                page.screenshot(path=folder/"error.png", full_page=True)
            raise
        finally:
            browser.close()


def import_to_app(data):
    from demo.collaboration import preview
    with preview() as (pages, _, errors, _, _):
        page = pages["owner"]
        click(page, "全部协作")
        click(page, "录入会话")
        click(page, "本机导出")
        page.locator("dialog input[type=file]").set_input_files(send(data))
        for i, item in enumerate(json.loads(data)["events"], 1):
            assert page.get_by_label(f"第 {i} 条内容").input_value() == item["text"]
            assert page.get_by_label(f"第 {i} 条类型").input_value() == item["kind"]
        assert page.get_by_label("会话名称").input_value() == json.loads(data)["suggestedTitle"]
        page.get_by_label("会话名称").fill("个人计划转交")
        page.get_by_label("设备别名").fill("虚构电脑")
        page.get_by_label("我已逐条检查").check()
        click(page, "保存到我的会话")
        page.get_by_text("个人计划转交 · v1", exact=True).wait_for()
        page.get_by_label("最终采用的判断").wait_for()
        assert not errors, errors[:3]
        print("Personal export imported and checked in EDone as a private source, with correction: ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--team", action="store_true")
    opt = parser.parse_args()
    if opt.shots:
        opt.shots.mkdir(parents=True, exist_ok=False)
    draft = personal(opt.shots)
    if opt.team:
        import_to_app(draft)
