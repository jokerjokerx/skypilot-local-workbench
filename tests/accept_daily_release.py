#!/usr/bin/env python3
"""Accept one known owned SkyPilot archive using disposable HOME and only synthetic files."""
from hashlib import file_digest
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
import argparse, os, re, select, socket, subprocess, sys, tarfile
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive",type=Path)
parser.add_argument("digest")
parser.add_argument("chromium",type=Path)
a=parser.parse_args()
archive=a.archive.resolve(strict=True)
assert re.fullmatch(r"[a-f0-9]{64}",a.digest)
assert 45*1024*1024<=archive.stat().st_size<=55*1024*1024
with archive.open("rb") as f:
    assert file_digest(f,"sha256").hexdigest()==a.digest
assert {row.split(":",1)[0].strip() for row in Path("/proc/net/dev").read_text().splitlines()[2:] if ":" in row}=={"lo"}
with TemporaryDirectory(prefix="skypilot-clean-accept-") as t:
    lab=Path(t)
    app_home=lab/"home";app_home.mkdir(mode=0o700)
    fixture=lab/"合成资料"; fixture.mkdir()
    same="合成笔记\n例子\n例子\n".encode()
    other="合成笔记\n例子\n不同\n".encode()
    assert len(same)==len(other)
    for n,c in (("样本A.txt",same),("样本B.txt",same),("样本C.txt",other)):
        (fixture/n).write_bytes(c)
    with tarfile.open(archive,"r:gz") as tg:
        offsets=set(); total=0; members=[]
        for m in tg:
            name=PurePosixPath(m.name)
            assert name.parts and name.parts[0]=="SkyPilot-Linux-x64"
            assert name.as_posix() not in offsets and not name.is_absolute() and ".." not in name.parts
            assert (m.isfile() or m.isdir()) and not m.issym() and not m.islnk()
            assert m.mode&0o7022==0
            offsets.add(name.as_posix());members.append(m);total+=m.size
            assert total < 200*1024*1024 and len(members)<=800
        tg.extractall(lab,members=members,filter="data")
    bundle=lab/"SkyPilot-Linux-x64"
    expected={}
    for line in (bundle/"SHA256SUMS.txt").read_text().splitlines():
        h,n=line.split("  ",1)
        p=bundle/n
        assert p.is_file() and p.resolve().is_relative_to(bundle)
        with p.open("rb") as f:assert file_digest(f,"sha256").hexdigest()==h
        expected[n]=h
    actual={f.relative_to(bundle).as_posix() for f in bundle.rglob("*") if f.is_file()}-{"SHA256SUMS.txt"}
    assert set(expected)==actual
    launcher=bundle/"run-skypilot"
    env={"PATH":"/usr/bin:/bin","HOME":str(app_home),"LANG":"C.UTF-8","TMPDIR":t}
    def start(*mode):
        proc=subprocess.Popen([str(launcher),*mode],cwd=bundle,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            assert select.select([proc.stdout],[],[],10)[0],"launcher did not announce ready"
            url=proc.stdout.readline().strip()
            assert re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{3,4}/(?:#local-files)?",url),url
            return proc,url
        except BaseException:
            proc.terminate();proc.communicate(timeout=7);raise
    def stop(proc,url):
        proc.terminate(); proc.communicate(timeout=7); assert proc.returncode==143
        port=urlparse(url).port
        with socket.socket() as s:
            s.settimeout(1)
            assert s.connect_ex(("127.0.0.1",port))!=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),
            args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        p,url=start("--open-task","files")
        try:
            calls=[]; denied=[]
            page=browser.new_page(viewport={"width":430,"height":820},locale="zh-CN")
            base=url.split("#",1)[0]
            def route(r):
                if not r.request.url.startswith(base):
                    denied.append(r.request.url);r.abort();return
                if r.request.method!="GET":calls.append(r.request.url.removeprefix(base))
                r.continue_()
            page.route("**/*",route)
            page.goto(url)
            panel=page.locator("#local-files")
            q=lambda k:panel.locator("[data-local-"+k+"]")
            expect(panel).to_have_attribute("open","")
            with page.expect_file_chooser() as choose:q("pick-dir").click()
            choose.value.set_files(fixture)
            expect(q("status")).to_contain_text("3 / 3")
            q("duplicates-run").click()
            expect(q("duplicates-status")).to_contain_text("确认 1 组完全重复")
            expect(q("duplicates-results")).to_contain_text("样本B.txt")
            expect(q("duplicates-results")).not_to_contain_text("样本C.txt")
            q("search").fill("样本A")
            q("results").get_by_role("button").click()
            expect(q("view").locator("pre")).to_contain_text("合成笔记")
            q("send").click()
            txt=page.locator("#local-text")
            expect(txt.locator("#local-text-a")).to_have_value(same.decode())
            txt.locator("#local-text-run").click()
            expect(txt.locator("#local-text-output")).to_have_value("合成笔记\n例子")
            assert calls==[] and denied==[]
            receipt=page.locator("#local-receipts")
            if receipt.count():
                receipt.locator("summary").click()
                rows=receipt.locator("[data-receipt-rows] li")
                expect(rows).to_have_count(4)
                expect(rows.first).to_have_text("已完成本机文本处理")
                assert not any(x in receipt.inner_text() for x in ("样本A.txt","例子","合成资料"))
            page.locator("#stop").click()
            if receipt.count():
                expect(receipt.locator("[data-receipt-rows] li")).to_have_count(0)
            expect(txt.locator("#local-text-a")).to_have_value("")
            expect(q("status")).to_contain_text("未选择")
            expect(q("duplicates-results").locator("li")).to_have_count(0)
            expect(page.locator("#status")).to_contain_text("已停止")
            assert calls==["api/stop"] and denied==[]
            page.close()
        finally:stop(p,url)
        p,url=start("--no-open")
        try:
            page=browser.new_page()
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(url) else r.abort())
            page.goto(url)
            page.keyboard.press("Control+k")
            page.locator("#task-palette-query").fill("清理文本")
            page.keyboard.press("Enter")
            expect(page.locator("#local-text")).to_have_attribute("open","")
            expect(page.locator("#local-text-a")).to_have_value("")
            assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
            page.close()
        finally:stop(p,url)
        browser.close()
    assert all((fixture/n).read_bytes()==c for n,c in (("样本A.txt",same),("样本B.txt",same),("样本C.txt",other)))
    assert not list(app_home.rglob("*"))
print("PASS exact Linux archive/manifest, fresh HOME, two launcher lifecycles, directory -> byte duplicates -> preview -> text -> Stop, clean reopen and unchanged fixtures; if present, session receipts contain only static outcomes and clear on Stop.")
