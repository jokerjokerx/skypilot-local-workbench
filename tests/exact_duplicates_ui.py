"""Run the exact-duplicate workflow in Chromium with app-owned loopback and disposable data."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1].rstrip("/")
u = urlparse(BASE)
assert u.scheme == "http" and u.hostname == "127.0.0.1" and u.port and not (u.path or u.query or u.fragment)

with TemporaryDirectory(prefix="duplicate-review-synthetic-") as tmp, sync_playwright() as pw:
    root = Path(tmp) / "合成范围"
    group_a, group_b = root/"目录甲", root/"目录乙"
    group_a.mkdir(parents=True)
    group_b.mkdir()
    (group_a/"同名.bin").write_bytes(b"alpha")
    (group_b/"同名.bin").write_bytes(b"alphb")  # equal size, different content
    (group_a/"副本.bin").write_bytes(b"alpha")
    (group_b/"等同副本.bin").write_bytes(b"alpha")
    (root/"独立.bin").write_bytes(b"lonely")
    (root/"空A.txt").touch()
    (root/"空B.txt").touch()
    for name in ["超大A.bin","超大B.bin"]:
        with (root/name).open("wb") as out:
            out.truncate(16*1024*1024+1)

    many = Path(tmp)/"过多"
    many.mkdir()
    for i in range(201):
        (many/f"{i}.txt").write_text("x")
    budget = Path(tmp)/"超过总预算"
    budget.mkdir()
    for i in range(7):
        with (budget/f"{i}.bin").open("wb") as out:
            out.truncate(16*1024*1024)

    browser = pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
        args=["--disable-background-networking","--disable-sync","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    c = browser.new_context(service_workers="block")
    page = c.new_page()
    calls, external, errors = [], [], []

    def route(q):
        if q.request.url.startswith(BASE+"/"):
            path=q.request.url.removeprefix(BASE)
            # App startup can read capabilities. Never exempt a submit, extra field, URL, or other method.
            body=q.request.post_data_json if path=="/api/ai/status" and q.request.method=="POST" else None
            calls.append((q.request.method,path,body))
            q.continue_()
        else:
            external.append(q.request.url)
            q.abort()

    page.route("**/*",route)
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.add_init_script("""window.reads = []; window.hold = false; window.gate = [];
    window.holdDigest = false; window.digestGate = [];
    const originalDigest = SubtleCrypto.prototype.digest;
    SubtleCrypto.prototype.digest = function (...args) {
        const promise = originalDigest.apply(this,args);
        return window.holdDigest ? new Promise(resolve => {
            window.digestGate.push(() => resolve(promise));
        }) : promise;
    };
    const original = FileReader.prototype.readAsArrayBuffer;
    FileReader.prototype.readAsArrayBuffer = function (file) {
        window.reads.push([file.name,file.size]);
        if (window.hold) {
            const done = this.onload;
            this.onload = e => { window.gate.push(() => done.call(this,e)); };
        }
        return original.call(this,file);
    };""")
    page.goto(BASE+"/",wait_until="networkidle")
    panel=page.locator("#local-files")
    q=lambda key:panel.locator("[data-local-"+key+"]")

    def choose(folder):
        with page.expect_file_chooser() as pending:
            q("pick-dir").click()
        pending.value.set_files(folder)

    page.keyboard.press("Control+k")
    page.locator("#task-palette-query").fill("查重复文件")
    page.keyboard.press("Enter")
    expect(panel).to_have_attribute("open","")
    assert page.evaluate("window.reads.length") == 0
    expect(q("duplicates-run")).to_be_disabled()
    choose(root)
    expect(q("status")).to_contain_text("9 / 9")
    assert page.evaluate("window.reads.length") == 0
    q("duplicates-run").evaluate("(el)=>el.click()")
    assert page.evaluate("window.reads.length") == 0
    page.evaluate("Object.defineProperty(crypto,'subtle',{value:undefined,configurable:true})")
    q("duplicates-run").click()
    expect(q("duplicates-status")).to_contain_text("不提供本机校验接口")
    assert page.evaluate("window.reads.length") == 0
    page.evaluate("delete crypto.subtle")
    q("search").fill("独立")
    expect(q("status")).to_contain_text("1 / 9")
    q("duplicates-run").click()
    expect(q("duplicates-status")).to_contain_text("确认 2 组完全重复")
    expect(q("duplicates-status")).to_contain_text("成功逐内容检查 6 个")
    expect(q("duplicates-status")).to_contain_text("2 个超过单文件 16 MiB")
    expect(q("duplicates-results")).to_contain_text("合成范围/目录甲/同名.bin")
    expect(q("duplicates-results")).to_contain_text("合成范围/目录乙/等同副本.bin")
    expect(q("duplicates-results")).not_to_contain_text("合成范围/目录乙/同名.bin")
    expect(q("duplicates-results")).not_to_contain_text("独立.bin")
    expect(q("duplicates-results")).to_contain_text("合成范围/空A.txt")
    assert len(page.evaluate("window.reads")) == 6
    assert (group_a/"同名.bin").read_bytes()==b"alpha"

    choose(many)
    expect(q("duplicates-results").locator("li")).to_have_count(0)
    q("duplicates-run").click()
    expect(q("duplicates-status")).to_contain_text("未读取任何文件")
    expect(q("duplicates-status")).to_contain_text("201 个")
    assert page.evaluate("window.reads.length") == 6
    choose(budget)
    q("duplicates-run").click()
    expect(q("duplicates-status")).to_contain_text("未读取任何文件")
    expect(q("duplicates-status")).to_contain_text("96 MiB")
    assert page.evaluate("window.reads.length") == 6

    choose(root)
    page.evaluate("window.hold = true")
    q("duplicates-run").click()
    page.wait_for_function("() => window.gate.length === 1", timeout=5000)
    page.locator("#stop").click()
    expect(q("duplicates-run")).to_be_disabled()
    expect(q("status")).to_contain_text("未选择")
    page.evaluate("window.hold = false; window.gate.splice(0).forEach(f=>f())")
    expect(q("duplicates-results").locator("li")).to_have_count(0)
    assert page.evaluate("window.reads.length") == 7

    choose(root)
    page.evaluate("window.hold = true")
    q("duplicates-run").click()
    page.wait_for_function("() => window.gate.length === 1", timeout=5000)
    q("duplicates-cancel").click()
    page.evaluate("window.hold = false; window.gate.splice(0).forEach(f=>f())")
    expect(q("duplicates-status")).to_contain_text("已取消检查")
    expect(q("duplicates-results").locator("li")).to_have_count(0)
    assert page.evaluate("window.reads.length") == 8

    # Native digest can remain in flight after Cancel. Do not allow an immediate
    # second bulk scan (even after scope changes); never serialize file preview.
    expect(q("duplicates-run")).to_be_enabled()
    page.evaluate("window.holdDigest = true")
    q("duplicates-run").click()
    page.wait_for_function("() => window.digestGate.length === 1", timeout=5000)
    q("duplicates-cancel").click()
    expect(q("duplicates-run")).to_be_disabled()
    expect(q("duplicates-status")).to_contain_text("等待上一次")
    assert page.evaluate("window.reads.length") == 9
    choose(root)
    expect(q("duplicates-run")).to_be_disabled()
    q("search").fill("空A")
    q("results").get_by_role("button").click()
    expect(q("view").locator("pre")).to_contain_text("空文件")
    assert page.evaluate("window.reads.length") == 10
    expect(q("duplicates-results").locator("li")).to_have_count(0)
    page.evaluate("window.holdDigest = false; window.digestGate.splice(0).forEach(f=>f())")
    expect(q("duplicates-run")).to_be_enabled()
    expect(q("duplicates-results").locator("li")).to_have_count(0)
    assert page.evaluate("window.reads.length") == 10
    q("duplicates-run").click()
    expect(q("duplicates-status")).to_contain_text("确认 2 组完全重复")
    assert page.evaluate("window.reads.length") == 16
    panel.locator("summary").click()
    expect(q("duplicates-run")).to_be_disabled()
    expect(q("status")).to_contain_text("未选择")

    assert not external and not errors,(external,errors)
    assert [(m,path) for m,path,body in calls if m!="GET" and not (m=="POST" and path=="/api/ai/status" and body=={})] == [("POST","/api/stop")]
    browser.close()
print("PASS Chromium: palette does not scan, explicit scope, exact nonempty + empty groups, equal-size different bytes, size/count/total caps, stop/cancel/close, and no file network requests")
