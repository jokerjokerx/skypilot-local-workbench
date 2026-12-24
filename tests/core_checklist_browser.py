"""Chromium UI acceptance, synthetic only. Default: static source fixture/intercepted service; --service: real local mock.
No actual online model/key, user documents, system tasks, clipboard contents, storage or reminders.
"""
import argparse,json,os,re,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import nullcontext
from playwright.sync_api import expect,sync_playwright
WEB=Path(__file__).resolve().parents[1]/"web"
FIX="http://127.0.0.1:37817";SOURCE="UNSELECTED-A\nordered paper notes\nUNSELECTED-B";SNIPPET="ordered paper notes"

def run(cmd):
    from ai_acceptance import running
    html=(WEB/"index.html").read_text().replace("__SKYPILOT_SESSION__","fixture-checklist")
    html=re.sub(r'<script\b[^>]*\bsrc="/(?!(?:ai-assistant|core-checklist)\.mjs")[^"]+"[^>]*></script>',"",html)
    guard=running(cmd,{"SKYPILOT_AI_MODE":"mock"}) if cmd else nullcontext(None)
    cases=[];outside=[];sent=[];other=[];errors=[];downloads=[]
    def check(label,pred=True):
        assert pred,label
        cases.append(label)
    with guard as svc,sync_playwright() as pw,tempfile.TemporaryDirectory(prefix="skypilot-checklist-") as temp:
        base=svc.url if svc else FIX
        b=pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
            args=["--no-proxy-server","--disable-background-networking","--disable-dev-shm-usage"])
        c=b.new_context(service_workers="block",accept_downloads=True,locale="zh-CN",viewport={"width":1000,"height":790})
        def route(r):
            req=r.request
            if not req.url.startswith(base+"/"):outside.append("foreign");r.abort();return
            path=urlsplit(req.url).path
            if path=="/api/ai/suggest":sent.append(req.post_data_json)
            elif path in {"/api/ai/vision","/api/ai/transcribe","/api/ai/configure","/api/ai/disconnect"}:other.append(path)
            if svc:r.continue_();return
            if path=="/":r.fulfill(content_type="text/html;charset=utf-8",body=html);return
            if path=="/api/ai/status":
                assert req.post_data_json=={}
                r.fulfill(json=dict(ok=True,configured=True,protocol='',inferenceUrl='',audioUrl='',provider="mock",model="synthetic-rules",destination="",configurationRevision=1));return
            if path=="/api/ai/suggest":
                r.fulfill(json=dict(ok=True,provider="mock",suggestion=dict(kind="rewrite",text=SOURCE)));return
            fn=(WEB/path.lstrip("/")).resolve()
            assert fn.parent==WEB and fn.is_file(),path
            r.fulfill(body=fn.read_bytes(),content_type="text/css" if fn.suffix==".css" else "text/javascript")
        c.route("**/*",route)
        c.add_init_script("""(() => {window.fixtureCalls={clipboard:0,storage:0};
         const old=Storage.prototype.setItem;Storage.prototype.setItem=function(...xs){fixtureCalls.storage++;return old.apply(this,xs)};
         if(navigator.clipboard)for(const k of ['read','readText','write','writeText'])Object.defineProperty(navigator.clipboard,k,{value:()=>{fixtureCalls.clipboard++;throw Error('unexpected clipboard API');}});
        })()""")
        p=c.new_page();p.set_default_timeout(5000);p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename))
        p.goto(base);dc=lambda x:p.locator("#dc-"+x);ai=lambda x:p.locator("#ai-"+x)
        expect(dc("title")).to_have_text("今天的事项");expect(dc("items").locator("li")).to_have_count(0);expect(dc("export")).to_be_disabled()
        dc("from-answer").click();expect(dc("status")).to_contain_text("选中");expect(dc("input")).to_have_value("")
        text="  核对便笺  \n\n[x] 手写标记\n[x] 手写标记"
        dc("input").fill(text);dc("preview").press("Enter")
        expect(dc("add-summary")).to_contain_text("新增 3 项，忽略 1 个空白行")
        assert dc("add-rows").locator("li").all_text_contents()==["  核对便笺  ","[x] 手写标记","[x] 手写标记"]
        expect(dc("items").locator("li")).to_have_count(0);dc("add-cancel").click();expect(dc("input")).to_have_value(text)
        dc("preview").click();dc("input").fill(text+"!");expect(dc("add-review")).to_be_hidden();dc("input").fill(text)
        dc("preview").click();dc("add").evaluate("e=>e.click()");expect(dc("items").locator("li")).to_have_count(0)
        dc("add").press("Enter");expect(dc("items").locator("li")).to_have_count(3);expect(dc("input")).to_have_value("")
        check("local manual review, edit/cancel and trusted confirmation only; blank count, duplicates, whitespace and literal checkbox text retained",not sent and not downloads)
        expect(dc("check-2")).not_to_be_checked();dc("check-1").press("Space");expect(dc("check-1")).to_be_checked();expect(dc("count")).to_contain_text("勾选 1 项")
        dc("edit-1").click();dc("edit-input").fill("事项已由我改名");dc("edit-2").click();expect(dc("edit-input")).to_have_value("事项已由我改名")
        dc("edit-save").press("Enter");expect(dc("text-1")).to_have_text("事项已由我改名");expect(dc("check-1")).to_be_checked()
        dc("remove-2").click();expect(dc("text-2")).to_have_count(0);expect(dc("text-3")).to_have_text("[x] 手写标记")
        check("individual toggle, edit preservation and remove one of two equal items",not sent)
        dc("export").click();expect(dc("export-preview")).to_have_text("[x] 事项已由我改名\n[ ] [x] 手写标记\n",use_inner_text=False)
        dc("check-1").press("Space");expect(dc("export-panel")).to_be_hidden();dc("export").click();dc("export-cancel").click()
        assert not downloads
        dc("export").click();expected=dc("export-preview").text_content();assert expected=="[ ] 事项已由我改名\n[ ] [x] 手写标记\n"
        with p.expect_download() as dl:dc("download").click()
        dest=Path(temp)/"explicit.txt";dl.value.save_as(str(dest))
        check("only explicit reviewed UTF-8 TXT downloaded, no BOM; stale/cancelled export never downloads",downloads==["SkyPilot-今日事项.txt"] and dest.read_bytes()==expected.encode())
        dc("input").fill("b"*241);dc("preview").click();expect(dc("status")).to_contain_text("241");expect(dc("add-review")).to_be_hidden()
        expect(dc("input")).to_have_value("b"*241);expect(dc("items").locator("li")).to_have_count(2);dc("input").fill("")
        dc("input").fill("\n".join(["演示项目"]*49));dc("preview").click();expect(dc("status")).to_contain_text("超过 50 项")
        expect(dc("items").locator("li")).to_have_count(2)
        check("oversize row or over-capacity batch keeps full input, no partial additions")
        dc("clear").click();expect(dc("clear-cancel")).to_be_focused();dc("clear-cancel").click();expect(dc("items").locator("li")).to_have_count(2)
        dc("clear").click();dc("input").fill("清空前又修改");expect(dc("clear-panel")).to_be_hidden()
        dc("clear").click();dc("clear-confirm").press("Enter");expect(dc("items").locator("li")).to_have_count(0);expect(dc("input")).to_have_value("")
        check("clear cancellable and stale clear discarded; explicit confirmation required",not sent)
        ai("task").fill("rewrite");ai("source").fill(SOURCE);ai("preview").click();expect(ai("confirm")).to_have_text("确认运行本机演示")
        with p.expect_response(lambda r:r.url.endswith("/api/ai/suggest")) as got:ai("confirm").click()
        assert got.value.json()["provider"]=="mock";expect(ai("output")).to_have_text(SOURCE)
        def chooseSnippet():
            # Read geometry of two characters, then perform a native mouse drag. No DOM selection mutation.
            out=ai("output");out.evaluate("e=>e.scrollIntoView({block:'center',behavior:'instant'})")
            points=out.evaluate("""(e,t)=>{const n=e.firstChild,i=n.textContent.indexOf(t),r=new Range(),result=[];
             if(i<0)throw Error('missing synthetic marker');
             for(const k of [i,i+t.length-1]){r.setStart(n,k);r.setEnd(n,k+1);const b=r.getBoundingClientRect();
              result.push([k===i?b.left+0.2:b.right-0.2,(b.top+b.bottom)/2]);}return result;}""",SNIPPET)
            p.mouse.move(*points[0]);p.mouse.down();p.mouse.move(*points[1],steps=10);p.mouse.up()
            assert p.evaluate("getSelection().toString()")==SNIPPET
        p.evaluate("""()=>{const r=new Range();r.setStart(document.querySelector('#ai-attribution').firstChild,0);r.setEnd(document.querySelector('#ai-output').firstChild,4);const s=getSelection();s.removeAllRanges();s.addRange(r);}""")
        dc("from-answer").click();expect(dc("input")).to_have_value("")
        expect(dc("status")).to_contain_text("选中")
        dc("input").fill("已有输入");chooseSnippet();dc("from-answer").click();expect(dc("input")).to_have_value("已有输入")
        dc("input").fill("");chooseSnippet();dc("from-answer").click();expect(dc("input")).to_have_value(SNIPPET);expect(dc("items").locator("li")).to_have_count(0)
        expect(ai("output")).to_have_text(SOURCE);dc("preview").click();dc("add").click();expect(dc("items").locator("li")).to_have_count(1)
        check("real mouse-selected excerpt only; occupied checklist input preserved; one manual mock elsewhere, no extra inference/automatic addition",
              sent==[{"task":"rewrite","text":SOURCE}])
        dc("edit-"+dc("items").locator("li").first.get_attribute("data-id")).click();dc("edit-input").fill("尚未提交")
        p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");expect(dc("items").locator("li")).to_have_count(0)
        expect(dc("edit-input")).to_have_value("");expect(dc("input")).to_have_value("");expect(dc("export-preview")).to_have_text("")
        check("Stop drops board, pending edit and transient contents; saved file still intact",dest.read_bytes()==expected.encode())
        check("active session made zero clipboard or storage writes before navigation",
              p.evaluate("!fixtureCalls.storage&&!fixtureCalls.clipboard&&!localStorage.length&&!sessionStorage.length"))
        dc("input").fill("不持久化");p.reload();expect(dc("input")).to_have_value("")
        check("no external browser requests, storage, clipboard calls, unwanted provider actions or page errors",
              not outside and not other and not errors and p.evaluate("!localStorage.length&&!sessionStorage.length&&!fixtureCalls.storage&&!fixtureCalls.clipboard"))
        print(json.dumps(dict(mode="actual-service-local-mock" if svc else "source-intercepted-local-mock",passed=len(cases),checks=cases,
            chromium=b.version,externalBrowserRequests=len(outside),explicitLocalMockCalls=len(sent),liveModelCalls=0,downloads=len(downloads),pageErrors=len(errors)),ensure_ascii=False,indent=2))
        c.close();b.close()
if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument("--service",nargs="+");run(ap.parse_args().service)
