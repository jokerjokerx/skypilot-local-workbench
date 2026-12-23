"""Real Chromium and owned loopback workbook backend, with synthetic data only."""
import argparse
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

p = argparse.ArgumentParser(description=__doc__)
for name in ("project", "dotnet", "chromium"):
    p.add_argument("--" + name, required=True, type=Path)
a = p.parse_args()
sys.path.insert(0, str(a.project / "tests"))
from http_integration import Harness, SHEET, fixture, verify_offline_interfaces

assert verify_offline_interfaces(), "Required: already-isolated loopback-only verification environment."
web = Path(__file__).resolve().parents[1]
build = a.project / "app/bin/Release/net10.0"
with tempfile.TemporaryDirectory(prefix="skypilot-intent-test-") as t:
    root = Path(t)
    app = root / "app"
    shutil.copytree(build, app)
    for n in ("app.js", "index.html", "styles.css"):
        shutil.copy2(web / n, app / "web" / n)
    source = root / "路由合成输入.xlsx"
    source.write_bytes(fixture()[0])
    h = Harness(SimpleNamespace(cwd=str(root), node=shutil.which("node")),
                [str(a.dotnet), str(app / "SkyPilot.LinuxDesk.dll")], root)
    try:
        h.start()
        h.verify_page()
        calls, outside, errors = [], [], []
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=str(a.chromium), headless=True,
                args=["--disable-background-networking", "--disable-sync", "--no-proxy-server",
                      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
            ctx = browser.new_context(viewport={"width": 1200, "height": 850}, service_workers="block")

            def gate(route):
                req = route.request
                if not req.url.startswith(h.base + "/"):
                    outside.append(req.url)
                    return route.abort()
                if req.method == "POST":
                    calls.append((req.url.removeprefix(h.base), req.post_data if req.url.rsplit("/", 1)[-1] != "import" else None))
                return route.continue_()

            ctx.route("**/*", gate)
            page = ctx.new_page()
            page.on("pageerror", lambda err: errors.append(str(err)))
            assert page.goto(h.base + "/").ok
            task, status, submit = (page.locator("#" + name) for name in ("task-text", "task-status", "task-submit"))

            def say(text, status_part):
                task.fill(text)
                submit.click()
                expect(status).to_contain_text(status_part)

            say("查找昨天的库存表", "请手动选择昨天的库存表")
            assert not calls
            page.evaluate("""() => {
                const node = document.createElement('details');
                node.id = 'folder-workbooks';
                const summary = document.createElement('summary');
                summary.textContent = '合成的可选面板';
                node.append(summary);
                document.querySelector('main').append(node);
            }""")
            say("查找昨天的库存表", "未读取任何目录")
            expect(page.locator("#folder-workbooks summary")).to_be_focused()
            assert page.locator("#folder-workbooks").evaluate("element => element.open")
            assert not calls

            if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
                page.locator("#stock-workbench > summary").click()
            page.locator("#workbook").set_input_files(str(source))
            expect(page.locator("#status")).to_contain_text("请选择工作表")
            before = len(calls)
            say("不要查看深圳仓，也别另存", "没有执行任务")
            say("看看深圳和广州仓", "仓库范围不唯一")
            assert len(calls) == before
            say("帮我看看深圳仓还有什么？", "已核对所选范围")
            expect(page.locator("#sheet")).to_have_value(SHEET)
            expect(page.locator("#warehouse")).to_have_value("深圳")
            expect(page.locator("#row-count")).to_have_text("4")
            expect(page.locator("#unknown-count")).to_have_text("1")
            expect(page.locator("#review")).not_to_be_visible()
            assert calls[-1][0] == "/api/workbook/preview"
            assert "看看" not in calls[-1][1] and "还有什么" not in calls[-1][1]
            say("把这个表的深圳库存另存一份", "只有单独点击确认才会下载")
            expect(page.locator("#review")).to_be_visible()
            expect(page.locator("#review-summary")).to_contain_text("深圳")
            expect(page.locator("#confirm-export")).to_be_enabled()
            assert not [call for call, _ in calls if call == "/api/workbook/export"]
            page.locator("#close-review").click()
            say("重新预览全部仓库", "已核对所选范围")
            expect(page.locator("#warehouse")).to_have_value("")
            expect(page.locator("#row-count")).to_have_text("6")
            page.keyboard.press("Escape")
            expect(task).to_have_value("")
            expect(status).to_have_text("")
            expect(page.locator("#status")).to_contain_text("已停止并清空")
            assert not errors and not outside, (errors, outside)
            browser.close()
        print("PASS actual Chromium + LinuxDesk loopback; finder focus-only (synthetic panel); no folder, OS, capture, or browser action.")
        print("PASS real workbook: negation/ambiguity/no request; exact Shenzhen (4) and all (6); review only, no export; Stop cleared task.")
        print("PASS original task phrase never sent to backend; no external requests or model.")
    finally:
        h.close()
