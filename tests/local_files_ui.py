"""Real Chromium acceptance for a running loopback SkyPilot build, with synthetic local files only.

Usage: SKYPILOT_CHROMIUM=/path/to/chromium python tests/local_files_ui.py http://127.0.0.1:PORT
"""
import base64
import os
import re
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
import zlib
from playwright.sync_api import expect, sync_playwright

base = sys.argv[1].rstrip("/")
parsed = urlparse(base)
assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port and not parsed.path and not parsed.query and not parsed.fragment

def png_chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))

def png():
    return (b"\x89PNG\r\n\x1a\n"
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(b"\x00\xff\x80\x00"))
            + png_chunk(b"IEND", b""))

with TemporaryDirectory(prefix="synthetic-skypilot-files-") as tmp, sync_playwright() as pw:
    root = Path(tmp) / "测试合集"
    alpha = root / "甲区"
    beta = root / "乙区"
    alpha.mkdir(parents=True)
    beta.mkdir()
    (alpha / "检查.html").write_text('<img src="https://example.invalid/leak" onerror="alert(1)">\n合成', encoding="utf-8")
    (alpha / "长日志.log").write_bytes(b"x" * 65535 + "汉残余".encode())
    (root / "样例.png").write_bytes(png())
    (root / "伪装.png").write_text("<svg><script>alert(1)</script></svg>")
    (root / "工作簿.xlsx").write_bytes(b"not-a-workbook")
    (beta / "检查.html").write_text("相同文件名，不同路径")
    os.utime(alpha / "检查.html", (1797854400, 1797854400))

    browser = pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None, args=["--no-sandbox", "--disable-background-networking", "--disable-sync", "--no-proxy-server",
                 "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
    context = browser.new_context(timezone_id="UTC", service_workers="block")
    page = context.new_page()
    page.set_default_timeout(7000)
    requests, blocked, page_errors = [], [], []

    def route_handler(route):
        if route.request.url.startswith(base+"/"):
            # Keep strict no-file-network assertions; only readiness is allowed on startup.
            req=route.request
            if not (req.method=="POST" and req.url==base+"/api/ai/status" and req.post_data_json=={}):
                requests.append((req.method,req.url.removeprefix(base)))
            route.continue_()
        else:
            blocked.append(route.request.url)
            route.abort()

    page.route("**/*", route_handler)
    page.on("pageerror", lambda error: page_errors.append(str(error)))
    page.add_init_script("""window.testReads = 0;
    for (const method of ['readAsArrayBuffer','readAsDataURL']) {
      const saved = FileReader.prototype[method];
      FileReader.prototype[method] = function (blob) {
        window.testReads++; return saved.call(this, blob);
      };
    }""")
    page.goto(base+"/",wait_until="networkidle")
    panel = page.locator("#local-files")
    panel.locator("summary").click()
    get = lambda key: panel.locator("[data-local-"+key+"]")
    # Exercise directory FileList semantics against real browser APIs. A synthetic
    # fallback can be enabled in headless runners lacking directory chooser support.
    if not os.getenv("SKYPILOT_SYNTHETIC_DIR"):
        with page.expect_file_chooser() as chooser:
            get("pick-dir").click()
        chooser.value.set_files(root)
    else:
        fixtures = [{
            "path": file.relative_to(root.parent).as_posix(),
            "bytes": base64.b64encode(file.read_bytes()).decode("ascii"),
            "time": int(file.stat().st_mtime*1000),
        } for file in root.rglob("*") if file.is_file()]
        page.evaluate("""files => {
            const input = document.querySelector('[data-local-dir]');
            input.addEventListener('click', event => {
                event.preventDefault();
                const dt = new DataTransfer();
                for (const f of files) {
                    const data = Uint8Array.from(atob(f.bytes), c => c.charCodeAt(0));
                    const file = new File([data], f.path.split('/').at(-1), {lastModified:f.time});
                    Object.defineProperty(file, 'webkitRelativePath', {value:f.path});
                    dt.items.add(file);
                }
                input.files = dt.files;
                input.dispatchEvent(new Event('change',{bubbles:true}));
            }, {once:true});
        }""", fixtures)
        get("pick-dir").click()
    expect(get("status")).to_contain_text("6 / 6")
    expect(get("dir")).to_have_value("")
    assert page.evaluate("window.testReads") == 0
    get("search").fill("甲区/检查")
    expect(get("status")).to_contain_text("1 / 6")
    get("search").fill("检查.html")
    expect(get("status")).to_contain_text("2 / 6")
    get("from").fill("2026-12-21")
    get("to").fill("2026-12-21")
    expect(get("status")).to_contain_text("1 / 6")
    assert page.evaluate("window.testReads") == 0
    get("results").get_by_role("button").click()
    expect(get("view").locator("pre")).to_contain_text('<img src="https://example.invalid/leak"')
    expect(get("view").locator("img")).to_have_count(0)
    assert page.evaluate("window.testReads") == 1

    for control in ["from", "to", "search"]:
        get(control).evaluate("(el) => { el.value = ''; el.dispatchEvent(new Event('input')); }")
    get("kind").select_option("image")
    expect(get("status")).to_contain_text("2 / 6")
    get("results").get_by_role("button").filter(has_text="样例.png").click()
    expect(get("info")).to_contain_text("1 × 1")
    expect(get("view").locator("img")).to_have_attribute("src",re.compile(r"^data:image/png;base64,"))
    get("results").get_by_role("button").filter(has_text="伪装.png").click()
    expect(get("info")).to_contain_text("图片格式")
    expect(get("view").locator("img")).to_have_count(0)
    assert page.evaluate("window.testReads") == 4
    get("kind").select_option("")
    get("results").get_by_role("button").filter(has_text="长日志.log").click()
    expect(get("info")).to_contain_text("64 KiB")
    assert get("view").locator("pre").evaluate("(el) => el.textContent.length") == 65535
    get("results").get_by_role("button").filter(has_text="工作簿.xlsx").click()
    expect(get("info")).to_contain_text("不读取内容")
    assert page.evaluate("window.testReads") == 5
    assert all(method == "GET" for method, _ in requests) and not blocked and not page_errors

    # Stop via actual control, including peers, clears previews and picker values.
    get("results").get_by_role("button").filter(has_text="样例.png").click()
    expect(get("view").locator("img")).to_be_visible()
    page.locator("#stop").click()
    expect(get("status")).to_contain_text("未选择")
    expect(get("view").locator("img")).to_have_count(0)
    expect(get("output")).to_be_hidden()
    expect(get("results").locator("li")).to_have_count(0)
    with page.expect_file_chooser() as chooser:
        get("pick-list").click()
    chooser.value.set_files([
        {"name":"检查.html","mimeType":"text/html","buffer":(alpha/"检查.html").read_bytes()},
        {"name":"样例.png","mimeType":"image/png","buffer":(root/"样例.png").read_bytes()},
    ])
    expect(get("status")).to_contain_text("2 / 2")
    expect(get("results").get_by_role("button").filter(has_text="检查.html")).to_be_visible()
    assert page.evaluate("window.testReads") == 7
    get("clear").click()
    expect(get("status")).to_contain_text("未选择")
    expect(get("list")).to_have_value("")
    assert [path for method,path in requests if method!="GET"] == ["/api/stop"]
    assert not blocked and not page_errors, (blocked,page_errors)
    browser.close()
print("PASS Chromium: directory + files, path/type/date, literal HTML, UTF‑8 64 KiB, PNG, rejection, stop, no file network traffic")
