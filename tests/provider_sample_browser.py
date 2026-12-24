"""UI acceptance, only intercepted synthetic data. No external model/keys or business files."""
import json
import os
import re
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:37310"
WEB = Path(__file__).resolve().parents[1] / "web"
HTML = (WEB / "index.html").read_text("utf8").replace("__SKYPILOT_SESSION__", "fixture-session")
# Exercise the two real modules in the actual settings/AI sections, without unrelated tools.
HTML = re.sub(r'<script\b[^>]*\bsrc="/(?!(?:ai-assistant|core-settings)\.mjs")[^"]+"[^>]*></script>', "", HTML)
TASK = "把这条虚构提醒改写成一句待办，保留时间和物品。"
SOURCE = "【合成测试】周五上午十点，把蓝色笔记本放到书架上。"
ANSWER = "周五上午十点把蓝色笔记本放到书架上。"
HOST = "fixture-provider.invalid"
MODEL = "fixture-text"
FAKE = "synthetic-unusable-value"

def run():
    state = {"provider":"none", "rev":1, "hold":False}
    requests, sent, outside, errors, pending, passed = [], [], [], [], [], []

    def reply():
        mode = state["provider"]
        return dict(ok=True, configured=mode!="none", provider=mode,
                    protocol="chat-completions" if mode=="remote" else "",audioUrl="",
                    inferenceUrl="https://"+HOST+"/v1/chat/completions" if mode=="remote" else "",
                    configurationRevision=state["rev"], destination=HOST if mode=="remote" else "",
                    model=MODEL if mode!="none" else "")
    def answer(r):
        r.fulfill(json=dict(ok=True, provider=state["provider"], suggestion=dict(kind="rewrite", text=ANSWER)))
    def route(r):
        req=r.request
        if not req.url.startswith(BASE+"/"):
            outside.append("foreign");r.abort();return
        path=req.url[len(BASE)+1:]
        if path=="":
            r.fulfill(content_type="text/html;charset=utf-8",body=HTML);return
        if path.startswith("api/"):
            requests.append(path)
            assert req.method=="POST" and req.header_value("x-skypilot-session")=="fixture-session"
            if path=="api/ai/status":
                assert req.post_data_json=={};r.fulfill(json=reply());return
            assert req.header_value("x-skypilot-ai-revision")==str(state["rev"])
            if path=="api/ai/configure":
                assert req.post_data_json==dict(baseUrl="https://"+HOST+"/v1",model=MODEL,audioModel="",key=FAKE,protocol="chat-completions")
                state["provider"]="remote";state["rev"]+=1;r.fulfill(json=reply());return
            if path=="api/ai/suggest":
                sent.append(req.post_data_json)
                if state["hold"]: pending.append(r)
                else: answer(r)
                return
            raise AssertionError(path)
        asset=WEB/path
        assert asset.parent==WEB and asset.suffix in {".css",".mjs",".js"} and asset.is_file(),path
        r.fulfill(content_type="text/css" if asset.suffix==".css" else "text/javascript",body=asset.read_bytes())
    def check(name, truth=True):
        assert truth,name
        passed.append(name)

    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,
            args=["--disable-background-networking","--disable-dev-shm-usage","--no-proxy-server"])
        c=b.new_context(service_workers="block",viewport={"width":465,"height":765},locale="zh-CN")
        c.route("**/*",route);p=c.new_page();p.set_default_timeout(4000)
        p.on("pageerror",lambda e: errors.append(str(e)))
        p.goto(BASE+"/",wait_until="networkidle")
        def handoff(origin="localDictation"):
            return p.evaluate("""origin=>!document.dispatchEvent(new CustomEvent('skypilot:ai-draft',{cancelable:true,detail:{text:'合成来源',origin}}))""",origin)
        m=lambda id:p.locator("#ms-"+id)
        a=lambda id:p.locator("#ai-"+id)
        p.locator("[data-open-model-settings]").first.click()
        btn=p.get_by_role("button",name="准备一次合成测试（不发送）",exact=True)
        expect(m("prepare-sample")).to_be_hidden();check("not offered with no provider")
        for id,val in [("base","https://"+HOST),("model",MODEL),("key",FAKE)]:m(id).fill(val)
        m("review").click();expect(m("prepare-sample")).to_be_hidden();m("confirm").click()
        expect(a("status")).to_contain_text(HOST);expect(btn).to_be_enabled()
        expect(m("key")).to_have_value("");expect(m("current")).to_contain_text("不代表密钥")
        check("explicit local config, no inference, no key echo",not sent and FAKE not in p.locator("body").inner_text())

        m("model").fill("unsaved-new-model");expect(btn).to_be_disabled();m("model").fill("");expect(btn).to_be_enabled()
        btn.evaluate("e=>e.click()");expect(a("task")).to_have_value("")
        check("unsaved settings and synthetic programmatic click cannot stage")
        before=list(requests);btn.focus();p.keyboard.press("Enter")
        expect(a("task")).to_have_value(TASK);expect(a("source")).to_have_value(SOURCE)
        expect(a("preview")).to_be_focused();expect(a("review")).to_be_hidden();expect(a("state")).to_contain_text("未发送")
        check("keyboard stages only fixed synthetic sample; no status read or inference",requests==before)
        btn.click();expect(m("note")).to_contain_text("未填入");expect(a("task")).to_have_value(TASK)
        a("preview").click();expect(a("destination")).to_contain_text(HOST);expect(a("destination")).to_contain_text(MODEL)
        expect(a("destination")).to_contain_text("配置版本 2");expect(a("destination")).to_contain_text("可能计费")
        expect(a("destination")).to_contain_text("内置合成测试样例");expect(a("review-source")).to_have_text(SOURCE)
        assert not handoff()
        btn.click();expect(a("review")).to_be_visible();expect(a("review-task")).to_have_text(TASK)
        check("local dictation does not disturb pending review")
        a("cancel").click();expect(a("review")).to_be_hidden();expect(a("source")).to_have_value(SOURCE)
        check("review protected; cancel retains draft; host/model/revision/source/charge shown before send",not sent)
        a("clear").click()
        for field in ["task","source"]:
            a(field).fill("合成占位");assert not handoff();btn.click();expect(m("note")).to_contain_text("未填入");expect(a(field)).to_have_value("合成占位");a("clear").click()
        check("task-only and source-only drafts never overwritten by setup sample or incoming local dictation",not sent)

        btn.click();a("preview").click();expect(a("confirm")).to_be_enabled();state["rev"]+=1;a("confirm").click()
        expect(a("source")).to_have_value("");expect(a("review")).to_be_hidden();expect(a("status")).to_contain_text(HOST)
        before=list(requests);btn.click();expect(a("task")).to_have_value("");expect(m("note")).to_contain_text("未填入")
        check("same host and model with changed revision stops stale review and stale handoff",not sent and before==requests)
        m("refresh").click();expect(btn).to_be_enabled();btn.click();a("preview").click();expect(a("destination")).to_contain_text("配置版本 3")
        a("confirm").evaluate("e=>e.click()");assert not sent
        state["hold"]=True;a("confirm").click();expect(a("state")).to_contain_text("正在等待")
        expect(a("confirm")).to_be_disabled();assert not handoff();btn.click();expect(m("note")).to_contain_text("未填入")
        assert len(pending)==1 and len(sent)==1
        state["hold"]=False;answer(pending.pop());expect(a("output")).to_have_text(ANSWER)
        expect(a("attribution")).to_contain_text("在线服务返回 · Chat Completions · https://"+HOST+"/v1/chat/completions · 模型 "+MODEL)
        check("one trusted confirmation submits exactly shown synthetic fields; pending request protected",sent==[dict(task=TASK,text=SOURCE)])

        # A result alone still owns the panel even if another script blanks DOM fields without an input event.
        for id in ("task","source"):a(id).evaluate("e=>{e.value=''}")
        assert not handoff()
        btn.click();expect(m("note")).to_contain_text("未填入");expect(a("output")).to_have_text(ANSWER)
        expect(a("task")).to_have_value("");a("follow-stage").click();a("follow-task").fill("合成追问")
        btn.click();expect(a("follow-source")).to_have_text(ANSWER);expect(a("follow-task")).to_have_value("合成追问")
        check("result-only state rejects local dictation without discarding its output",len(sent)==1)
        # Remove the completed result through a legitimate main-field edit while
        # preserving the independently staged follow-up and the now-empty main panel.
        a("task").fill("合成编辑");a("task").fill("");expect(a("result")).to_be_hidden()
        expect(a("source")).to_have_value("");assert not handoff()
        expect(a("follow-source")).to_have_text(ANSWER);expect(a("follow-task")).to_have_value("合成追问")
        expect(a("source")).to_have_value("")
        check("follow-up-only panel rejects local dictation without changing its task or source",len(sent)==1)
        a("clear").click();btn.click();a("preview").click()
        state["provider"]="mock";state["rev"]+=1;p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
        expect(a("status")).to_contain_text("本机模拟");expect(a("source")).to_have_value("");expect(a("review")).to_be_hidden()
        btn.click();expect(a("task")).to_have_value("");m("refresh").click();expect(m("prepare-sample")).to_be_hidden()
        check("reconfiguration cancels obsolete draft and mock refuses online sample",len(sent)==1)
        # A normal explicit mock edit remains distinguishable and has no online receipt.
        a("sample").click();a("preview").click();a("confirm").click();expect(a("attribution")).to_contain_text("本机规则演示 · 不是在线模型回复")
        check("mock result clearly identified and not an online test",len(sent)==2)
        for origin,via in [("localDictation","已核对的本机离线转写文字"),("localOcr","已人工核对的本机 OCR 文字")]:
            a("clear").click()
            if origin=="localOcr":a("task").fill("合成核对")  # existing origin may fill just the empty source
            assert handoff(origin)
            if origin=="localDictation":a("task").fill("合成核对")  # unoccupied panel only
            a("preview").click();expect(a("destination")).to_contain_text(via)
        check("local dictation and existing OCR provenance survive AI handoff and review",len(sent)==2)
        check("no foreign requests, unhandled page errors or secret in UI/storage",not outside and not errors and FAKE not in p.locator("body").inner_text() and
              p.evaluate("localStorage.length===0 && sessionStorage.length===0"))
        report=dict(count=len(passed),passed=passed,chromium=b.version,
                    interceptedInferenceSubmissions=len(sent),liveProviderCalls=0,externalRequests=len(outside),pageErrors=len(errors))
        print(json.dumps(report,ensure_ascii=False,indent=2));c.close();b.close()

if __name__=="__main__":run()
