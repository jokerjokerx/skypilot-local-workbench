"""Linux candidate: synthetic DOCX → selected passage → local mock → exact reviewed TXT.

No remote provider or credentials. Accept an absolute candidate executable (or dotnet + absolute DLL).
The submitted documents are synthetic; the source and sibling sentinel are never modified.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit
from xml.sax.saxutils import escape
from zipfile import ZIP_STORED, ZipFile, ZipInfo

GOAL = "从 Word 文档总结待办"
TITLE = "【虚构会议纪要】演示用品整理会"
LEFT_OUT = "仅作范围标记：紫色风筝停留在仓外，勿带入待办。"
PASSAGE = "周五上午十点，把蓝色笔记本放到书架上。"
ACTION = "行动项（只选括号之间的正文）：〔" + PASSAGE + "〕。"
TAIL = "补充说明：纸飞机的存放位置尚未确定。"
SIBLING = "未选择的虚构附件，请保留：橙色书签。"
PATH = Path(__file__).absolute().parent / "fixtures" / "synthetic-meeting-minutes.docx"

def fixture() -> bytes:
    """Deterministic OPC package, no personal metadata, styles, assets or links."""
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join('<w:p><w:r><w:t>'+escape(t)+'</w:t></w:r></w:p>' for t in (TITLE, LEFT_OUT, ACTION, TAIL)) + '<w:sectPr/></w:body></w:document>',
    }
    out = io.BytesIO()
    with ZipFile(out,"w",compression=ZIP_STORED) as doc:
        for name,content in parts.items():
            info=ZipInfo(name,date_time=(2000,1,1,0,0,0));info.create_system=0
            doc.writestr(info,('<?xml version="1.0" encoding="UTF-8"?>'+content).encode("utf-8"),compress_type=ZIP_STORED)
    return out.getvalue()

def sha(data:bytes)->str:
    return hashlib.sha256(data).hexdigest()

def run(cmd):
    from playwright.sync_api import sync_playwright, expect
    from ai_acceptance import running
    assert PATH.is_file() and PATH.read_bytes()==fixture(),"DOCX fixture does not match reproducible generator"
    passed=[]
    def check(name,value=True):
        if not value:raise AssertionError(name)
        passed.append(name)

    with tempfile.TemporaryDirectory(prefix="skypilot-docx-synthetic-") as tmp:
        root=Path(tmp);selected=root/"虚构会议纪要.docx";selected.write_bytes(fixture())
        sibling=root/"未选择的虚构附件.txt";sibling.write_text(SIBLING, encoding="utf-8")
        before={f.name:sha(f.read_bytes()) for f in (selected,sibling)}
        with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as service, sync_playwright() as pw:
            b=pw.chromium.launch(headless=True,executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
                args=["--disable-background-networking","--disable-dev-shm-usage","--no-proxy-server"])
            context=b.new_context(service_workers="block",accept_downloads=True,locale="zh-CN",viewport={"width":1130,"height":800})
            api=[];uploads=[];submissions=[];external=[];other=[];errors=[];downloads=[]
            def observe(route):
                req=route.request
                if not req.url.startswith(service.url+"/"):
                    external.append("foreign");route.abort();return
                path=urlsplit(req.url).path
                if path.startswith("/api/"):
                    api.append(path)
                    if path=="/api/docx/read":
                        body=req.post_data_buffer or b"";uploads.append(body)
                    elif path=="/api/ai/suggest":
                        submissions.append({"data":req.post_data_json,"revision":req.header_value("x-skypilot-ai-revision")})
                    elif path in {"/api/ai/vision","/api/ai/transcribe","/api/ai/configure","/api/ai/disconnect"}:other.append(path)
                route.continue_()
            context.route("**/*",observe)
            p=context.new_page();p.set_default_timeout(5000)
            p.on("pageerror",lambda _:errors.append("pageerror"));p.on("download",lambda d:downloads.append(d.suggested_filename))
            p.goto(service.url);expect(p.locator("#ai-status")).to_contain_text("本机模拟")
            p.locator("#core-goal").fill(GOAL);p.locator("#core-goal").press("Enter")
            buttons=p.locator("#core-steps [data-core-open]")
            check("goal yields reviewable document → AI route",buttons.evaluate_all("(xs)=>xs.map(x=>x.dataset.coreOpen)")==["document","draft"])
            p.locator('[data-core-open="document"]').click()
            expect(p.locator("#core-document")).to_be_visible()
            expect(p.locator("#ai-task")).to_have_value("");expect(p.locator("#ai-source")).to_have_value("")
            check("opening a route does not parse a file, pre-fill AI, or infer",not uploads and not submissions)
            # Publicly documented DOM contracts below; use real controls and the actual candidate parser.
            use_document(p,expect,check,selected,uploads,submissions,downloads,root)
            check("selected DOCX and its unselected neighbor are unchanged",before=={f.name:sha(f.read_bytes()) for f in (selected,sibling)})
            check("no outside browser requests, unexpected media/model config, page errors or browser storage",
                  not external and not other and not errors and p.evaluate("!localStorage.length && !sessionStorage.length"))
            print(json.dumps({"passed":len(passed),"cases":passed,"chromium":b.version,"fixtureSHA256":before[selected.name],
                "fixtureBytes":len(fixture()),"readCalls":len(uploads),"confirmedLocalMockCalls":len(submissions),
                "fileDownloads":len(downloads),"externalBrowserRequests":len(external),"liveModelCalls":0,"pageErrors":len(errors)},ensure_ascii=False,indent=2))
            context.close();b.close()

def use_document(p,expect,check,selected,uploads,submissions,downloads,root):
    import base64
    cd=lambda name:p.locator("#cd-"+name)
    ai=lambda name:p.locator("#ai-"+name)
    picker=cd("file")
    check("file chooser admits one file, without directory access",picker.get_attribute("multiple") is None and picker.get_attribute("webkitdirectory") is None)
    with p.expect_file_chooser() as chosen:picker.click()
    chosen.value.set_files(str(selected))
    expect(cd("extract")).to_be_enabled();expect(cd("result")).to_be_hidden()
    check("choosing only stores the file; no upload and no automatic model submission",not uploads and not submissions)
    with p.expect_response(lambda r:r.url.endswith("/api/docx/read")) as received:cd("extract").click()
    assert received.value.status==200,"actual candidate rejected synthetic DOCX"
    meta=received.value.json()
    assert meta["provider"]=="local-docx" and meta["paragraphs"]==4 and meta["tableRows"]==0
    expect(cd("body")).to_be_visible();expected="\n".join((TITLE,LEFT_OUT,ACTION,TAIL))
    expect(cd("body")).to_have_value(expected);expect(cd("limitations").locator("li").first).to_be_visible()
    assert cd("body").get_attribute("readonly") is not None and cd("body").evaluate("e=>e.selectionStart===e.selectionEnd")
    wire=json.loads(uploads[0]);assert set(wire)=={"base64"}
    check("one explicit local read contains only exact selected DOCX bytes, no name/path/sibling",
          len(uploads)==1 and base64.b64decode(wire["base64"],validate=True)==fixture() and not submissions)
    expect(cd("stage")).to_be_disabled();expect(cd("review")).to_be_hidden()
    # Physical keyboard events select a substring, not the whole document or even the full action paragraph.
    body=cd("body");body.focus();p.keyboard.press("Control+Home")
    for _ in range(expected.index(PASSAGE)):p.keyboard.press("ArrowRight")
    for _ in PASSAGE:p.keyboard.press("Shift+ArrowRight")
    expect(cd("stage")).to_be_enabled();cd("stage").click()
    expect(cd("excerpt")).to_have_text(PASSAGE);expect(ai("source")).to_have_value("")
    check("manual substring selection staged verbatim, no AI input or request yet",not submissions)

    for field in ("task","source"):
        ai(field).fill("已有的虚构草稿");cd("handoff").click()
        expect(ai(field)).to_have_value("已有的虚构草稿");expect(cd("excerpt")).to_have_text(PASSAGE)
        expect(cd("review")).to_be_visible();expect(cd("state")).to_contain_text("未覆盖");ai("clear").click()
    check("task-only and source-only drafts each reject document handoff without losing selected passage",not submissions)
    cd("handoff").click();expect(ai("source")).to_have_value(PASSAGE);expect(ai("task")).to_have_value("")
    expect(cd("review")).to_be_hidden();expect(ai("review")).to_be_hidden()
    check("empty AI panel accepts exactly the staged selection without surrounding paragraphs, file or send",not submissions)
    p.locator('[data-core-open="draft"]').click();p.locator("[data-core-fill-goal]").click()
    expect(ai("task")).to_have_value(GOAL);expect(ai("source")).to_have_value(PASSAGE)
    ai("preview").click();expect(ai("confirm")).to_be_enabled()
    expect(ai("destination")).to_contain_text("本机演示器");expect(ai("destination")).to_contain_text("不调用在线模型")
    expect(ai("destination")).to_contain_text("DOCX");expect(ai("review-task")).to_have_text(GOAL);expect(ai("review-source")).to_have_text(PASSAGE)
    ai("cancel").click();expect(ai("source")).to_have_value(PASSAGE);expect(ai("review")).to_be_hidden()
    check("canceling exact review does not auto-send, preserves task and excerpt",not submissions)
    ai("preview").click();expect(ai("confirm")).to_have_text("确认运行本机演示");expect(ai("review")).to_be_visible()
    with p.expect_response(lambda r:r.url.endswith("/api/ai/suggest")) as submitted:ai("confirm").click()
    response=submitted.value.json()
    assert submitted.value.status==200 and response.get("provider")=="mock" and response.get("suggestion",{}).get("kind")=="checklist"
    expected_answer="- "+PASSAGE
    expect(ai("output")).to_have_text(expected_answer);expect(ai("attribution")).to_contain_text("本机规则演示 · 不是在线模型回复")
    check("one explicit local mock sees only user goal and excerpt; exact fixture receipt, not live AI",
          len(submissions)==1 and submissions[0]["data"]=={"task":GOAL,"text":PASSAGE} and int(submissions[0]["revision"])>0 and
          response["suggestion"]["text"]==expected_answer)
    assert not downloads
    with p.expect_download() as dl:ai("download").click()
    download=dl.value
    assert download.suggested_filename=="SkyPilot-AI-建议.txt"
    saved=root/"explicit-result.txt";download.save_as(str(saved));expected_bytes=expected_answer.encode("utf-8")
    check("download byte-for-byte equals the reviewed UTF-8 result and only happens on click",
          saved.read_bytes()==expected_bytes and downloads==["SkyPilot-AI-建议.txt"])
    # Isolate result-only collision: suppress browser input events on the two DOM fields.
    # A UI that only checks field values would now destroy a perfectly valid existing result.
    for field in ("task","source"):ai(field).evaluate("e=>{e.value=''}")
    cd("stage").click();cd("handoff").click();expect(cd("state")).to_contain_text("未覆盖")
    expect(ai("output")).to_have_text(expected_answer);expect(ai("source")).to_have_value("");expect(cd("excerpt")).to_have_text(PASSAGE)
    check("result-only panel refuses handoff with unchanged response; no repeat parser or model calls",
          len(uploads)==1 and len(submissions)==1)
    p.locator("#stop").click();expect(cd("body")).to_have_value("");expect(cd("review")).to_be_hidden()
    expect(ai("output")).to_have_text("");expect(ai("source")).to_have_value("")
    check("stop clears previews and stale selections without erasing the user-downloaded copy",saved.read_bytes()==expected_bytes)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",nargs="+",help="absolute Linux executable, or dotnet followed by absolute DLL")
    opts=parser.parse_args();run(opts.command)
