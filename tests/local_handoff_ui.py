"""Chromium acceptance for the integrated local file → text workflow using synthetic fixtures.

Usage: SKYPILOT_CHROMIUM=/path/to/chromium python tests/local_handoff_ui.py http://127.0.0.1:PORT
"""
import os
import sys
from urllib.parse import urlparse
from playwright.sync_api import expect, sync_playwright

base = sys.argv[1].rstrip("/")
p = urlparse(base)
assert p.scheme == "http" and p.hostname == "127.0.0.1" and p.port and not (p.path or p.query or p.fragment)
literal = '<script src="https://example.invalid/no-send"></script>'
decoded = "测试行\n" + literal + "\n测试行"
expected = "测试行\n" + literal
requests, external, errors = [], [], []

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
        args=["--disable-background-networking","--disable-sync","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    context = browser.new_context(service_workers="block")
    page = context.new_page()

    def route_handler(route):
        if route.request.url.startswith(base+"/"):
            path=route.request.url.removeprefix(base)
            # App startup can read capabilities. Never exempt a submit, extra field, URL, or other method.
            body=route.request.post_data_json if path=="/api/ai/status" and route.request.method=="POST" else None
            requests.append((route.request.method,path,body))
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    page.route("**/*", route_handler)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""window.testReads = 0;
    for (const method of ['readAsArrayBuffer','readAsDataURL']) {
      const saved = FileReader.prototype[method];
      FileReader.prototype[method] = function (blob) {
        window.testReads++; return saved.call(this, blob);
      };
    }""")
    page.goto(base+"/",wait_until="networkidle")
    fp = page.locator("#local-files")
    tp = page.locator("#local-text")
    lf = lambda key: fp.locator("[data-local-"+key+"]")
    txt = lambda key: tp.locator("#local-text-"+key)

    def select(file="合成笔记.html", content=decoded):
        with page.expect_file_chooser() as chooser:
            lf("pick-list").click()
        chooser.value.set_files([{"name":file,"mimeType":"text/plain","buffer":content.encode()}])
        expect(lf("status")).to_contain_text("1 / 1")

    def preview():
        lf("results").get_by_role("button").click()

    fp.locator("summary").click()
    select()
    expect(lf("send")).to_be_hidden()
    assert page.evaluate("window.testReads") == 0
    preview()
    expect(lf("view").locator("pre")).to_contain_text(literal)
    expect(lf("view").locator("script")).to_have_count(0)
    expect(lf("send")).to_be_visible()
    assert page.evaluate("window.testReads") == 1
    lf("send").evaluate("(button) => button.click()")  # not a user activation
    expect(txt("a")).to_have_value("")
    lf("send").click()
    expect(txt("a")).to_have_value(decoded)
    expect(txt("run")).to_be_visible()
    expect(txt("result")).to_be_hidden()
    assert page.evaluate("window.testReads") == 1
    txt("run").click()
    expect(txt("output")).to_have_value(expected)
    expect(txt("status")).to_contain_text("移除 1")
    expect(tp.locator("script")).to_have_count(0)

    # Existing compare text, mode and already-derived result survive refused handoff.
    txt("mode").select_option("compare")
    txt("a").fill("原稿仍在\n一行")
    txt("b").fill("对照仍在")
    txt("run").click()
    prior = txt("output").input_value()
    lf("send").click()
    expect(lf("handoff-status")).to_contain_text("未覆盖")
    expect(txt("mode")).to_have_value("compare")
    expect(txt("a")).to_have_value("原稿仍在\n一行")
    expect(txt("b")).to_have_value("对照仍在")
    expect(txt("output")).to_have_value(prior)
    assert page.evaluate("window.testReads") == 1

    # A 50,000-code-unit document is accepted; 50,001 and a 64-KiB prefix are refused.
    txt("clear").click()
    select("上界.txt", "x"*49_998+"😀")
    preview()
    expect(lf("send")).to_be_visible()
    lf("send").click()
    assert txt("a").evaluate("(el) => el.value.length") == 50000
    txt("clear").click()
    select("超限.txt", "x"*49_999+"😀")
    preview()
    expect(lf("handoff-status")).to_contain_text("50,000")
    expect(lf("send")).to_be_hidden()
    expect(txt("a")).to_have_value("")
    select("被截断.txt", "x"*65537)
    preview()
    expect(lf("info")).to_contain_text("64 KiB")
    expect(lf("send")).to_be_hidden()
    expect(txt("a")).to_have_value("")

    select()
    preview()
    expect(lf("send")).to_be_visible()
    fp.locator("summary").click()
    expect(lf("status")).to_contain_text("未选择")
    fp.locator("summary").click()
    expect(lf("send")).to_be_hidden()
    expect(lf("results").locator("li")).to_have_count(0)
    expect(txt("a")).to_have_value("")
    select()
    preview()
    expect(lf("send")).to_be_visible()
    lf("send").click()
    expect(txt("a")).to_have_value(decoded)
    tp.locator("summary").click()
    expect(txt("a")).to_have_value("")
    page.locator("#stop").click()
    expect(lf("send")).to_be_hidden()
    expect(lf("status")).to_contain_text("未选择")
    expect(txt("a")).to_have_value("")
    assert [(m,path) for m,path,body in requests if m!="GET" and not (m=="POST" and path=="/api/ai/status" and body=={})] == [("POST","/api/stop")]
    assert not external and not errors, (external, errors)
    browser.close()
print("PASS browser picker → preview → trusted send → manual analysis; no reread; literal HTML; compare preserved; exact UTF-16 boundary; finder/text close and Stop; no file network requests")
