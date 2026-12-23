"""Real Chromium + built LinuxDesk over owned IPv4 loopback. Synthetic test input only."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WEB.parent / "tests"))
from http_integration import Harness, SHEET, fixture, reopen_xlsx, verify_offline_interfaces

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--dotnet", type=Path, required=True)
parser.add_argument("--app", type=Path, required=True)
parser.add_argument("--chromium", type=Path, required=True)
a = parser.parse_args()
suite = ["app.js", "index.html", "styles.css", "preview-mount.js", "window-preview.js", "local-files.mjs"]
assert verify_offline_interfaces(), "The test environment must already expose only loopback."
assert a.app.name == "SkyPilot.LinuxDesk.dll" and a.app.is_file()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


BUILD_HASH = digest(a.app)
with tempfile.TemporaryDirectory(prefix="skypilot-live-ui-") as t:
    root = Path(t)
    os.chmod(root, 0o700)
    app = root / "app"
    shutil.copytree(a.app.parent, app)
    for name in suite:
        shutil.copy2(WEB / name, app / "web" / name)
    binary = app / a.app.name
    assert digest(binary) == BUILD_HASH
    raw, expected = fixture(extra=61)
    source = root / "独立合成日常输入.xlsx"
    source.write_bytes(raw)
    initial_hash = digest(source)

    h = Harness(SimpleNamespace(cwd=str(root), node=shutil.which("node")), [str(a.dotnet), str(binary)], root)
    try:
        h.start()
        h.verify_page()
        initial_inventory = list(h.stages())
        blocked, page_errors, seen = [], [], []
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=str(a.chromium), headless=True,
                args=["--disable-background-networking", "--disable-sync", "--no-proxy-server",
                      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
            ctx = browser.new_context(viewport={"width": 1366, "height": 850}, service_workers="block")
            def only_app(route):
                url = route.request.url
                if not url.startswith(h.base + "/"):
                    blocked.append(url)
                    return route.abort()
                seen.append((route.request.method, url.removeprefix(h.base)))
                return route.continue_()
            ctx.route("**/*", only_app)
            page = ctx.new_page()
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            response = page.goto(h.base + "/")
            assert response.ok
            expect(page.locator("#status")).to_contain_text("等待选择")
            expect(page.locator("#run-preview")).to_be_disabled()
            assert not [r for r in seen if r[0] == "POST"]
            assert page.locator("#browser-practice").count() == 1
            expect(page.locator("#window-preview-video")).not_to_be_visible()

            if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
                page.locator("#stock-workbench > summary").click()
            page.locator("#workbook").set_input_files(str(source))
            expect(page.locator("#status")).to_contain_text("请选择工作表")
            page.locator("#sheet").select_option(SHEET)
            assert sorted(page.locator("#warehouse-options option").evaluate_all("opts=>opts.map(o=>o.value)")) == ["南宁", "广州", "深圳"]
            page.locator("#warehouse").fill("深圳")
            page.locator("#run-preview").click()
            expect(page.locator("#row-count")).to_have_text("65")
            expect(page.locator("#unknown-count")).to_have_text("1")
            expect(page.locator("#unit-count")).to_have_text("2")
            expect(page.locator("#units")).to_contain_text("箱：1897 · 1 行待核对")
            expect(page.locator("#units")).to_contain_text("斤：3.125")
            expect(page.locator("#preview-scope")).to_contain_text("含 1 行隐藏源行")
            expect(page.locator("#row-window")).to_have_text("显示 60 / 65 行")
            assert page.locator("#rows tr").count() == 60
            assert page.locator("#rows").get_by_text("广州", exact=True).count() == 0

            page.locator("#open-review").click()
            expect(page.locator("#review")).to_be_visible()
            expect(page.locator("#review-summary")).to_contain_text(source.name)
            expect(page.locator("#review-summary")).to_contain_text("深圳")
            expect(page.locator("#close-review")).to_be_focused()
            assert ("POST", "/api/workbook/export") not in seen
            page.locator("#close-review").click()
            assert ("POST", "/api/workbook/export") not in seen
            page.locator("#open-review").click()
            with page.expect_download() as result:
                page.locator("#confirm-export").click()
            actual = result.value
            assert actual.suggested_filename == "SkyPilot-库存结果.xlsx"
            payload = actual.path().read_bytes()
            reopen_xlsx(payload, expected)
            assert digest(source) == initial_hash
            expect(page.locator("#open-review")).to_be_disabled()
            print("PASS workbook via real browser/API: 65 filtered rows, 60 shown; 1 hidden, 1 unknown, exact separate unit totals.")
            print("PASS explicit review; real downloaded XLSX independently reopens with all 65 matching rows, unknown blank and original unchanged.")

            # Establish a fresh outstanding preview before global Stop, so server revocation is independent of export consumption.
            with page.expect_response(lambda r: r.url == h.base + "/api/workbook/preview" and r.status == 200) as fresh:
                page.locator("#run-preview").click()
            view_id = fresh.value.json()["viewId"]
            book_id = fresh.value.request.post_data_json["bookId"]
            page.locator("#open-review").click()

            with page.expect_response(lambda r: r.url == h.base + "/api/stop" and r.status == 200):
                page.keyboard.press("Escape")
            expect(page.locator("#status")).to_contain_text("已停止并清空")
            expect(page.locator("#review")).not_to_be_visible()
            assert page.locator("#workbook").evaluate("e=>e.files.length") == 0
            assert not page.locator("#rows").text_content()
            assert not page.locator("#review-summary").text_content()
            expect(page.locator("#open-review")).to_be_disabled()
            h.parse(h.request("/api/workbook/export", method="POST", body={"bookId": book_id, "viewId": view_id}),
                    "old not-yet-exported preview after Stop", ok=False)
            assert list(h.stages()) == initial_inventory
            print("PASS real Stop cleared browser DOM/file and deleted staged source; independent old view replay returned no attachment.")
            assert not page_errors, page_errors
            assert not blocked, "Unexpected outside route attempted"
            print("PASS Chromium used actual app responses on one IPv4 loopback origin; zero outside requests; no display chooser.")
            browser.close()
        print("BINARY_SHA256", BUILD_HASH)
        print("app.js SHA256", digest(app / "web" / "app.js"))
        print("index.html SHA256", digest(app / "web" / "index.html"))
    finally:
        h.close()
