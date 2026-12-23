"""Load the unchanged v05 app markup and nav module using offline Playwright routes."""
from pathlib import Path
import json
import sys
from playwright.sync_api import sync_playwright, expect

base = Path(sys.argv[1])
html = (base / "index.html").read_text("utf-8")
nav = (base / "desktop-nav.mjs").read_text("utf-8")
root = "http://localhost:9487/"
targets = ("local-files", "local-text", "window-preview", "stock-workbench", "stock-compare")
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=sys.argv[2], args=['--no-sandbox'])
    page = browser.new_page(viewport={"width": 780, "height": 900})
    nonstatic = []
    def route(r):
        url = r.request.url
        if url == root:
            r.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
        elif url == root + "desktop-nav.mjs":
            r.fulfill(status=200, content_type="text/javascript; charset=utf-8", body=nav)
        elif url.startswith(root) and url.endswith((".js",".mjs",".css")):
            typ = "text/css" if url.endswith(".css") else "text/javascript"
            r.fulfill(status=200, content_type=typ, body="")
        else:
            nonstatic.append((r.request.method,url))
            r.abort()
    page.route("**/*",route)
    for target in targets:
        page.goto(root+"#"+target)
        anchor = page.locator("#"+target)
        expect(anchor).to_be_visible()
        if target != "stock-workbench":
            expect(anchor).to_have_attribute("open","")
    assert not nonstatic, nonstatic
    print(json.dumps({"browser":browser.version,"deep_links":list(targets),
                      "mechanism":"unmodified v0.5.0 desktop-nav with fixture app assets; no native browser opener"}))
    browser.close()
