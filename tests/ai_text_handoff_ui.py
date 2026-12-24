"""Isolated browser contract: local A → staged AI source (no server/provider).

Run: SKYPILOT_CHROMIUM=/usr/bin/chromium python tests/ai_text_handoff_ui.py
This exercises the production sender, receiver and page with an unconfigured
session. It does not call a provider or claim a particular model is available.
"""
import os
import re
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

web = Path(__file__).resolve().parents[1] / "web"
html = (web / "index.html").read_text("utf-8")
# Keep actual panel markup and styling, stripping unrelated runtime modules.
modules = {"local-text.mjs", "ai-assistant.mjs"}
html = re.sub(r'<script\b[^>]*\bsrc="/([^"]+)"[^>]*></script>',
              lambda m: m[0] if m[1] in modules else "", html)
styles = {p.name for p in web.glob("*.css")}

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
                                 args=["--disable-background-networking", "--no-proxy-server"])
    tab = browser.new_page(service_workers="block")
    requests, unexpected, errors = [], [], []
    origin = "http://127.0.0.1:65431/"

    def route(r):
        req = r.request
        requests.append((req.method, req.url))
        if req.method != "GET" or not req.url.startswith(origin):
            unexpected.append(req.url)
            r.abort()
            return
        path = req.url[len(origin):]
        if not path:
            r.fulfill(body=html, content_type="text/html; charset=utf-8")
        elif path in modules | {"local-receipts.mjs","provider-route.mjs","quote-locator.mjs","local-file-label.mjs"}:
            r.fulfill(body=(web / path).read_bytes(), content_type="text/javascript")
        elif path in styles:
            r.fulfill(body=(web / path).read_bytes(), content_type="text/css")
        else:
            unexpected.append(req.url)
            r.abort()

    tab.route("**/*", route)
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.goto(origin, wait_until="networkidle")
    # Count events, not their contents. Only production code populates the draft.
    tab.evaluate("""() => {
      window.seen = 0;
      document.addEventListener('skypilot:ai-draft', e => {
        window.seen++;
        if (Object.keys(e.detail).join() !== 'text') throw Error('unexpected data');
      });
    }""")
    startup = len(requests)
    panel = tab.locator("#local-text")
    if not panel.evaluate("e => e.open"):
        panel.locator("summary").click()
    a, b = tab.locator("#local-text-a"), tab.locator("#local-text-b")
    go, recv = tab.locator("#local-text-ai-draft"), tab.locator("#ai-source")
    status = tab.locator("#local-text-status")
    mode = tab.locator("#local-text-mode")
    seen = lambda: tab.evaluate("window.seen")
    mode.select_option("compare")
    a.fill("left|only me|right")
    b.fill("sensitive B")
    tab.locator("#local-text-run").click()
    mode.select_option("unique")  # hidden B draft, never forwarded
    expect(b).to_be_hidden()
    a.evaluate("e => e.setSelectionRange(5,12)")
    assert seen() == 0
    go.evaluate("e => e.click()")
    assert seen() == 0
    go.press("Enter")  # real keyboard activation
    expect(recv).to_have_value("only me")
    expect(recv).to_be_focused()
    expect(status).to_contain_text("尚未发送")
    a.fill("do not overwrite")
    go.click()
    expect(recv).to_have_value("only me")
    expect(status).to_contain_text("未覆盖")
    recv.fill("")
    a.fill("x" * 7998 + "😀")
    go.click()
    expect(recv).to_have_value("x" * 7998 + "😀")
    recv.fill("")
    before = seen()
    a.fill("x" * 7999 + "😀")
    go.click()
    assert seen() == before
    expect(status).to_contain_text("未带入或截断")
    a.evaluate("e => e.setSelectionRange(7999,8000)")  # half of astral pair
    go.click()
    expect(status).to_contain_text("不完整")
    assert seen() == before
    a.evaluate("e => e.setSelectionRange(7999,8001)")
    go.click()
    expect(recv).to_have_value("😀")
    tab.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
    expect(a).to_have_value("")
    expect(recv).to_have_value("")
    before = seen()
    go.click()
    assert seen() == before
    a.fill("   ")
    go.click()
    assert seen() == before
    a.fill("will be discarded")
    panel.locator("summary").click()
    expect(a).to_have_value("")
    panel.locator("summary").click()
    go.click()
    assert seen() == before
    assert not errors and not unexpected and len(requests) == startup, (errors, unexpected, requests)
    browser.close()
print("PASS integrated Chromium sender+receiver: trusted keyboard/mouse, A/selection only, no overwrite, 8000 UTF-16 ceiling, Unicode, Stop/close, zero requests after startup")
