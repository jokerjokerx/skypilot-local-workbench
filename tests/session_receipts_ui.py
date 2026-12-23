"""Real Chromium, two local tabs, synthetic files and simulated desktop response only."""
import os
from pathlib import Path
import struct
import sys
from time import monotonic
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
import zlib
from playwright.sync_api import expect, sync_playwright
from http_integration import fixture, SHEET

base = sys.argv[1].rstrip("/")
u = urlparse(base)
assert u.scheme == "http" and u.hostname == "127.0.0.1" and u.port and not (u.path or u.query or u.fragment)
PREVIEW = "已显示所选本机文本预览"
IMAGE = "已显示所选本机图片预览"
HANDOFF = "已将所选文件的完整文本送到文本工具"
TEXT = "已完成本机文本处理"
DUPE = "已完成所选范围内符合读取条件的重复检查"
PARTIAL = "重复检查已返回部分结果；部分文件读取失败"
DOWNLOAD = "已将库存副本交给浏览器下载，未核实是否保存到磁盘"
DESKTOP = "已向系统发出应用启动请求，未核实窗口是否打开"
raw = "合成敏感标记（不应出现在回执）\n<script>unexpected()</script>\n"
name = "绝不出现在回执的文件名.txt"

def png_chunk(tag, data):
    return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))

def png():
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
            + png_chunk(b"IDAT",zlib.compress(b"\0\xff\x80\0")) + png_chunk(b"IEND",b""))

