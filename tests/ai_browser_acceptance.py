#!/usr/bin/env python3
"""Detailed Chromium + real local service checks using entirely synthetic data.
Usage: SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/ai_browser_acceptance.py /path/to/SkyPilot.LinuxDesk
Only the late-response test injects a synthetic deferred browser response.
"""
from pathlib import Path
import os
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

from ai_acceptance import KEY, running

def run(cmd):
    with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as service, \
            tempfile.TemporaryDirectory(prefix="skypilot-ai-browser-") as tmp, sync_playwright() as pw:
        base=service.url
        binary=os.getenv("SKYPILOT_CHROMIUM")
        browser=pw.chromium.launch(executable_path=binary or None,args=[
            "--disable-background-networking","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        context=browser.new_context(viewport={"width":980,"height":800},
            locale="zh-CN",accept_downloads=True, service_workers="block")
        context.grant_permissions(["clipboard-read","clipboard-write"],origin=base)
        page=context.new_page()
        page.set_default_timeout(5500)
        errors=[]; blocked=[]; suggestions=[]; downloads=[]
        def gate(route):
            req=route.request
            if not req.url.startswith(base+"/"):
                blocked.append(req.resource_type)
                route.abort()
                return
            if req.url == base+"/api/ai/suggest":
                suggestions.append(req.post_data_json)
            route.continue_()
        context.route("**/*",gate)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("download",lambda ev:downloads.append(ev.suggested_filename))
        page.add_init_script("""(() => {
          const native=window.fetch.bind(window);
          window.aiSyntheticGate={on:false, pending:false, finish:null};
          window.fetch=(resource, options={}) => {
            const path=new URL(resource instanceof Request ? resource.url : resource, location.href).pathname;
            const gate=window.aiSyntheticGate;
            if (gate.on && path === '/api/ai/suggest') {
              gate.pending=true;
              return new Promise(resolve => {gate.finish=()=>{
                gate.pending=false;
                resolve(new Response(JSON.stringify({ok:true,provider:'mock',
                  suggestion:{kind:'summary',text:'SYNTHETIC-STALE-RESULT'}}),
                  {status:200,headers:{'Content-Type':'application/json'}}));
              };});
            }
            return native(resource, options);
          };
        })()""")
        with context:
            page.goto(base+"/",wait_until="networkidle")
            page.locator('a[href="#ai-assistant"]').first.click()
            panel=page.locator("#ai-assistant")
            expect(panel).to_be_visible()
            task=panel.locator("#ai-task"); source=panel.locator("#ai-source")
            q=lambda name:panel.locator("#ai-"+name)
            expect(q("status")).to_contain_text(re_mock())
            sample="合成项目通知\n<b>合成标记</b>\n合成项目通知"
            task.fill("dedupe"); source.fill(sample)
            assert not suggestions and not downloads, "typing must not send or export"
            q("preview").click()
            expect(q("review-task")).to_contain_text("dedupe")
            expect(q("review-source")).to_contain_text("合成项目通知")
            assert q("review-source").locator("b").count()==0, "review interprets text as HTML"
            q("cancel").click()
            assert not suggestions and not downloads,"canceling preview must not send or export"
            q("preview").click()
            q("confirm").click()
            output=q("output")
            expect(output).to_contain_text("<b>合成标记</b>")
            assert output.locator("b").count()==0
            expected=output.text_content()
            assert expected.count("合成项目通知")==1
            assert suggestions==[{"text":sample,"task":"dedupe"}], "only reviewed source/task submitted"
            assert not downloads, "suggestion automatically downloaded"
            # Desktop client keeps output as a suggestion until the user chooses export.
            assert source.input_value()==sample, "suggest did not preserve source"
            q("copy").click()
            assert page.evaluate("navigator.clipboard.readText()")==expected,"copied text differs"
            with page.expect_download() as pending: q("download").click()
            download=pending.value
            assert download.suggested_filename.lower().endswith(".txt")
            path=Path(tmp)/"synthetic-export.txt"; download.save_as(path)
            assert download.failure() is None and path.read_bytes().decode("utf-8-sig")==expected
            assert len(downloads)==1 and len(suggestions)==1
            q("clear").click()
            expect(task).to_have_value(""); expect(source).to_have_value("")
            assert not (output.text_content() or "").strip()
            # Deliberately return a late synthetic result after user cancellation. The
            # fixture ignores AbortSignal; validates UI epoch protection, not server timeout.
            page.evaluate("aiSyntheticGate.on=true")
            task.fill("summary"); source.fill("第二次合成演示。")
            q("preview").click(); q("confirm").click()
            page.wait_for_function("aiSyntheticGate.pending")
            q("abort").click()
            page.evaluate("aiSyntheticGate.finish()")
            page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
            assert "SYNTHETIC-STALE-RESULT" not in (output.text_content() or "")
            assert len(downloads)==1 and len(suggestions)==1
            # Global stop clears drafts even when no AI request is in flight.
            page.locator("#stop").click()
            expect(source).to_have_value(""); expect(task).to_have_value("")
            assert not blocked and not errors, f"external requests={len(blocked)}, page errors={len(errors)}"
        # Show an actual remote configuration without contacting a provider. Stop after
        # reviewing, and make accidental submissions impossible: block /suggest in Chromium.
        remote={"SKYPILOT_AI_MODE":"remote","SKYPILOT_AI_BASE_URL":"https://example.invalid:8443/v1",
                "SKYPILOT_AI_MODEL":"synthetic-model","SKYPILOT_AI_API_KEY":KEY}
        with running(cmd,remote) as configured, browser.new_context(service_workers="block") as rc:
            rp=rc.new_page(); rp.set_default_timeout(5500)
            prohibited=[]
            def remote_gate(route):
                if route.request.url==configured.url+"/api/ai/suggest" or not route.request.url.startswith(configured.url+"/"):
                    prohibited.append(route.request.method); route.abort()
                else:
                    route.continue_()
            rc.route("**/*",remote_gate)
            rp.goto(configured.url+"/",wait_until="networkidle")
            rp.locator('a[href="#ai-assistant"]').first.click()
            expect(rp.locator("#ai-status")).to_contain_text("example.invalid:8443")
            expect(rp.locator("#ai-status")).to_contain_text("synthetic-model")
            rp.locator("#ai-task").fill("summary"); rp.locator("#ai-source").fill("纯合成原文")
            rp.locator("#ai-preview").click()
            expect(rp.locator("#ai-destination")).to_contain_text("example.invalid:8443")
            expect(rp.locator("#ai-destination")).to_contain_text("synthetic-model")
            expect(rp.locator("#ai-review-source")).to_have_text("纯合成原文")
            rp.locator("#ai-cancel").click()
            assert KEY not in rp.content() and not prohibited, "remote preview leaked key or submitted without consent"
        version=browser.version
        browser.close()
        print(f"PASS: Chromium {version}; real review/cancel/review/submit, exact mock result, literal text, explicit clipboard copy, byte-checked TXT export, local clear, late synthetic reply discarded, global stop; remote-mode host/model disclosure and cancel without sending; 1 actual loopback suggestion; 0 external requests or page errors.")

def re_mock():
    import re
    return re.compile("本机演示|模拟|模擬|mock",re.I)

if __name__=="__main__":
    if len(sys.argv)<2:
        raise SystemExit(__doc__)
    run(sys.argv[1:])
