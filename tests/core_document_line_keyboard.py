"""Actual Linux release fixture: DOCX -> manually typed line numbers -> synthetic local mock -> saved UTF-8 TXT.
Usage: python3 tests/core_document_line_keyboard.py /absolute/path/SkyPilot.LinuxDesk
No remote provider configuration. Only the fixture and a disposable neighboring sentinel are used.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from ai_acceptance import running
from core_document_workflow import GOAL,TITLE,LEFT_OUT,ACTION,TAIL,SIBLING,PATH,fixture,sha

def run(cmd):
    checks=[];outside=[];errors=[];reads=[];sends=[];downloads=[];other=[]
    def check(label,ok=True):
        assert ok,label
        checks.append(label)
    blob=fixture();assert PATH.read_bytes()==blob
    with tempfile.TemporaryDirectory(prefix="skypilot-docline-synth-") as temp:
        root=Path(temp);doc=root/"合成会议纪要.docx";doc.write_bytes(blob)
        neighbor=root/"未选取的虚构附件.txt";neighbor.write_text(SIBLING,encoding="utf-8")
        originals=[sha(x.read_bytes()) for x in (doc,neighbor)]
        with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as svc,sync_playwright() as pw:
            b=pw.chromium.launch(headless=True,executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
                                 args=["--disable-background-networking","--disable-dev-shm-usage","--no-proxy-server"])
            c=b.new_context(service_workers="block",accept_downloads=True,locale="zh-CN",viewport={"width":1130,"height":800})
            def observe(r):
                req=r.request
                if not req.url.startswith(svc.url+"/"):
                    outside.append("off-origin");r.abort();return
                path=urlsplit(req.url).path
                if path=="/api/docx/read":reads.append(req.post_data_json)
                elif path=="/api/ai/suggest":sends.append(req.post_data_json)
                elif path in {"/api/ai/vision","/api/ai/transcribe","/api/ai/configure","/api/ai/disconnect"}:other.append(path)
                r.continue_()
            c.route("**/*",observe);p=c.new_page();p.set_default_timeout(5000)
            p.on("pageerror",lambda x:errors.append(str(x)));p.on("download",lambda x:downloads.append(x.suggested_filename))
            p.goto(svc.url);expect(p.locator("#ai-status")).to_contain_text("本机模拟")
            cd=lambda id:p.locator("#cd-"+id)
            ai=lambda id:p.locator("#ai-"+id)
            p.locator("#core-goal").fill(GOAL);p.locator("#core-goal").press("Enter")
            p.locator('[data-core-open="document"]').press("Enter")
            with p.expect_file_chooser() as pick:cd("file").press("Enter")
            pick.value.set_files(str(doc));expect(cd("extract")).to_be_enabled()
            check("no file read or model contact on selecting file or opening route",not reads and not sends)
            with p.expect_response(lambda r:r.url.endswith("/api/docx/read")) as res:cd("extract").press("Enter")
            assert res.value.status==200
            full="\n".join((TITLE,LEFT_OUT,ACTION,TAIL))
            expect(cd("body")).to_have_value(full)
            check("exact one original document and no filename, path or adjacent file sent for local reading",
                  len(reads)==1 and set(reads[0])=={"base64"} and base64.b64decode(reads[0]["base64"],validate=True)==blob)
            cd("line-panel").locator("summary").press("Enter")
            expect(cd("line-info")).to_contain_text("4 行")
            first=cd("line-start");last=cd("line-end");stage=cd("stage-lines")
            expect(first).to_have_value("");expect(last).to_have_value("");expect(stage).to_be_disabled()
            first.focus();p.keyboard.type("3");p.keyboard.press("Tab");expect(last).to_be_focused()
            p.keyboard.type("3");p.keyboard.press("Tab");expect(stage).to_be_focused();p.keyboard.press("Enter")
            expect(cd("excerpt")).to_have_text(ACTION);expect(cd("review")).to_be_visible()
            check("real keyboard entry 3 to 3 + Tab/Enter stages exactly third visible line without sending",not sends)
            last.focus();p.keyboard.press("Control+a");p.keyboard.type("4")
            expect(cd("review")).to_be_hidden();expect(cd("excerpt")).to_have_text("")
            last.press("Tab");expect(stage).to_be_focused();stage.press("Enter")
            expect(cd("excerpt")).to_have_text(ACTION+"\n"+TAIL)
            last.focus();p.keyboard.press("Control+a");p.keyboard.type("0")
            expect(stage).to_be_disabled();expect(cd("review")).to_be_hidden();expect(cd("excerpt")).to_have_text("")
            check("editing range invalidates old review, 3–4 preserves both lines, zero is rejected",not sends)
            last.focus();p.keyboard.press("Control+a");p.keyboard.type("3");last.press("Tab");stage.press("Enter")
            ai("task").fill("已有的虚构任务");cd("handoff").press("Enter")
            expect(ai("task")).to_have_value("已有的虚构任务");expect(ai("source")).to_have_value("")
            expect(cd("excerpt")).to_have_text(ACTION);expect(cd("state")).to_contain_text("未覆盖")
            ai("clear").press("Enter");cd("handoff").press("Enter")
            expect(ai("source")).to_have_value(ACTION);expect(ai("task")).to_have_value("");expect(cd("review")).to_be_hidden()
            check("an existing task cannot be overwritten; an empty panel receives only exact reviewed line",not sends)
            p.locator('[data-core-open="draft"]').press("Enter");p.locator("[data-core-fill-goal]").press("Enter")
            expect(ai("task")).to_have_value(GOAL);ai("preview").press("Enter")
            expect(ai("destination")).to_contain_text("本机演示器");expect(ai("destination")).to_contain_text("DOCX")
            expect(ai("review-source")).to_have_text(ACTION);expect(ai("review-task")).to_have_text(GOAL)
            ai("cancel").press("Enter");expect(ai("source")).to_have_value(ACTION);assert not sends
            ai("preview").press("Enter");expect(ai("confirm")).to_have_text("确认运行本机演示")
            with p.expect_response(lambda r:r.url.endswith("/api/ai/suggest")) as received:ai("confirm").press("Enter")
            output="- "+ACTION;response=received.value.json()
            assert received.value.status==200 and response.get("provider")=="mock" and response["suggestion"]=={"kind":"checklist","text":output}
            expect(ai("output")).to_have_text(output);expect(ai("attribution")).to_contain_text("不是在线模型回复")
            check("exactly one explicit local rules request and reply; neighboring paragraphs not in request",sends==[dict(task=GOAL,text=ACTION)])
            assert not downloads
            with p.expect_download() as d:ai("download").press("Enter")
            dl=d.value;path=root/"已核对的合成结果.txt";dl.save_as(str(path))
            check("one manual download equals the exact UTF-8 bytes of the reviewed model result",
                  downloads==["SkyPilot-AI-建议.txt"] and path.read_bytes()==output.encode("utf-8"))
            expect(cd("body")).to_have_value(full)
            check("displayed adjacent paragraphs, selected document and unselected sibling unchanged",
                  originals==[sha(x.read_bytes()) for x in (doc,neighbor)])
            check("no foreign browser requests, other inference, unhandled page errors or browser storage",
                  not outside and not errors and not other and p.evaluate("!localStorage.length&&!sessionStorage.length"))
            print(json.dumps(dict(passed=len(checks),checks=checks,chromium=b.version,inputSHA256=originals[0],neighborSHA256=originals[1],
                downloadSHA256=sha(path.read_bytes()),downloadBytes=len(path.read_bytes()),docxReads=len(reads),explicitMockSubmissions=len(sends),
                externalBrowserRequests=len(outside),liveProviderCalls=0,pageErrors=len(errors)),ensure_ascii=False,indent=2))
            c.close();b.close()
if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("command",nargs="+");run(ap.parse_args().command)
