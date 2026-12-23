"""Offline Chromium test of local-text assets, with synthetic data only."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import json
import sys

web = Path(__file__).resolve().parents[1]
assets = {
    "/": ("text/html", '<!doctype html><meta charset="utf-8"><style>body { line-height: 24px } button, select { min-height: 28px }</style><link rel="stylesheet" href="/local-text.css"><script type="module" src="/local-text.mjs"></script>' + (web / "tests/local-text.html").read_text()),
    "/local-text.css": ("text/css", (web / "local-text.css").read_text()),
    "/local-receipts.mjs": ("text/javascript", (web / "local-receipts.mjs").read_text()),
    "/local-text.mjs": ("text/javascript", (web / "local-text.mjs").read_text()),
}
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=sys.argv[1], args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 360, "height": 900})
    denied_routes = []
    def route(request):
        path = request.request.url.removeprefix("http://localhost:9382")
        asset = assets.get(path)
        if asset and request.request.method == "GET" and request.request.post_data is None:
            request.fulfill(status=200, content_type=asset[0], body=asset[1])
        else:
            denied_routes.append(request.request.url)
            request.abort()
    page.route("**/*", route)
    page.add_init_script("""
    window.textFixture = { writes: [], deny: false, pending: false };
    Object.defineProperty(navigator, 'clipboard', { value: {
      writeText(value) {
        textFixture.writes.push(value);
        if (textFixture.deny) return Promise.reject(new Error('test'));
        if (textFixture.pending) return new Promise(resolve => { textFixture.resolve = resolve; });
        return Promise.resolve();
      },
      readText() { throw new Error('unexpected clipboard read'); }
    } });
    """)
    page.goto("http://localhost:9382/")
    panel = page.locator("#local-text")
    panel.locator("summary").click()
    a, b = page.get_by_label("原文 A"), page.get_by_label("对照 B")
    status, result = page.locator("#local-text-status"), page.get_by_label("结果", exact=True)
    run, copy = page.get_by_role("button", name="处理文本"), page.get_by_role("button", name="复制结果")
    expect(result).to_be_hidden()
    assert page.evaluate("textFixture.writes") == []
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    paste = lambda field, text: field.evaluate("(e, value) => { e.value = value; e.dispatchEvent(new Event('input', { bubbles: true })); }", text)
    paste(a, "<img src=x>\n清单\n清单")
    run.click()
    expect(result).to_have_value("<img src=x>\n清单")
    assert panel.locator("img").count() == 0
    assert page.evaluate("textFixture.writes") == []
    copy.click()
    expect(status).to_have_text("已复制结果到系统剪贴板。")
    assert page.evaluate("textFixture.writes") == ["<img src=x>\n清单"]

    page.get_by_label("处理方式").select_option("compare")
    expect(result).to_be_hidden()
    paste(b, "清单\n新增")
    run.click()
    expect(result).to_have_value('B 较 A 新增 1 行、减少 2 行（忽略重排）。\n−1 × "<img src=x>"\n−1 × "清单"\n+1 × "新增"')
    page.evaluate("textFixture.deny = true")
    copy.click()
    expect(status).to_contain_text("手动复制")
    expect(result).to_be_focused()

    page.evaluate("textFixture.deny = false; textFixture.pending = true")
    copy.click()
    page.evaluate("document.dispatchEvent(new Event('skypilot:stop')); textFixture.resolve()")
    expect(a).to_have_value("")
    expect(b).to_have_value("")
    expect(result).to_have_value("")
    expect(result).to_be_hidden()
    expect(status).to_contain_text("已清空文本")
    paste(a, "closing wipes input")
    panel.locator("summary").click()
    expect(a).to_have_value("")
    panel.locator("summary").click()
    paste(a, "x" * 50_001)
    run.click()
    expect(status).to_contain_text("没有截断或处理")
    expect(result).to_be_hidden()
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    assert not denied_routes, denied_routes
    print(json.dumps({"browser": browser.version, "verified": ["mobile-width", "local processing", "safe text rendering", "copy opt-in", "clipboard denial fallback", "late copy after stop", "clear on close", "input budget", "no runtime network/persistence"]}))
    browser.close()
