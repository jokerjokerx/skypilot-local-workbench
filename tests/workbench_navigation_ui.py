#!/usr/bin/env python3
"""Synthetic task switching against one owned, actually running SkyPilot Linux release.
Usage: python tests/workbench_navigation_ui.py <own-loopback-url> <chromium> [evidence-dir]
Set SKYPILOT_COMPARE_BASELINE=1 to record, not assert, the original home-navigation behavior.
"""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

url, executable, *evidence = sys.argv[1:]
u = urlsplit(url)
assert (u.scheme, u.hostname, u.username, u.password) == ("http", "127.0.0.1", None, None)
assert u.port and 1024 <= u.port <= 65535 and u.path in ("", "/") and not (u.query or u.fragment)
base = url.rstrip("/") + "/"
targets = ("local-files", "local-text", "desktop-apps", "window-preview", "stock-workbench", "stock-compare")
out = Path(evidence[0]) if evidence else None
before = os.environ.get("SKYPILOT_COMPARE_BASELINE") == "1"
sizes = [(320,640),(375,812),(430,820),(740,700),(960,480),(1280,800)]
if out: out.mkdir(parents=True, exist_ok=True)

with TemporaryDirectory(prefix="skypilot-nav-synthetic-") as directory, sync_playwright() as pw:
    path = Path(directory) / "合成导航样本.txt"
    path.write_bytes(b"demo view\n")
    browser = pw.chromium.launch(executable_path=executable, args=["--disable-background-networking","--disable-dev-shm-usage","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    context = browser.new_context(viewport={"width":1280,"height":800}, locale="zh-CN", reduced_motion="reduce")
    page = context.new_page()
    calls, outside, errors, loads = [], [], [], []
    def guard(r):
        if not r.request.url.startswith(base):
            outside.append(r.request.url)
            return r.abort()
        if r.request.is_navigation_request() and r.request.resource_type == "document":
            loads.append(r.request.url)
        if r.request.method != "GET":
            calls.append((r.request.method, r.request.url))
        return r.continue_()
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.route("**/*",guard)
    page.goto(base)
    nav = page.locator("nav.task-hub")
    brand = page.locator("a.brand")
    desk = page.locator("#local-files")
    text = page.locator("#local-text-a")
    marker = "合成待处理的草稿\n第二行"
    if out: page.screenshot(path=str(out/("before-desktop.png" if before else "desktop.png")))
    for width,height in sizes:
        page.set_viewport_size({"width":width,"height":height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(width,height)
        expect(brand).to_be_in_viewport()
        if not before:
            for item in (brand,page.locator("#task-palette-button"),page.locator("#stop"),*nav.get_by_role("link").all()):
                rect = item.bounding_box()
                assert rect and rect["height"] >= 44 and rect["width"] >= 44, (width,rect)
                assert 0 <= rect["x"] and rect["x"]+rect["width"]<=width+.1, (width,rect)
        if width==375 and out: page.screenshot(path=str(out/("before-mobile.png" if before else "mobile.png")))
    page.set_viewport_size({"width":375,"height":812})
    nav.locator('[href="#local-files"]').click()
    with page.expect_file_chooser() as choose: desk.locator("[data-local-pick-list]").click()
    choose.value.set_files(path)
    expect(desk.locator("[data-local-results]")).to_contain_text(path.name)
    nav.locator('[href="#local-text"]').click()
    text.fill(marker)
    brand.click()
    draft = text.input_value(); selected = desk.locator("[data-local-results] li").count()
    report = {"browser":browser.version,"afterHome":{"draftKept":draft==marker,"filesKept":selected==1,"documentRequests":len(loads)}}
    if before:
        print(json.dumps(report));browser.close();sys.exit(0)
    assert draft==marker and selected==1 and len(loads)==1,report
    home=page.locator("#desk-tools")
    expect(home).to_be_in_viewport()
    expect(nav.locator('[href="#local-text"]')).to_be_focused()
    # All six top-level links via literal keyboard activation. Re-activate the same target
    # after a manual collapse. Returning to the deck must never close an unrelated tool.
    for target in targets:
        link=nav.locator('[href="#'+target+'"]')
        link.focus();page.keyboard.press("Enter")
        panel=page.locator("#"+target)
        expect(panel).to_have_attribute("open","")
        summary=panel.locator(":scope > summary")
        expect(summary).to_be_focused()
        # A sticky top bar must not cover the focused item after following a deep link.
        geometry=summary.evaluate("""e=>{const r=e.getBoundingClientRect(), h=document.querySelector('.topbar');
             return [r.top,r.bottom,innerHeight,getComputedStyle(h).position==='sticky'?h.getBoundingClientRect().bottom:0]}""")
        assert geometry[0] >= geometry[3]-1 and geometry[1] <= geometry[2]+1,geometry
        if target=="desktop-apps":
            summary.press("Enter")
            expect(panel).not_to_have_attribute("open","")
            link.focus();page.keyboard.press("Enter")
            expect(summary).to_be_focused()
            expect(panel).to_have_attribute("open","")
        brand.click()
        expect(link).to_be_focused()
    assert text.input_value()==marker and desk.locator("[data-local-results] li").count()==1
    # Tab reaches the next card; navigation focus is never left in the page body.
    nav.locator('[href="#local-files"]').focus()
    page.keyboard.press("Enter")
    brand.click()
    page.keyboard.press("Tab")
    expect(nav.locator('[href="#local-text"]')).to_be_focused()
    # Back/forward moves between the same document's menu and the owning tool.
    page.go_back();expect(page.locator("#local-files > summary")).to_be_focused()
    page.go_forward();expect(nav.locator('[href="#local-files"]')).to_be_focused()
    assert text.input_value()==marker and not calls and len(loads)==1
    # Palette navigation deliberately does not change the URL; returning still
    # restores the card for the currently used tool without closing it.
    page.keyboard.press("Control+k")
    page.locator("#task-palette-query").fill("处理文本")
    page.keyboard.press("Enter")
    expect(page.locator("#local-text > summary")).to_be_focused()
    brand.click()
    expect(nav.locator('[href="#local-text"]')).to_be_focused()
    # At short landscape heights, don't pin tool chrome over the form.
    page.set_viewport_size({"width":740,"height":350})
    assert page.locator(".topbar").evaluate("e=>getComputedStyle(e).position")!="sticky"
    # Deep-link launch: open the named tool (no action before explicit user input).
    fresh = browser.new_page(viewport={"width":320,"height":640})
    fresh.route("**/*",guard)
    fresh.goto(base+"#local-text")
    expect(fresh.locator("#local-text > summary")).to_be_focused()
    expect(fresh.locator("#local-text-a")).to_have_value("")
    expect(fresh.get_by_role("button",name="任务面板")).to_be_visible()
    fresh.close()
    assert len(loads)==2 and not calls and not outside and not errors,(calls,outside,errors)
    assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
    assert path.read_bytes()==b"demo view\n"
    # Input.imeSetComposition uses Chromium's editing engine; Escape from the keyboard
    # is a trusted keydown with isComposing=true, not a synthetic DOM event.
    peer=page.context.new_page()
    peer.route("**/*",guard)
    peer.goto(base+"#local-text")
    peer.locator("#local-text-a").fill("合成的另一标签草稿")
    page.evaluate("""window.compositionEsc=null;document.addEventListener('keydown',e=>{
        if (e.key==='Escape') window.compositionEsc=[e.isTrusted,e.isComposing,e.defaultPrevented];
    });""")
    text.fill(marker)
    text.press("End")
    cdp=page.context.new_cdp_session(page)
    cdp.send("Input.imeSetComposition",{"text":"ni","selectionStart":2,"selectionEnd":2})
    expect(text).to_have_value(marker+"ni")
    page.keyboard.press("Escape")
    assert page.evaluate("window.compositionEsc")==[True,True,False]
    assert text.input_value().startswith(marker) and not calls
    expect(peer.locator("#local-text-a")).to_have_value("合成的另一标签草稿")
    page.locator("#stop").click()
    expect(text).to_have_value("")
    expect(peer.locator("#local-text-a")).to_have_value("")
    assert calls==[("POST",base+"api/stop")] and not errors and not outside
    report.update({"widths":[v[0] for v in sizes],"keyboardRoutes":6,"deepLink":True,
      "trustedImeEscapeKeptTwoDrafts":True,"explicitStopClearedTwoDrafts":True,
      "draftAndSelectedFilePreserved":True,"backForward":True,"sameHashReopen":True,
      "navigationHadNoNetworkWrites":True,"externalRequests":0,"minTargetPx":44,"tapChecks":len(sizes)*9})
    print(json.dumps(report,ensure_ascii=False))
    browser.close()
