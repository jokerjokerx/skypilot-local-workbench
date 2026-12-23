#!/usr/bin/env python3
"""Real Chromium regression over owned LinuxDesk, one loopback origin and synthetic XLSX only."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HELPER=Path(__file__).resolve().parent.parent/"tests/http_integration.py"
APP_FILES=("SkyPilot.LinuxDesk.dll","SkyPilot.LinuxDesk.deps.json","SkyPilot.LinuxDesk.runtimeconfig.json",
           "SkyPilot.Daily.Office.dll","SkyPilot.Daily.Browser.dll","web/app.js","web/index.html","web/styles.css",
           "web/preview-mount.js","web/window-preview.js","web/folder-workbooks.mjs","web/local-files.mjs")
PATHS={name:"/api/workbook/"+name for name in ("import","preview","export")}
STOP="/api/stop"


def require(ok,label):
    if not ok:
        raise AssertionError(label)


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file,"sha256").hexdigest()


def frozen_copy(src,dest):
    before={name:sha(src/name) for name in APP_FILES}
    shutil.copytree(src,dest)
    after={name:sha(src/name) for name in APP_FILES}
    require(before==after,"build changed while preparing test; rerun on one frozen build")
    require(before=={name:sha(dest/name) for name in APP_FILES},"test copy must carry exact production build/assets")
    return before


def run(a):
    m=runpy.run_path(str(a.helper))
    require(sys.platform=="linux" and m["verify_offline_interfaces"](),"already-isolated Linux loopback namespace required")
    require(a.app.name=="SkyPilot.LinuxDesk.dll" and a.app.is_file(),"provide existing compiled LinuxDesk DLL")
    with tempfile.TemporaryDirectory(prefix=m["MARK"]+"-browser-") as folder:
        root=Path(folder)
        app=root/"app"
        hashes=frozen_copy(a.app.parent,app)
        harness=m["Harness"](SimpleNamespace(cwd=None,node=None),[str(a.dotnet),str(app/a.app.name)],root)
        try:
            harness.start()
            harness.verify_page()
            run_tabs(harness,root,m,a.chromium)
        finally:
            harness.close()
        print(f"PLAYWRIGHT_CHROMIUM_BINARY_SHA256 {sha(a.chromium)}")
        for name,digest in hashes.items():
            print(f"BUILD_SHA256 {digest}  {name}")


def run_tabs(h,root,m,chromium):
    origin=urlsplit(h.base)
    requests,blocked,errors=[],[],[]
    raw_a,_=m["fixture"]()
    raw_b,rows_b=m["fixture"](extra=3)
    own_stops=[]
    with sync_playwright() as play:
        browser=play.chromium.launch(executable_path=str(chromium),headless=True,args=[
            "--disable-background-networking","--disable-sync","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        context=browser.new_context(viewport={"width":1366,"height":850},service_workers="block",accept_downloads=True)
        def gate(route):
            u=urlsplit(route.request.url)
            if (u.scheme,u.netloc)!=(origin.scheme,origin.netloc):
                blocked.append(True)
                return route.abort()
            return route.continue_()
        context.route("**/*",gate)
        context.on("request",lambda req:requests.append((req.method,urlsplit(req.url).path)))
        first,second=context.new_page(),context.new_page()
        for page in (first,second):
            page.on("pageerror",lambda _:errors.append(True))
            answer=page.goto(h.base+"/",wait_until="load")
            require(answer is not None and answer.ok,"both tabs obtained actual app HTML")
            expect(page.locator("#status")).to_contain_text("等待选择")
        print("BROWSER_VERSION",browser.version)

        def upload(page,data,name):
            with page.expect_response(lambda r:r.url==h.base+PATHS["import"] and r.request.method=="POST") as got:
                if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
                    page.locator("#stock-workbench > summary").click()
                page.locator("#workbook").set_input_files({"name":name,"mimeType":m["TYPE"],"buffer":data})
            require(got.value.status==200,"synthetic browser upload returned success")
            expect(page.locator("#status")).to_contain_text("请选择工作表")

        def preview(page,count):
            page.locator("#sheet").select_option(m["SHEET"])
            page.locator("#warehouse").fill("深圳")
            with page.expect_response(lambda r:r.url==h.base+PATHS["preview"] and r.request.method=="POST") as got:
                page.locator("#run-preview").click()
            response=got.value
            require(response.status==200,"real preview HTTP success")
            expect(page.locator("#row-count")).to_have_text(str(count))
            expect(page.locator("#open-review")).to_be_enabled()
            return {"bookId":response.request.post_data_json["bookId"],"viewId":response.json()["viewId"]}

        def re_preview(page,count):
            with page.expect_response(lambda r:r.url==h.base+PATHS["preview"] and r.request.method=="POST") as got:
                page.locator("#run-preview").click()
            r=got.value
            require(r.status==200,"second real preview HTTP success")
            expect(page.locator("#row-count")).to_have_text(str(count))
            return {"bookId":r.request.post_data_json["bookId"],"viewId":r.json()["viewId"]}

        def cleared(page):
            expect(page.locator("#preview")).not_to_be_visible()
            expect(page.locator("#review")).not_to_be_visible()
            expect(page.locator("#open-review")).to_be_disabled()
            expect(page.locator("#run-preview")).to_be_disabled()
            require(page.locator("#workbook").evaluate("e=>e.files.length")==0,"file chooser state cleared")
            require(not page.locator("#rows").text_content() and not page.locator("#review-summary").text_content(),
                    "old row and review contents removed from DOM, not hidden only")

        def denied(old,label):
            reply=h.request(PATHS["export"],method="POST",body=old)
            require(reply[0]==409 and "attachment" not in reply[1].get("content-disposition","").lower() and
                    not reply[2].startswith(b"PK"),label)

        upload(first,raw_a,"合成甲.xlsx")
        old=preview(first,4)
        first.locator("#open-review").click()
        expect(first.locator("#review")).to_be_visible()
        start=time.monotonic()
        upload(second,raw_b,"合成乙.xlsx")
        expect(first.locator("#status")).to_contain_text("另一标签变更了共享工作簿",timeout=3000)
        cleared(first)
        print("PASS B replaced A: peer update and removal of review/file/rows observed in %.3fs from replace initiation"%
              (time.monotonic()-start))
        denied(old,"old A view refused after B replaced workbook")
        preview(second,7)
        cleared(first)
        require(requests.count(("POST",PATHS["export"]))==0,"no export from mere peer updates or preview")
        print("PASS B previewed its distinct 7-row workbook; A remained cleared and old permit refused")

        second.locator("#open-review").click()
        with second.expect_download() as got:
            second.locator("#confirm-export").click()
        download=got.value
        persisted=root/"synthetic-downloaded-copy.xlsx"
        download.save_as(persisted)
        require(download.suggested_filename=="SkyPilot-库存结果.xlsx","expected user-facing download filename")
        m["reopen_xlsx"](persisted.read_bytes(),rows_b)
        download_sha=sha(persisted)
        expect(second.locator("#status")).to_contain_text("已交给浏览器下载副本")
        before_stop_b=re_preview(second,7)
        second.locator("#open-review").click()
        with second.expect_response(lambda r:r.url==h.base+STOP and r.request.method=="POST") as stopped:
            second.locator("#stop-review").click()
        require(stopped.value.status==200,"B real Stop answered success")
        expect(second.locator("#status")).to_contain_text("浏览器已接收的下载不能撤回")
        expect(first.locator("#status")).to_contain_text("另一标签请求停止")
        cleared(first)
        cleared(second)
        denied(before_stop_b,"old B download capability denied after global Stop")
        require(not h.stages(),"real Stop cleaned server stage")
        require(persisted.is_file() and sha(persisted)==download_sha,"already-downloaded physical copy unchanged after global Stop")
        print("PASS B real Stop cleared both and revoked old export; earlier real browser download independently reopened and persisted unchanged")

        # Intercept the *single exact* app-owned stop endpoint on B only.
        # All import/preview/export/successful Stop requests reach the actual server.
        upload(first,raw_a,"合成丙.xlsx")
        before_failed=preview(first,4)
        first.locator("#open-review").click()
        expect(first.locator("#review")).to_be_visible()
        def fail_only_stop(route):
            require(route.request.url==h.base+STOP and route.request.method=="POST","unexpected fault intercept")
            own_stops.append(1)
            route.fulfill(status=503,content_type="application/json",body='{"ok":false}')
        second.route(h.base+STOP,fail_only_stop,times=1)
        with second.expect_response(lambda r:r.url==h.base+STOP and r.request.method=="POST") as failed:
            second.locator("#stop").click()
        require(failed.value.status==503 and len(own_stops)==1,"one synthetic failure isolated to B's own exact Stop")
        expect(second.locator("#status")).to_contain_text("未确认本机任务停止")
        expect(first.locator("#status")).to_contain_text("另一标签请求停止")
        require("已停止" not in first.locator("#status").text_content(),"A cannot claim failed B Stop as success")
        cleared(first)
        expect(second.locator("#workbook")).to_be_disabled()
        require(len(h.stages())==1,"failed stop did not actually stop the real server")
        print("PASS injected B Stop failure: A removed old content but reported REQUESTED only; B reported unconfirmed and blocked work")

        with second.expect_response(lambda r:r.url==h.base+STOP and r.request.method=="POST") as recovered:
            second.locator("#stop").click()
        require(recovered.value.status==200,"same-tab retry reaches real service")
        expect(second.locator("#status")).to_contain_text("已停止未交付的任务")
        expect(second.locator("#workbook")).to_be_enabled()
        cleared(first)
        cleared(second)
        denied(before_failed,"old A preview denied after successful Stop retry")
        require(not h.stages(),"confirmed Stop retry removed private stage")
        require(sha(persisted)==download_sha,"download remains after retry")
        require(not blocked and not errors,"no browser request outside exact app origin and no browser page exception")
        print("PASS confirmed retry restored controls, revoked prior A preview; zero external requests across both tabs")
        context.close()
        browser.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app",type=Path,required=True)
    parser.add_argument("--dotnet",type=Path,required=True)
    parser.add_argument("--chromium",type=Path,required=True)
    parser.add_argument("--helper",type=Path,default=HELPER)
    options=parser.parse_args()
    options.app=options.app.resolve()
    options.dotnet=options.dotnet.resolve()
    options.chromium=options.chromium.resolve()
    run(options)
