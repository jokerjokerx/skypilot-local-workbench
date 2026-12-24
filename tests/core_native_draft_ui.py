"""Production markup/modules under Chromium; all transport is intercepted synthetic loopback.
Run: SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/core_native_draft_ui.py
Does not write any draft, start an editor, use a provider or verify an OS window.
"""
import asyncio
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "http://127.0.0.1:49482/"
TOKEN = "synthetic-local-nonce"
DEST = "Mousepad · ~/SkyPilot-Drafts/（新建 .txt）"
TEXT = '  合成交班记录：周五确认\n\t<svg onload="fixture()">不是标签</svg> 📝  \n'
SCRIPTS = {"ai-assistant.mjs", "local-file-label.mjs", "provider-route.mjs", "quote-locator.mjs", "core-native-draft.mjs"}
PAGE = re.sub(r'<script\b[^>]*\bsrc="/([^"]+)"[^>]*></script>',
              lambda m: m[0] if m[1] in SCRIPTS else "",
              (WEB / "index.html").read_text()).replace("__SKYPILOT_SESSION__", TOKEN)


async def main():
    checks, failures, exceptions, unexpected = [], [], [], []
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path=os.environ.get("SKYPILOT_CHROMIUM") or None,
                                    args=["--disable-background-networking", "--no-proxy-server"])
        async def fixture(availability=True, status_dest=DEST):
            c = await b.new_context(service_workers="block", permissions=[])
            p = await c.new_page()
            p.set_default_timeout(5000)
            f = dict(available=availability, status_dest=status_dest, prep_dest=DEST,
                     commit="ok", basename="Draft-"+"a"*32+".txt", seq=0, requests=[], prepares=[], commits=[], cancels=[],
                     gate=None, commitgate=None, prepare_sig=asyncio.Event(), commit_sig=asyncio.Event())
            async def route(r):
                req = r.request
                if not req.url.startswith(BASE):
                    unexpected.append(req.url); await r.abort(); return
                path = urlsplit(req.url).path.lstrip("/")
                if req.method == "GET" and not path:
                    await r.fulfill(content_type="text/html; charset=utf-8", body=PAGE); return
                if req.method == "GET" and (path in SCRIPTS or path in {v.name for v in WEB.glob("*.css")}):
                    await r.fulfill(content_type="text/javascript" if path in SCRIPTS else "text/css",
                                    body=(WEB / path).read_text()); return
                if req.method != "POST" or not path.startswith("api/"):
                    unexpected.append((req.method, path)); await r.abort(); return
                j = req.post_data_json
                h = await req.all_headers()
                if h.get("x-skypilot-session") != TOKEN or h.get("content-type") != "application/json" or h.get("cookie"):
                    failures.append("nonlocal headers")
                code = 200
                if path == "api/ai/status":
                    data = dict(ok=True, provider="mock", model="synthetic", configured=True, destination='', protocol='',inferenceUrl='',audioUrl='',configurationRevision=1)
                elif path == "api/ai/suggest":
                    data = dict(ok=True, provider="mock", suggestion=dict(kind="summary", text=TEXT))
                elif path.startswith("api/desktop/draft/"):
                    op = path.rsplit("/", 1)[1]; f["requests"].append((op, j))
                    if h.get("origin") != BASE.rstrip("/"):
                        failures.append("missing native-draft same origin")
                    if op == "status":
                        if j != {}: failures.append("status included unexpected fields")
                        data = dict(ok=True, available=f["available"], destination=f["status_dest"], reason="")
                    elif op == "prepare" and set(j) == {"text"}:
                        f["seq"] += 1
                        review_id = f"{f['seq']:032x}"; f["prepares"].append(j["text"]); f["prepare_sig"].set()
                        if f["gate"]: await f["gate"].wait()
                        data = dict(ok=True, reviewId=review_id, destination=f["prep_dest"], expiresInSeconds=60)
                    elif op == "commit" and set(j) == {"reviewId"}:
                        f["commits"].append(j["reviewId"]); f["commit_sig"].set()
                        if f["commitgate"]: await f["commitgate"].wait()
                        if f["commit"] == "disconnect":
                            await r.abort(); return
                        if f["commit"] == "malformed":
                            data = dict(ok=True, fileCreated=True, windowVerified=True)
                        else:
                            ok = f["commit"] == "ok"; code = 200 if ok else 409 if f["commit"]=="spent" else 503
                            data = dict(ok=ok, fileCreated=ok or f["commit"] == "created",
                                        dispatchRequested=ok, windowVerified=False, destination=DEST,
                                        code={"created":"created_not_dispatched","failed":"destination_unavailable","spent":"review_invalid"}.get(f["commit"],""),
                                        basename=f["basename"])
                    elif op == "cancel" and set(j) == {"reviewId"}:
                        f["cancels"].append(j["reviewId"]);data = dict(ok=True, cancelled=True)
                    else:
                        failures.append("extra unit/field"); code=400; data=dict(ok=False)
                else:
                    unexpected.append((req.method, path)); await r.abort(); return
                await r.fulfill(status=code, content_type="application/json", body=json.dumps(data))
            await c.route("**/*", route)
            p.on("pageerror", lambda e:exceptions.append(str(e)))
            await p.goto(BASE)
            await expect(p.locator("#ai-status")).to_contain_text("本机模拟")
            return c, p, f

        async def synthetic_result(p, text=TEXT):
            await p.evaluate("""s => {document.getElementById('ai-result').hidden=false;
                document.getElementById('ai-output').textContent=s; }""",text)
        async def until(pred):
            for _ in range(200):
                if pred(): return
                await asyncio.sleep(.01)
            assert pred(), "expected event did not arrive"
        for enabled, dest in [(False, DEST),(True, "other editor")]:
            c,p,f=await fixture(enabled,dest)
            await synthetic_result(p)
            assert f["requests"]==[]
            await p.locator("#native-draft-panel > summary").click()
            await until(lambda:len(f["requests"])==1)
            await expect(p.locator("#native-draft-start")).to_be_disabled()
            await p.locator("#native-draft-start").evaluate("e=>e.click()")
            assert not f["prepares"] and not f["commits"]
            await c.close()
        checks.append("headless/opt-out or unexpected editor/destination: unavailable, no prepare or commit")

        c,p,f=await fixture()
        el=lambda k:p.locator("#native-draft-"+k)
        last=lambda:p.locator("#native-draft-log li").first.locator("span")
        async def begin():
            if not await p.locator("#native-draft-panel").evaluate("e=>e.open"):
                await p.locator("#native-draft-panel > summary").click()
            await el("start").click()
            await expect(el("confirm")).to_be_enabled()
        await p.locator("#ai-task").fill("列出合成交班待办")
        await p.locator("#ai-source").fill("合成样例，非真实业务")
        await p.locator("#ai-preview").click()
        await p.locator("#ai-confirm").click()
        await expect(p.locator("#ai-output")).to_have_text(TEXT)
        assert f["requests"]==[]
        await p.locator("#native-draft-panel > summary").click()
        await expect(el("start")).to_be_enabled()
        await expect(p.locator("#ai-download")).to_be_enabled()
        assert f["prepares"]==[] and f["commits"]==[]
        await el("start").evaluate("e=>e.click()")
        assert not f["prepares"]
        await begin()
        assert await el("text").text_content()==TEXT and await el("text").locator("*").count()==0
        await expect(el("destination")).to_have_text(DEST)
        assert f["prepares"]==[TEXT] and not f["commits"]
        await el("confirm").evaluate("e=>e.click()")
        assert not f["commits"]
        await el("cancel").click()
        await until(lambda:len(f["cancels"])==1)
        await expect(el("review")).to_be_hidden()
        assert await el("text").text_content()=="" and not f["commits"]
        checks.append("actual AI panel's synthetic response, exact Unicode/whitespace/literal markup, independent download, trusted two-step flow and cancel")
        await begin()
        await el("confirm").click()
        await expect(last()).to_contain_text("没有验证窗口"); assert "Draft-"+"a"*32+".txt" in await last().text_content()
        assert len(f["commits"])==1 and f["commits"]==[f'{2:032x}']
        await expect(el("start")).to_be_disabled()
        await el("confirm").evaluate("e=>e.click()")
        assert len(f["commits"])==1
        checks.append("only one commit after distinct user confirmation; receipt expressly does not verify window")
        for i, (mode, receipt) in enumerate([("created","副本已创建并保留"),("failed","没有创建副本"),
                                             ("disconnect","不要重复提交"),("malformed","不要重复提交"),("spent","不要重复提交")]):
            f["commit"]=mode;f["basename"]="../../not-allowed.txt"
            await synthetic_result(p, "new synthetic result "+str(i))
            await begin();await el("confirm").click()
            await expect(last()).to_contain_text(receipt)
            assert "not-allowed" not in await last().text_content()
            if mode=="failed": await expect(el("start")).to_be_enabled()
            else: await expect(el("start")).to_be_disabled()
            assert len(f["commits"])==i+2
        checks.append("created-but-dispatch-failed, definite no-write, uncertain/network loss and malformed receipts; no retries")
        f["commit"]="ok"
        for index, close in enumerate(["output","edit","hide","blur","escape","provider","pagehide","stop"]):
            await synthetic_result(p, "pending "+str(index))
            await begin()
            n=len(f["cancels"])
            if close=="output": await synthetic_result(p,"replaced")
            elif close=="edit":await p.locator("#ai-source").fill("different")
            elif close=="hide":await p.locator("#ai-result").evaluate("e=>e.hidden=true")
            elif close=="blur":await p.evaluate("window.dispatchEvent(new Event('blur'))")
            elif close=="escape":await el("confirm").press("Escape")
            elif close=="provider":await p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
            elif close=="pagehide":await p.evaluate("window.dispatchEvent(new Event('pagehide'))")
            else:await p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
            await until(lambda:len(f["cancels"])==n+1)
            await expect(el("review")).to_be_hidden()
            assert await el("text").text_content()=="" and len(f["commits"])==6
        checks.append("pending id cancelled on replaced output, task edit, panel collapse, window blur, Escape, provider change, pagehide, global Stop")
        await synthetic_result(p,"valid"); f["gate"]=asyncio.Event(); f["prepare_sig"]=asyncio.Event()
        await el("start").click()
        await asyncio.wait_for(f["prepare_sig"].wait(),3)
        n=len(f["cancels"])
        await el("cancel").click();f["gate"].set()
        await until(lambda:len(f["cancels"])==n+1)
        await expect(el("review")).to_be_hidden()
        assert len(f["commits"])==6
        f["gate"]=None
        checks.append("cancel during in-flight prepare: returned id revoked, review stays closed")
        f["prep_dest"]="another place"
        n=len(f["cancels"]);await el("start").click();await until(lambda:len(f["cancels"])==n+1)
        await expect(el("review")).to_be_hidden();f["prep_dest"]=DEST
        checks.append("prepare response destination mismatch: no confirmation, returned id cancelled")
        n=len(f["prepares"])
        for s in ["A"*8001,"A\u202eX","A\x00X","   "]:
            await synthetic_result(p,s);await el("start").click()
            await expect(el("note")).to_contain_text("不会自动改写或截断")
            assert len(f["prepares"])==n
        await synthetic_result(p,"😀"*4000)
        await begin();assert f["prepares"][-1]=="😀"*4000
        await p.clock.install()
        await el("cancel").click()
        await begin();n=len(f["cancels"])
        await p.clock.fast_forward(60500)
        await expect(el("review")).to_be_hidden()
        await until(lambda:len(f["cancels"])==n+1)
        checks.append("strict UTF-16 boundary and forbidden controls; expiry revokes pending id without commit")
        await synthetic_result(p,"late commit sample")
        await begin();f["commitgate"]=asyncio.Event();f["commit_sig"]=asyncio.Event()
        await el("confirm").click();await asyncio.wait_for(f["commit_sig"].wait(),3)
        await p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
        await expect(last()).to_contain_text("不要重复提交")
        await expect(p.locator("#native-draft-receipts")).to_be_visible()
        f["commitgate"].set()
        await expect(last()).to_contain_text("没有验证窗口")
        await expect(el("note")).to_be_empty()
        n=await p.locator("#native-draft-log li").count()
        await p.locator("#native-draft-log li").first.get_by_role("button",name="收起此回执").click()
        assert await p.locator("#native-draft-log li").count()==n-1
        assert len(f["commits"])==7 and not unexpected and not exceptions and not failures,(failures,unexpected,exceptions)
        assert await p.evaluate("localStorage.length===0 && sessionStorage.length===0 && document.cookie===''")
        checks.append("Stop while committed never retries, deletes files, or resurrects old result; no storage/external calls/errors")
        version=b.version;await c.close();await b.close()
    print(json.dumps(dict(browser=version,checks=checks,passed=len(checks),external=unexpected,pageErrors=exceptions,
                          nativeEditor="not invoked; transport simulated"),ensure_ascii=False,indent=2))


if __name__ == "__main__": asyncio.run(main())
