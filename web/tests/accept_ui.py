"""Chromium offline acceptance for the local UI. All routes and data here are synthetic."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
from urllib.parse import unquote

from openpyxl import Workbook, load_workbook
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ORIGIN = "http://127.0.0.1:43921"
SESSION = "fixture-session"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NAME = "合成仓库.xlsx"


def workbook():
    xp = Workbook()
    tab = xp.active
    tab.title = "每日库存"
    tab.append(["仓库", "商品", "单位", "数量"])
    tab.append(["甲仓", "仅用于测试", "箱", 3])
    out = BytesIO()
    xp.save(out)
    return out.getvalue()


WB = workbook()
requests = []
violations = []
errors = []
stops_pending = []
close_pending = []
hold = {"stop": False, "export": False}


def route_handler(route):
    req = route.request
    if not req.url.startswith(ORIGIN + "/"):
        violations.append(req.url)
        return route.abort()
    path = req.url.removeprefix(ORIGIN)
    if path == "/":
        return route.fulfill(content_type="text/html; charset=utf-8",
                             body=(ROOT / "index.html").read_text().replace("__SKYPILOT_SESSION__", SESSION))
    if path in ("/app.js", "/styles.css"):
        content = "text/javascript" if path.endswith("js") else "text/css"
        return route.fulfill(content_type=content, body=(ROOT / path[1:]).read_text())
    if path == "/favicon.ico":
        return route.fulfill(status=204)
    # Optional window module is checked as static structure only. Never open a screen picker.
    if path in ("/preview-mount.js", "/window-preview.js", "/local-files.mjs", "/local-receipts.mjs"):
        return route.fulfill(content_type="text/javascript", body="")
    if not path.startswith("/api/"):
        violations.append(path)
        return route.fulfill(status=404)
    assert req.method == "POST" and req.headers["x-skypilot-session"] == SESSION
    requests.append(path)
    if path == "/api/workbook/import":
        assert req.headers["content-type"] == MIME
        assert unquote(req.headers["x-skypilot-filename"]) == NAME
        assert req.post_data_buffer == WB
        return route.fulfill(json={
            "ok": True, "filename": NAME, "bookId": "book-1", "sheets": ["每日库存", "例外"],
            "warehousesBySheet": {"每日库存": ["甲仓", "乙仓"], "例外": ["丙仓"]},
        })
    data = json.loads(req.post_data)
    if path == "/api/workbook/preview":
        assert data == {"bookId": "book-1", "worksheet": "每日库存", "warehouse": "甲仓"}
        return route.fulfill(json={
            "ok": True, "viewId": "view-1",
            "view": {"sheet": "每日库存", "warehouse": "甲仓", "rowCount": 3, "hiddenRows": 1, "unknownRows": 1,
                     "units": [{"unit": "箱", "knownRows": 1, "unknownRows": 1, "knownTotal": "3.00001"},
                               {"unit": "斤", "knownRows": 1, "unknownRows": 0, "knownTotal": "7"}],
                     "rows": [{"sourceRow": 2, "warehouse": "甲仓", "product": "合成<甲>", "unit": "箱",
                               "quantity": "3.00001", "note": "测试备注"},
                              {"sourceRow": 3, "warehouse": "甲仓", "product": "合成乙", "unit": "箱",
                               "quantity": None, "note": ""}],
                     "warnings": ["合成检查提示"]},
        })
    if path == "/api/workbook/export":
        assert data == {"bookId": "book-1", "viewId": "view-1"}
        if hold["export"]:
            close_pending.append(route)
            return None
        return route.fulfill(content_type=MIME, body=WB,
                             headers={"Content-Disposition": "attachment; filename=synthetic.xlsx"})
    if path == "/api/stop":
        assert data == {}
        if hold["stop"]:
            stops_pending.append(route)
            return None
        return route.fulfill(json={"ok": True})
    violations.append(path)
    return route.fulfill(status=404)


def select_and_preview(page):
    if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
        page.locator("#stock-workbench > summary").click()
    page.locator("#workbook").set_input_files({"name": NAME, "mimeType": MIME, "buffer": WB})
    expect(page.locator("#status")).to_contain_text("请选择工作表")
    page.locator("#sheet").select_option("每日库存")
    assert page.locator("#warehouse-options option").count() == 2
    page.locator("#warehouse").fill("甲仓")
    page.locator("#run-preview").click()
    expect(page.locator("#row-count")).to_have_text("3")
    expect(page.locator("#unknown-count")).to_have_text("1")
    expect(page.locator("#units")).to_contain_text("箱：3.00001")
    expect(page.locator("#units")).to_contain_text("斤：7")
    expect(page.locator("#preview-scope")).to_contain_text("含 1 行隐藏源行")
    expect(page.locator("#row-window")).to_contain_text("显示 2 / 3 行")
    expect(page.locator("#rows")).to_contain_text("待核对")
    expect(page.locator("#rows")).to_contain_text("合成<甲>")


with sync_playwright() as p:
    chrome = os.environ.get("SKYPILOT_TEST_CHROMIUM") or shutil.which("chromium") or shutil.which("chromium-browser")
    assert chrome, "Install Chromium separately; this test never downloads a browser."
    browser = p.chromium.launch(executable_path=chrome, headless=True, args=["--disable-background-networking", "--disable-sync", "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    context = browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
    context.route("**/*", route_handler)
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(ORIGIN + "/")
    expect(page.locator("#status")).to_contain_text("等待选择")
    expect(page.locator("#run-preview")).to_be_disabled()
    assert not requests
    select_and_preview(page)
    page.locator("#open-review").click()
    expect(page.locator("#review")).to_be_visible()
    expect(page.locator("#review-summary")).to_contain_text("每日库存")
    expect(page.locator("#review-summary")).to_contain_text("其中隐藏源行")
    expect(page.locator("#close-review")).to_be_focused()
    assert requests.count("/api/workbook/export") == 0
    page.locator("#close-review").click()
    assert requests.count("/api/workbook/export") == 0
    page.locator("#open-review").click()
    with page.expect_download() as info:
        page.locator("#confirm-export").click()
    downloaded = info.value
    assert downloaded.suggested_filename == "SkyPilot-库存结果.xlsx"
    assert downloaded.path().read_bytes() == WB
    with downloaded.path().open("rb") as artifact:
        actual = load_workbook(artifact, read_only=True)
        assert actual["每日库存"]["D2"].value == 3
        actual.close()

    # An independent delayed reply cannot revive an export after global Stop.
    expect(page.locator("#open-review")).to_be_disabled()
    page.locator("#run-preview").click()
    expect(page.locator("#open-review")).to_be_enabled()
    hold["export"] = True
    hold["stop"] = True
    observed_downloads = []
    page.on("download", lambda d: observed_downloads.append(d.suggested_filename))
    page.evaluate("document.addEventListener('skypilot:stop', () => { window.stops = (window.stops || 0) + 1; })")
    page.locator("#open-review").click()
    page.locator("#confirm-export").click()
    expect(page.locator("#review-status")).to_contain_text("正在生成")
    assert len(close_pending) == 1
    page.keyboard.press("Escape")
    expect(page.locator("#status")).to_contain_text("页面已清空")
    expect(page.locator("#review")).not_to_be_visible()
    assert page.locator("#workbook").evaluate("node => node.files.length") == 0
    assert not page.locator("#rows").text_content()
    assert not page.locator("#review-summary").text_content()
    assert page.evaluate("window.stops") == 1
    assert len(stops_pending) == 1
    close_pending.pop().fulfill(content_type=MIME, body=WB)
    stops_pending.pop().fulfill(json={"ok": True})
    expect(page.locator("#status")).to_contain_text("已停止并清空")
    assert not observed_downloads
    expect(page.locator("#open-review")).to_be_disabled()

    # Narrow browser layout must not create page-level horizontal overflow.
    page.set_viewport_size({"width": 375, "height": 700})
    select_and_preview(page)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    assert not violations, violations
    browser.close()
print("PASS Chromium synthetic routes: file upload, sheet/warehouse, precise totals/unknowns, explicit review, real download/reopen, Stop and late-response guard, mobile width, zero outside requests.")