with TemporaryDirectory(prefix="synthetic-receipts-") as tmp, sync_playwright() as pw:
    wb = Path(tmp)/"仅合成工作簿.xlsx"
    wb.write_bytes(fixture()[0])
    browser=pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
        args=["--disable-background-networking","--disable-sync","--no-proxy-server",
              "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    ctx=browser.new_context(service_workers="block",accept_downloads=True)
    requests, outside, errors, held=[],[],[],[]
    next_desktop=["unavailable","started","hold","hold"]

    def route(r):
        if not r.request.url.startswith(base+"/"):
            outside.append(r.request.url);r.abort();return
        path=r.request.url.removeprefix(base)
        requests.append((r.request.method,path))
        if path=="/api/desktop/status":
            r.fulfill(json={"ok":True,"enabled":True,"entries":[{"id":"editor","label":"虚构编辑器","available":True}]})
        elif path=="/api/desktop/open":
            status=next_desktop.pop(0)
            if status=="hold":
                held.append(r)
            else:
                r.fulfill(json={"ok":True,"status":status,"message":"合成桌面响应"})
        else:r.continue_()
    ctx.route("**/*",route)
    ctx.add_init_script("""window.receiptTestHold = false; window.receiptHeldRead = [];
    window.receiptTestBroken = false;
    const original = FileReader.prototype.readAsArrayBuffer;
    FileReader.prototype.readAsArrayBuffer = function(blob) {
        if (window.receiptTestBroken && blob.name === '选中的独立副本.txt') {
            queueMicrotask(()=>{this.onerror();this.onloadend();});
            return;
        }
        if (window.receiptTestHold) {
            const complete = this.onload;
            this.onload = event => window.receiptHeldRead.push(()=>complete.call(this,event));
        }
        return original.call(this,blob);
    };""")
    a,b=ctx.new_page(),ctx.new_page()
    for page in (a,b):
        page.on("pageerror",lambda err:errors.append(str(err)))
        assert page.goto(base+"/",wait_until="networkidle").ok

    def rows(page):
        return page.locator("#local-receipts [data-receipt-rows] li")

    def open_summary(page, ident):
        panel=page.locator("#"+ident)
        if not panel.evaluate("el=>el.open"):
            panel.locator(":scope > summary").click()
        return panel

    def choose(items):
        with a.expect_file_chooser() as picker:
            a.locator("[data-local-pick-list]").click()
        picker.value.set_files(items)

    open_summary(a,"local-receipts")
    open_summary(b,"local-receipts")
    expect(rows(a)).to_have_count(0)
    expect(rows(b)).to_have_count(0)
    finder = open_summary(a,"local-files")
    choose([{"name":name,"mimeType":"text/plain","buffer":raw.encode()},
            {"name":"选中的独立副本.txt","mimeType":"text/plain","buffer":raw.encode()},
            {"name":"虚构图片.png","mimeType":"image/png","buffer":png()},
            {"name":"不支持的附件.pdf","mimeType":"application/pdf","buffer":b"fake"}])
    expect(finder.locator("[data-local-status]")).to_contain_text("4 / 4")
    expect(rows(a)).to_have_count(0)
    finder.locator("[data-local-results]").get_by_role("button").filter(has_text="附件.pdf").click()
    expect(rows(a)).to_have_count(0)
    finder.locator("[data-local-results]").get_by_role("button").filter(has_text=name).click()
    expect(rows(a)).to_have_text([PREVIEW])
    expect(a.locator("[data-local-view] pre")).to_contain_text("<script>unexpected()")
    a.locator("[data-local-send]").click()
    expect(rows(a)).to_have_text([HANDOFF,PREVIEW])
    a.locator("[data-local-send]").click()
    expect(rows(a)).to_have_text([HANDOFF,PREVIEW])
    a.locator("#local-text-run").click()
    expect(rows(a)).to_have_text([TEXT,HANDOFF,PREVIEW])

    finder.locator("[data-local-results]").get_by_role("button").filter(has_text="虚构图片.png").click()
    expect(rows(a)).to_have_text([IMAGE,TEXT,HANDOFF,PREVIEW])
    a.locator("[data-local-duplicates-run]").click()
    expect(rows(a)).to_have_text([DUPE,IMAGE,TEXT,HANDOFF,PREVIEW])
    a.evaluate("window.receiptTestBroken=true")
    a.locator("[data-local-duplicates-run]").click()
    expect(rows(a)).to_have_text([PARTIAL,DUPE,IMAGE,TEXT,HANDOFF,PREVIEW])
    a.evaluate("window.receiptTestBroken=false")
    expect(rows(b)).to_have_count(0)

    # In-tab entries only: contemporaneous activity in the second tab is separate.
    open_summary(b,"local-text")
    b.locator("#local-text-run").click()
    expect(rows(b)).to_have_count(0)
    b.locator("#local-text-a").fill("另一个标签页的合成文字")
    b.locator("#local-text-run").click()
    expect(rows(b)).to_have_text([TEXT])
    expect(rows(a)).to_have_count(6)

    open_summary(a,"stock-workbench")
    a.locator("#workbook").set_input_files(wb)
    expect(a.locator("#status")).to_contain_text("请选择工作表")
    a.locator("#sheet").select_option(SHEET)
    a.locator("#run-preview").click()
    expect(a.locator("#open-review")).to_be_enabled()
    a.locator("#open-review").click()
    with a.expect_download() as downloaded:
        a.locator("#confirm-export").click()
    assert downloaded.value.suggested_filename.endswith(".xlsx")
    expect(rows(a).first).to_have_text(DOWNLOAD)

    desk=open_summary(a,"desktop-apps")
    desk.locator("#desktop-apps-check").click()
    go=desk.get_by_role("button",name="虚构编辑器")
    go.click()
    expect(desk.locator("#desktop-apps-status")).to_have_text("合成桌面响应")
    expect(rows(a).first).to_have_text(DOWNLOAD)
    go.click()
    expect(rows(a).first).to_have_text(DESKTOP)
    receipt_text=a.locator("#local-receipts").inner_text()
    for value in [name,raw,"虚构编辑器","合成桌面响应","仅合成工作簿.xlsx"]:
        assert value not in receipt_text
    text_panel=open_summary(a,"local-text")
    for _ in range(12):
        a.locator("#local-text-run").click()
    expect(rows(a)).to_have_count(12)
    expect(rows(a)).to_have_text([TEXT]*12)
    expect(rows(b)).to_have_text([TEXT])

    # Stop while a real FileReader result and a synthetic launch response wait.
    a.evaluate("window.receiptTestHold=true")
    finder.locator("[data-local-results]").get_by_role("button").filter(has_text=name).click()
    a.wait_for_function("()=>window.receiptHeldRead.length===1",timeout=5000)
    go.click()
    expect(desk.locator("#desktop-apps-status")).to_contain_text("正在向")
    deadline=monotonic()+2
    while not held and monotonic()<deadline:
        a.wait_for_timeout(20)
    assert len(held)==1
    a.locator("#stop").click()
    expect(rows(a)).to_have_count(0)
    expect(rows(b)).to_have_count(0)  # existing global Stop also broadcasts clear, never receipts
    a.evaluate("window.receiptTestHold=false;window.receiptHeldRead.splice(0).forEach(f=>f())")
    assert len(held)==1
    try:
        held.pop().fulfill(json={"ok":True,"status":"started","message":"迟到的模拟结果"})
    except Exception:
        pass  # Chromium may already have canceled the intercepted fetch
    expect(a.locator("#status")).to_contain_text("已停止")
    expect(rows(a)).to_have_count(0)
    expect(rows(b)).to_have_count(0)
    # No stale launch record when a page is hidden for possible back/forward restore.
    desk.locator("#desktop-apps-check").click()
    desk.get_by_role("button",name="虚构编辑器").click()
    deadline=monotonic()+2
    while not held and monotonic()<deadline:
        a.wait_for_timeout(20)
    assert len(held)==1
    a.evaluate("() => window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
    expect(desk.get_by_role("button",name="虚构编辑器")).to_have_count(0)
    try:
        held.pop().fulfill(json={"ok":True,"status":"started","message":"返回后的模拟结果"})
    except Exception:
        pass
    expect(desk.locator("#desktop-apps-status")).to_contain_text("已停止等待")
    expect(rows(a)).to_have_count(0)
    a.reload(wait_until="networkidle")
    expect(rows(a)).to_have_count(0)
    assert not outside and not errors,(outside,errors)
    assert not [p for method,p in requests if "receipts" in p and method!="GET"]
    browser.close()
print("PASS real Chromium two-tab ephemeral receipts, eight static outcomes, actual browser download, stub native semantics, cap, stale results, stop, pagehide and reload")
