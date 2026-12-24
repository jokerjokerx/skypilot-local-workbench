#!/usr/bin/env python3
"""Independent API + Chromium acceptance of the explicit bounded local editor handoff.

Pass an actual packed Linux executable. Never pass --desktop, never start Mousepad.
Default-off black box uses only disposable HOME. Positive browser cases intercept
the four native routes with a deterministic in-memory fixture; no file is actually
created in that fixture, and a simulated accepted dispatch is not a visible window.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import tempfile
import time
from playwright.sync_api import expect, sync_playwright
from ai_acceptance import running

BASE="/api/desktop/draft/"
DEST="Mousepad · ~/SkyPilot-Drafts/（新建 .txt）"
VALID_ID="0123456789abcdef0123456789abcdef"
EXACT="合成便签 🧪\n<b>合成说明</b>"
COUNTS={"api":0,"browser":0}


def check(area,label,val):
    if not val: raise AssertionError(area+": "+label)
    COUNTS[area]+=1


def off_api(cmd):
    with tempfile.TemporaryDirectory(prefix="skypilot-native-off-fixture-") as d:
        home=Path(d);sentinel=home/"synthetic-original.txt";sentinel.write_bytes(b"unselected")
        env={k:d for k in ("HOME","XDG_DATA_HOME","XDG_CONFIG_HOME","DOTNET_CLI_HOME","TMPDIR")}
        with running(cmd,env) as s:
            status=s.api(BASE+"status",{})
            check("api","headless interface never enables launcher",status.get("available") is False and status.get("destination")==DEST and bool(status.get("reason")))
            for route,valid in (("status",{}),("prepare",{"text":"合成"}),("commit",{"reviewId":VALID_ID}),("cancel",{"reviewId":VALID_ID})):
                path=BASE+route
                for missing in ("Origin","X-SkyPilot-Session"):
                    s.api(path,valid,403,omit=(missing,));check("api",route+" lacks guard",True)
                for h in ({"Origin":"https://example.invalid"},{"X-SkyPilot-Session":"wrong-local-session"},{"Sec-Fetch-Site":"cross-site"}):
                    s.api(path,valid,403,headers=h);check("api",route+" rejects foreign context",True)
                s.api(path,None,403,method="GET");s.api(path+"?test=1",valid,403);check("api","method and query denied",True)
                for key in ("path","program","args","filename","overwrite"):
                    s.api(path,{**valid,key:"synthetic-unsupported"},400);check("api","no "+key+" input",True)
            def reject(route,data,code):
                body=s.api(BASE+route,data,code)
                check("api","no file/dispatch/window on refusal",body.get("fileCreated") is False and body.get("dispatchRequested") is False and body.get("windowVerified") is False)
            for bad in (None,"", " \t\n","x"*8001,"a\u202eb","a\u0000b",42,["x"]):
                reject("prepare",{"text":bad},400)
            reject("prepare", b'{"text":"first","text":"second"}',400)
            for good in (EXACT,"🧪"*4000,"123\r\n\t",):
                reject("prepare",{"text":good},503)
            for action in ("commit","cancel"):
                for bad in ("",VALID_ID.upper(),0,VALID_ID+"0",None):
                    reject(action,{"reviewId":bad},400)
                for _ in range(2): reject(action,{"reviewId":VALID_ID},409)
            # Kestrel emits a 100-continue only once the handler starts reading the body.
            # Thus Stop is intentionally AFTER the prepare's epoch snapshot and BEFORE
            # its harmless short text arrives. No timing sleeps or real editor/file.
            body=b'{"text":"manufactured old draft"}'
            with socket.create_connection(("127.0.0.1",s.port),timeout=4) as sock, sock.makefile("rb") as stream:
                handshake=(f"POST {BASE}prepare HTTP/1.1\r\nHost: 127.0.0.1:{s.port}\r\nOrigin: {s.url}\r\n"
                           f"X-SkyPilot-Session: {s.session}\r\nContent-Type: application/json\r\n"
                           f"Content-Length: {len(body)}\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n").encode()
                sock.sendall(handshake)
                check("api","handler is already reading pending prepare",stream.readline().split()[1:2]==[b"100"])
                while True:
                    line=stream.readline()
                    if line in (b"\r\n",b""): break
                s.api("/api/stop",{});sock.sendall(body)
                check("api","Stop invalidates earlier prepare, even before normal off-mode validation",stream.readline().split()[1:2]==[b"409"])
            reject("commit",{"reviewId":VALID_ID},409)
            check("api","no fixed draft folder created in disposable HOME and sentinel intact",not (home/"SkyPilot-Drafts").exists() and sentinel.read_bytes()==b"unselected")
        check("api","no persisted TXT beside synthetic original",list(home.rglob("*.txt"))==[sentinel])


def browser_ui(cmd):
    with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as s,sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        c=browser.new_context(locale="zh-CN",service_workers="block",viewport={"width":940,"height":750})
        calls=[];errors=[];external=[];downloads=[];held={};live={};serial=0
        mode={"hold_prepare":False,"hold_commit":False,"outcome":"success","stop_count":0}
        # No filesystem primitives in this fake; record consent/receipt ordering only.
        def respond(route,status,obj):
            route.fulfill(status=status,content_type="application/json",body=json.dumps(obj,ensure_ascii=False))
        def guard(route):
            nonlocal serial
            req=route.request
            if not req.url.startswith(s.url+"/"):external.append(req.resource_type);route.abort();return
            path=req.url[len(s.url):]
            if path=="/api/stop":live.clear();mode["stop_count"]+=1
            if not path.startswith(BASE):route.continue_();return
            action=path[len(BASE):];body=req.post_data_json
            assert req.method=="POST" and req.headers.get("x-skypilot-session")==s.session and req.headers.get("origin")==s.url
            calls.append((action,body))
            if action=="status":
                assert body=={};respond(route,200,{"ok":True,"available":True,"destination":DEST,"reason":""})
            elif action=="prepare":
                assert set(body)=={"text"};serial+=1;key=format(serial,"032x");live[key]=body["text"]
                obj={"ok":True,"reviewId":key,"expiresInSeconds":60,"destination":DEST}
                if mode.pop("hold_prepare",False):held["prepare"]=(route,200,obj)
                else:respond(route,200,obj)
            elif action=="cancel":
                assert set(body)=={"reviewId"};live.pop(body["reviewId"],None);respond(route,200,{"ok":True,"cancelled":True})
            elif action=="commit":
                assert set(body)=={"reviewId"} and body["reviewId"] in live
                live.pop(body["reviewId"]);outcome=mode["outcome"]
                obj={"ok":outcome=="success","fileCreated":outcome!="none","dispatchRequested":outcome=="success","windowVerified":False,"destination":DEST}
                code=200 if obj["ok"] else 503
                if not obj["ok"]:
                    obj.update(error="合成测试回执",code="created_not_dispatched" if outcome=="created" else "create_failed")
                if obj["fileCreated"]:obj["basename"]="Draft-"+format(serial,"032x")+".txt"
                if outcome=="bad_success":
                    code=200;obj.update(ok=True,dispatchRequested=True,fileCreated=True,windowVerified=True,basename="untrusted-name.csv")
                if mode.pop("hold_commit",False):held["commit"]=(route,code,obj)
                else:respond(route,code,obj)
            else:raise AssertionError("unexpected native endpoint "+action)
        def wait(p,test,message):
            end=time.monotonic()+6
            while not test() and time.monotonic()<end:p.wait_for_timeout(35)
            check("browser",message,test())
        c.route("**/*",guard)
        p=c.new_page();p.set_default_timeout(6000);p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename))
        q=lambda n:p.locator("#native-draft-"+n)
        a=lambda n:p.locator("#ai-"+n)
        count=lambda action:sum(k==action for k,_ in calls)
        def result(text):
            a("task").fill("dedupe");a("source").fill(text);a("preview").click();a("confirm").click()
            expect(a("output")).to_have_text(text)
        def review(text):
            q("start").click();expect(q("review")).to_be_visible();expect(q("confirm")).to_be_enabled()
            check("browser","preview equals original text by codepoint and has no live child markup",q("text").text_content()==text and q("text").locator("*").count()==0)
            expect(q("destination")).to_have_text(DEST)
        with c:
            p.goto(s.url+"/",wait_until="networkidle")
            result(EXACT);check("browser","merely producing a model result has no native API calls",not calls)
            q("panel").locator("summary").click();expect(q("start")).to_be_enabled()
            check("browser","no automatic prepare/create on result",count("prepare")==count("commit")==0)
            q("start").evaluate("b=>b.click()");check("browser","untrusted open cannot prepare",count("prepare")==0)
            review(EXACT);q("confirm").evaluate("b=>b.click()")
            check("browser","untrusted confirm cannot create",count("commit")==0 and calls[-1]==("prepare",{"text":EXACT}))
            q("cancel").click();wait(p,lambda:count("cancel")==1,"cancel released prepared id")
            check("browser","cancel no commit",not live and count("commit")==0)
            review(EXACT)
            p.evaluate("window.dispatchEvent(new Event('blur'))")
            wait(p,lambda:count("cancel")==2,"blur revoked ready preview");expect(q("review")).to_be_hidden()
            check("browser","leaving did not commit",count("commit")==0)
            mode["hold_prepare"]=True;q("start").click();wait(p,lambda:"prepare" in held,"prepare suspended by fixture")
            p.locator("#stop").click();expect(q("review")).to_be_hidden()
            respond(*held.pop("prepare"))
            wait(p,lambda:count("cancel")==3,"late prepare explicitly discarded after Stop")
            check("browser","Stop did not issue commit",count("commit")==0 and mode["stop_count"]>=1)
            result(EXACT+" 2");review(EXACT+" 2");q("confirm").click(click_count=2,delay=10)
            expect(q("log").locator("li").first).to_contain_text("没有验证窗口");expect(q("start")).to_be_disabled()
            check("browser","receipt is kept outside obsolete AI result",q("log").locator("li").count()==1 and a("result").locator("#native-draft-log").count()==0)
            check("browser","double confirmation creates only one simulated dispatch",count("commit")==1 and calls[-1][0]=="commit" and set(calls[-1][1])=={"reviewId"})
            result(EXACT+" 3");mode["outcome"]="created";review(EXACT+" 3");q("confirm").click()
            expect(q("log").locator("li").first).to_contain_text("未能向编辑器发出");expect(q("start")).to_be_disabled()
            check("browser","copy-only failure doesn't claim editor opened",count("commit")==2 and "已打开窗口" not in q("log").inner_text())
            mode["outcome"]="success";result(EXACT+" 4");review(EXACT+" 4");mode["hold_commit"]=True;q("confirm").click()
            wait(p,lambda:"commit" in held,"commit response suspended")
            p.locator("#stop").click();expect(q("review")).to_be_hidden();respond(*held.pop("commit"))
            expect(q("log").locator("li").first).to_contain_text("没有验证窗口");expect(a("result")).to_be_hidden()
            check("browser","late response updated only its own durable receipt",q("log").locator("li").count()==3 and q("receipts").is_visible())
            q("log").locator("li").first.get_by_role("button",name="收起此回执").click()
            check("browser","dismissal is not a second operation",q("log").locator("li").count()==2 and count("commit")==3)
            check("browser","late commit result cannot re-arm or appear as a new success",count("commit")==3 and not q("review").is_visible() and "已创建一个新的 TXT" not in q("note").inner_text())
            # A contradictory success is not knowledge of a real window or a safe retry.
            result(EXACT+" 5");review(EXACT+" 5");mode["outcome"]="bad_success";q("confirm").click()
            expect(q("log").locator("li").first).to_contain_text("无法确认");expect(q("start")).to_be_disabled()
            check("browser","contradictory reported window remains uncertain; no untrusted filename shown",
                  "untrusted-name" not in q("log").inner_text() and count("commit")==4)
            # A definite no-file failure permits a fresh human review; never auto-commit.
            result(EXACT+" 6");review(EXACT+" 6");mode["outcome"]="none";q("confirm").click()
            expect(q("log").locator("li").first).to_contain_text("没有创建副本");expect(q("start")).to_be_enabled()
            prior=count("commit");review(EXACT+" 6")
            check("browser","definite no-file failure requires a new review before retry",count("commit")==prior)
            q("cancel").click()
            check("browser","only in-memory stub handoff; no external, browser errors or downloads",not errors and not external and not downloads)
        browser.close()


def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("command",nargs="+");args=a.parse_args()
    off_api(args.command);browser_ui(args.command)
    print("PASS native handoff:",COUNTS,"(actual headless backend; positive dispatch receipts via loopback browser fixture only).")


if __name__=="__main__":main()
