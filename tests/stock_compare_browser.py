"""Synthetic-only actual Chromium -> same-origin Kestrel comparison integration."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlparse
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright, expect
from openpyxl import Workbook

dotnet, dll, chromium, fixtures, run = map(Path,sys.argv[1:])
assert all(p.is_absolute() and p.exists() for p in (dll,chromium,fixtures))
argv=[str(dll)] if str(dotnet)=="-" else [str(dotnet),str(dll)]
run.mkdir(mode=0o700)
before, after = fixtures / "before.xlsx", fixtures / "after.xlsx"
old_hash={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (before,after)}

def large_file(path, title, offset):
    book=Workbook()
    sheet=book.active
    sheet.title=title
    sheet.append(["仓库","商品","单位","数量"])
    for i in range(64):
        sheet.append(["试验仓",f"合成商品 {i:03d}","盒",offset+i])
    for i in range(15):
        sheet.append(["试验仓","重复键","袋",i])
    book.save(path)
    book.close()

large_before,large_after = run/"large-before.xlsx",run/"large-after.xlsx"
large_file(large_before,"前表大量",10)
large_file(large_after,"后表大量",13)
for p in (large_before,large_after):old_hash[p]=hashlib.sha256(p.read_bytes()).hexdigest()
authored={p.name for p in (large_before,large_after)}
env={**os.environ,"TMPDIR":str(run),"DOTNET_CLI_TELEMETRY_OPTOUT":"1"}
app=subprocess.Popen(argv,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
def until(check,seconds=4):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if check():return
        time.sleep(.05)
    assert check()

counts={"http":0,"browser":0}
try:
    announce=app.stdout.readline().strip()
    m=re.fullmatch(r"SKYPILOT_READY (http://127\.0\.0\.1:\d+)/",announce)
    assert m, announce
    origin=m.group(1)
    opener=build_opener(ProxyHandler({}))
    with opener.open(origin,timeout=3) as response:
        html=response.read().decode()
    token=re.search(r'<meta name="skypilot-session" content="([A-Fa-f0-9]{48})">',html).group(1)
    def api(path,body=None, *, data=None, round_id=None, permit=True, source=origin):
        headers={
            "Origin":source,"X-SkyPilot-Session":token if permit else "bad",
            "Content-Type":"application/json" if data is None else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Sec-Fetch-Site":"same-origin",
        }
        if round_id:headers["X-SkyPilot-Compare-Round"]=round_id
        request=Request(origin+"/api/"+path,
            data=json.dumps(body or {}).encode() if data is None else data,headers=headers,method="POST")
        try:
            with opener.open(request,timeout=5) as resp:return resp.status,json.loads(resp.read())
        except HTTPError as e:return e.code,json.loads(e.read())

    def staged(prefix):
        root=list(run.glob(prefix+"*"))
        return [p for d in root if d.is_dir() for p in d.glob("*.xlsx")]

    assert api("compare/begin",permit=False)[0]==403
    assert api("compare/begin",source="http://rejected.invalid")[0]==403
    counts["http"]+=2

    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=str(chromium),headless=True,args=[
            "--disable-background-networking","--disable-sync","--disable-component-update","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        ctx=browser.new_context(service_workers="block",accept_downloads=False)
        blocked=[]
        def intercept(route):
            if route.request.url.startswith(origin+"/"):
                route.continue_()
            else:
                blocked.append(route.request.url)
                route.abort()
        ctx.route("**/*",intercept)
        page=ctx.new_page()
        page.set_default_timeout(7000)
        errors=[];compare_calls=[];download=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda req:compare_calls.append((urlparse(req.url).path,req.headers)) if "/api/compare/" in req.url else None)
        page.on("download",lambda item:download.append(item))
        page.goto(origin+"/")
        if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
            page.locator("#stock-workbench > summary").click()
        page.locator("#workbook").set_input_files(before)
        page.locator("#sheet option",has_text="昨日盘点").wait_for(state="attached")
        page.locator("#sheet").select_option("昨日盘点")
        page.locator("#run-preview").click()
        page.locator("#preview").wait_for()
        expect(page.locator("#preview-scope")).to_contain_text("昨日盘点")
        counts["browser"]+=1

        panel=page.locator("#stock-compare")
        panel.locator("summary").click()
        def q(s):return panel.locator(f"[data-compare-{s}]")
        q("before").set_input_files(before)
        q("after").set_input_files(after)
        assert len(compare_calls)==0 and q("run").is_disabled()
        q("read").click()
        q("sheet-before").locator("option",has_text="昨日盘点").wait_for(state="attached")
        q("sheet-after").locator("option",has_text="本次检查").wait_for(state="attached")
        assert [r[0] for r in compare_calls]==["/api/compare/begin","/api/compare/import-before","/api/compare/import-after"]
        assert all("x-skypilot-filename" not in headers for (_,headers) in compare_calls)
        assert len(staged("skypilot-daily-compare-"))==2 and len(staged("skypilot-daily-"))==3
        assert all(p.stat().st_mode&0o777==0o600 for p in staged("skypilot-daily-compare-"))
        assert all(p.parent.stat().st_mode&0o777==0o700 for p in staged("skypilot-daily-compare-"))
        assert q("view").is_hidden()
        counts["browser"]+=1

        q("sheet-before").select_option("昨日盘点");q("sheet-after").select_option("本次检查")
        assert all(route!="/api/compare/run" for route,_ in compare_calls)
        assert q("view").is_hidden()
        q("run").click();q("view").wait_for()
        expect(q("counts")).to_contain_text("共 16 项")
        assert "数量变化 3" in q("counts").text_content() and "需复核 5" in q("counts").text_content()
        text=q("items").text_content()
        assert "999999999999.9999999999999999999999" in text and "公式未计算" in text
        assert "第 6 行：3" in text and "第 8 行：5" in text and "较早一份有重复键" in text
        assert "999.90" not in text and "333.3" not in text
        expect(page.locator("#preview-scope")).to_contain_text("昨日盘点")
        counts["browser"]+=1

        q("warehouse").fill("不存在的仓库");q("run").click()
        expect(q("status")).to_contain_text("精确仓库名")
        assert q("view").is_hidden()
        q("warehouse").fill("示例 仓");q("run").click();q("view").wait_for()
        assert "仓库：示例 仓" in q("scope").text_content()
        q("clear").click()
        until(lambda:not staged("skypilot-daily-compare-"))
        assert page.locator("#preview").is_visible()
        assert len(staged("skypilot-daily-"))==1
        assert q("view").is_hidden()
        counts["browser"]+=1

        q("before").set_input_files(large_before);q("after").set_input_files(large_after)
        q("read").click()
        q("sheet-before").locator("option",has_text="前表大量").wait_for(state="attached")
        q("sheet-before").select_option("前表大量");q("sheet-after").select_option("后表大量")
        q("run").click();q("view").wait_for()
        assert q("page").text_content()=="第 1 / 3 页"
        assert q("items").locator("tr").count()==30
        q("next").click()
        until(lambda:q("page").text_content()=="第 2 / 3 页")
        q("next").click()
        until(lambda:q("page").text_content()=="第 3 / 3 页")
        assert "共 15 条来源行；只列前 12 条" in q("items").text_content()
        assert q("items").locator("tr").count()==5
        assert q("next").is_disabled()
        counts["browser"]+=1

        page.locator("#stop").click()
        q("view").wait_for(state="hidden")
        until(lambda:not staged("skypilot-daily-compare-"))
        assert not staged("skypilot-daily-") and q("run").is_disabled()
        assert not blocked and not errors and not download, (blocked, errors, download)
        assert sum(path=="/api/compare/run" for path,_ in compare_calls)==4
        counts["browser"]+=1
        ctx.close();browser.close()

    def begin():return api("compare/begin")[1]["roundId"]
    r1=begin()
    assert api("compare/import-after",data=after.read_bytes(),round_id=r1)[0]==409
    assert api("compare/import-before",data=before.read_bytes(),round_id=r1)[0]==200
    assert len(staged("skypilot-daily-compare-"))==1
    r2=begin()
    assert not staged("skypilot-daily-compare-")
    assert api("compare/clear",{"roundId":r1})==(200,{"ok":True})
    assert api("compare/import-before",data=before.read_bytes(),round_id=r1)[0]==409
    assert api("compare/import-before",data=before.read_bytes(),round_id=r2)[0]==200
    assert api("compare/import-after",data=b"not.xlsx",round_id=r2)[0]==422
    assert not staged("skypilot-daily-compare-")
    assert api("compare/run",{"roundId":r2,"sheetBefore":"昨日盘点","sheetAfter":"本次检查","warehouse":""})[0]==409
    counts["http"]+=1

    r3=begin()
    u=urlparse(origin)
    partial=http.client.HTTPConnection(u.hostname,u.port,timeout=5)
    partial.putrequest("POST","/api/compare/import-before")
    partial.putheader("Content-Type","application/octet-stream")
    partial.putheader("Content-Length",str(len(before.read_bytes())))
    partial.putheader("Origin",origin)
    partial.putheader("X-SkyPilot-Session",token)
    partial.putheader("X-SkyPilot-Compare-Round",r3)
    partial.endheaders()
    partial.send(before.read_bytes()[:32])
    until(lambda:len(staged("skypilot-daily-compare-"))==1)
    assert api("stop")== (200,{"ok":True})
    until(lambda:not staged("skypilot-daily-compare-"))
    partial.close()
    assert api("compare/import-before",data=before.read_bytes(),round_id=r3)[0]==409
    counts["http"]+=1

    assert set(p.name for p in run.glob("*.xlsx"))==authored
    for path,expected in old_hash.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest()==expected, path.name
    print("PASS Chromium -> actual IPv4 Kestrel: explicit two files/sheets, exact same filter, lineages/unknowns, bounded pages, primary isolation, no content escaping localhost")
    print("PASS authenticated negative HTTP, stale round/cancel, partial upload abort, owned temp cleanup, both originals SHA-256 unchanged")
    print("DAILY_COMPARE_E2E "+json.dumps(counts,sort_keys=True))
except Exception:
    if 'page' in globals():
        try:
            print("Compare status:", page.locator("[data-compare-status]").text_content(timeout=400))
            print("Compared calls:", [url for url,_ in compare_calls])
            print("Page errors:", errors)
        except Exception:
            pass
    raise
finally:
    app.terminate()
    try:
        app.wait(timeout=5)
    except subprocess.TimeoutExpired:
        app.kill()
        app.wait(timeout=5)
    err=app.stderr.read()
    if err: print("Application stderr:",err[:1000])
