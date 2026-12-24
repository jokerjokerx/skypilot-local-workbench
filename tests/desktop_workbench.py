"""Test the actual extracted workbench using Chromium and local synthetic requests only."""
import json, os, re, sys
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

url, chromium = sys.argv[1:]
o = urlparse(url)
assert o.scheme == "http" and o.hostname == "127.0.0.1" and o.port and o.path in {"","/"} and not o.query and not o.fragment
base = url.rstrip("/")
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox", "--disable-dev-shm-usage"])
    page = browser.new_page(viewport={"width":375,"height":800})
    blocked, errors, calls = [], [], []
    # v0.9 reads configured AI capabilities on mount; metadata-only readiness is
    # distinct from sending image/audio/text or invoking a desktop action.
    def only_status(before):
        assert before and all(path=="/api/ai/status" and body=={} for path,body in before), before
    def guard(r):
        if not r.request.url.startswith(base+"/"):
            blocked.append(r.request.url);r.abort()
        else:
            if r.request.method=="POST":
                try: body=r.request.post_data_json
                except Exception: body="NOT-A-JSON-OBJECT"
                calls.append((r.request.url.removeprefix(base),body))
            r.continue_()
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.route("**/*",guard)
    page.goto(base+"/",wait_until="networkidle")
    expect(page.locator("h1")).to_have_text("今天要做什么？")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert len(page.locator("nav.task-hub a").all())==6
    expect(page.locator("#stock-workbench")).not_to_have_attribute("open","")
    expect(page.locator("#workbook")).to_be_hidden()
    for target in ["local-files","local-text","desktop-apps","window-preview","stock-workbench","stock-compare"]:
        page.locator("nav.task-hub a[href='#"+target+"']").click()
        expect(page.locator("#"+target)).to_have_attribute("open","")
    only_status(calls)
    a=page.locator("#local-text-a")
    a.fill("<script>no</script>\n合成\n合成")
    page.locator("#local-text").get_by_role("button",name="处理文本").click()
    expect(page.locator("#local-text").get_by_label("结果",exact=True)).to_have_value("<script>no</script>\n合成")
    only_status(calls)
    assert page.locator("#local-text script").count()==0
    page.locator("#desktop-apps-check").click()
    expect(page.locator("#desktop-apps-status")).to_contain_text("未启用图形桌面")
    only_status(calls[:-1])
    assert calls[-1]==("/api/desktop/status",{})
    assert page.locator("#desktop-apps-list button[disabled]").count()==4
    token=page.locator('meta[name=skypilot-session]').get_attribute("content")
    assert re.fullmatch(r'[A-F0-9]{48}',token)
    req=page.request
    headers={"Origin":base,"X-SkyPilot-Session":token,"Content-Type":"application/json"}
    def post(route,data,extra=None):
        return req.post(base+"/api/desktop/"+route,data=json.dumps(data),headers=headers if extra is None else extra)
    assert post("status",{"unexpected":True}).status==400
    for payload in [{"id":"/usr/bin/env"},{"id":"calculator","args":[]},{"id":["calculator"]},{"id":"term"},{"id":"files","path":"/"}]:
        assert post("open",payload).status==400
    assert post("open",{"id":"files"}, {"Content-Type":"application/json","Origin":base}).status==403
    assert post("open",{"id":"files"}, headers|{"Origin":"http://example.invalid"}).status==403
    for app in ["files","editor","calculator","settings"]:
        assert post("open",{"id":app}).json()["status"]=="disabled"
    page.locator("#stop").click()
    expect(a).to_have_value("")
    expect(page.locator("#desktop-apps-list button")).to_have_count(0)
    assert not blocked and not errors,(blocked,errors)
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    print(f"Chromium {browser.version}: 6 workbench targets, mobile width, local text, fixed launcher defaults/request validation and global stop passed.")
    browser.close()
