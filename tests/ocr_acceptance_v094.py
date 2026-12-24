#!/usr/bin/env python3
"""Independent OCR boundaries on a sealed SkyPilot build, no real business material.

API, auth, timeout and Stop are tested against Kestrel itself. Positive and
late-result browser outputs are explicitly synthetic fixtures, not OCR accuracy
measurements. No live model, actual screen, hardware, or external network service.
"""
import argparse
import base64
import json
import os
import socket
import time
import threading
from playwright.sync_api import expect, sync_playwright
from ai_acceptance import running
from core_acceptance import JPEG, b64, png
from core_privacy_ui import MARK, fixture_png_note, wait_state

STATUS="/api/ocr/status"
READ="/api/ocr/read"
COUNTS={"api":0,"browser":0}
def ck(group,name,ok):
    if not ok:raise AssertionError(group+": "+name)
    COUNTS[group]+=1


def image(buf=None,mime="image/png",lang="eng"):
    return {"mime":mime,"base64":b64(png() if buf is None else buf),"language":lang}


def stalled(s, stop):
    body=json.dumps(image()).encode()
    with socket.create_connection(("127.0.0.1",s.port),timeout=22) as sock,sock.makefile("rb") as f:
        hdr=(f"POST {READ} HTTP/1.1\r\nHost: 127.0.0.1:{s.port}\r\nOrigin: {s.url}\r\n"
             f"X-SkyPilot-Session: {s.session}\r\nContent-Type: application/json\r\n"
             f"Content-Length: {len(body)+(0 if stop else 32768)}\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n").encode()
        sock.sendall(hdr);line=f.readline()
        ck("api","OCR lease active before upload starts",line.split()[1:2]==[b"100"])
        while f.readline() not in (b"\r\n",b""):pass
        t=time.monotonic()
        s.api(READ,image(),429);ck("api","concurrent OCR refused without waiting",True)
        if stop:
            s.api("/api/stop",{})
            # Body is deliberately incomplete until Stop has invalidated the request.
            try:sock.sendall(body)
            except BrokenPipeError: pass
        # Keep an unfinished JSON body above Kestrel's independent minimum transfer
        # rate so this case exercises the application's own 15-second deadline.
        finished=threading.Event()
        def trickle():
            while not finished.wait(.3):
                try:sock.sendall(b" "*400)
                except OSError:break
        sender=None if stop else threading.Thread(target=trickle,daemon=True)
        if sender:sender.start()
        try:code=f.readline().split()[1:2];elapsed=time.monotonic()-t
        finally:
            finished.set()
            if sender:sender.join(.6)
        ck("api","real service returned cancellation/timeout status 408",code==[b"408"])
        ck("api",f"Stop promptly or bounded approximately 15s timeout: {elapsed:.2f}s",elapsed<4 if stop else 11<=elapsed<=21)
        return round(elapsed,2)


def api_checks(cmd):
    with running(cmd,{}) as s:
        info=s.api(STATUS,{})
        available=info.get("available")
        ck("api","only readiness metadata",set(info)=={"ok","available","languages","reason"} and type(available) is bool)
        supported=("eng","chi_sim","chi_tra")
        langs=info["languages"]
        ck("api","ordered, unique, known language IDs agree with availability",
           isinstance(langs,list) and langs==[x for x in supported if x in langs] and bool(langs)==available)
        ck("api","unavailable isn't reported as an OCR success",info["reason"]=="" if available else bool(info.get("reason")))
        for path,payload in [(STATUS,{}),(READ,image())]:
            for name in ("Origin","X-SkyPilot-Session"):
                s.api(path,payload,403,omit=(name,));ck("api","requires "+name,True)
            for h in ({"Origin":"https://example.invalid"},{"X-SkyPilot-Session":"unrelated-local"},{"Sec-Fetch-Site":"cross-site"},{"Host":"wrong.invalid"}):
                s.api(path,payload,403,headers=h);ck("api","foreign context denied",True)
            for p,method in [(path+"?work=1","POST"),(path,"GET")]:
                s.api(p,payload,403,method=method);ck("api","method/query denied",True)
            s.api(path,b'{}',400,headers={"Content-Type":"text/plain"});ck("api","strict JSON",True)
        for obj in ({"language":"eng"},{"check":True},None):
            s.api(STATUS,obj,400);ck("api","strict status emptiness",True)
        for bad in ({}, {"mime":"image/png","base64":"AAAA"}, {**image(),"filename":"sample.png"},
                    {**image(),"task":"summary"},{**image(),"url":"https://sample.invalid/"},{**image(),"path":"sample.png"},
                    {**image(),"base64":None},{**image(),"base64":"invalid sample encoding"},{**image(),"base64":[]},
                    image(lang="unlisted"),image(lang="eng+chi_sim"),image(mime="image/svg+xml"),image(JPEG,"image/png"),
                    image(png(),"image/jpeg"),image(b"invalid plain bytes"),image(png(2049,2)),image(png(2,2049)),
                    b'{"mime":"image/png","base64":"AAAA","language":"eng","language":"eng"}'):
            out=s.api(READ,bad,400);ck("api","reject no text, provider or external fallback",not {"provider","text","url","base64"}.intersection(out))
        for bad in ({**image(),"base64":b64(b"x"*(1024*1024+1))},{**image(),"base64":"A"*(2*1024*1024)}):
            s.api(READ,bad,(400,413));ck("api","oversize input rejected",True)
        for language in supported:
            if language in langs:
                # Blank synthetic pixels may yield no readable output. Success is a
                # typed local answer; 422 is a bounded recognition failure, not a pass on accuracy.
                obj=s.api(READ,image(lang=language),(200,422))
                ck("api","selected installed language never changes/switches to remote",
                   (obj.get("provider")=="local-ocr" and obj.get("language")==language and
                    isinstance(obj.get("text"),str)) if obj["ok"] else
                   "text" not in obj and "provider" not in obj)
            else:
                for obj in (image(lang=language),image(JPEG,"image/jpeg",language)):
                    out=s.api(READ,obj,503)
                    ck("api","known language missing locally is unavailable, not invalid or silently substituted",
                       not {"text","provider","language","base64"}.intersection(out))
        stop=stalled(s,True);timeout=stalled(s,False)
        s.api(READ,{"language":"eng"},400);ck("api","lease freed after both real cancellations",True)
        ck("api","status not corrupted by cancellations",s.api(STATUS,{})==info)
    return {"trusted_engine_available":available,"real_installed_languages":langs,"stop_seconds":stop,"timeout_seconds":timeout}


GATE=r"""(() => {
 const g=window.ocrEvidence={pause:false,pending:null,count:0,copy:[],payload:null};
 if(navigator.clipboard)Object.defineProperty(navigator.clipboard,'writeText',{value:async t=>g.copy.push(t)});
 const orig=window.fetch.bind(window);window.fetch=(r,o={})=>{
  if(g.pause && new URL(r instanceof Request?r.url:r,location.href).pathname==='/api/ocr/read'){
    // Intentionally ignore AbortSignal: verifies generation protection, not browser behavior.
    g.count++;g.payload=JSON.parse(o.body);return new Promise(ok=>g.pending=t=>{g.pending=null;ok(new Response(JSON.stringify({ok:true,provider:'local-ocr',language:'eng',text:t}),{status:200,headers:{'Content-Type':'application/json'}}))});
  }return orig(r,o);
 };
})()"""


def browser_checks(cmd):
    with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as s,sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=os.getenv("SKYPILOT_CHROMIUM") or None,args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        c=br.new_context(viewport={"width":960,"height":780},locale="zh-CN",service_workers="block");c.add_init_script(GATE)
        records=[];blocked=[];downloads=[];errors=[]
        mode={"available":False,"status":200,"text":"<b>SECRETARY</b>\nSYNTHETIC 123"}
        def guard(route):
            req=route.request
            if not req.url.startswith(s.url+"/"):blocked.append(req.resource_type);route.abort();return
            path=req.url[len(s.url):]
            if req.method!="POST":route.continue_();return
            data=req.post_data_json;records.append((path,data))
            if path in ("/api/ai/suggest","/api/ai/vision","/api/ai/transcribe"):
                blocked.append("unexpected-model-call");route.abort();return
            if path not in (STATUS,READ):route.continue_();return
            assert req.headers.get("origin")==s.url and req.headers.get("x-skypilot-session")==s.session
            if path==STATUS:
                assert data=={}
                obj={"ok":True,"available":mode["available"],"languages":["eng"] if mode["available"] else [],"reason":"" if mode["available"] else "合成本机不可用"};code=200
            else:
                assert set(data)=={"mime","base64","language"}
                code=mode["status"];obj={"ok":True,"provider":"local-ocr","language":"eng","text":mode["text"]} if code==200 else {"ok":False,"error":"synthetic timeout"}
            route.fulfill(status=code,content_type="application/json",body=json.dumps(obj))
        def count(path):return sum(p==path for p,_ in records)
        c.route("**/*",guard);p=c.new_page();p.set_default_timeout(6000);p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename))
        cv=lambda k:p.locator("#cv-"+k);q=lambda k:cv("ocr-"+k)
        def select(data):
            cv("file").set_input_files({"name":"private-fixture-selected.png","mimeType":"image/png","buffer":data});expect(cv("image")).to_be_visible()
        with c:
            p.goto(s.url+"/",wait_until="networkidle")
            p.locator("#core-vision-wrap > summary").click();select(fixture_png_note());cv("ocr").locator("summary").click()
            ck("browser","page, image choice and opening pane never check OCR or send image",count(STATUS)==count(READ)==0)
            p.locator("#ai-source").fill(MARK)
            q("status").click();expect(q("review")).to_be_hidden()
            ck("browser","no fallback when OCR unavailable",count(STATUS)==1 and count(READ)==0 and not blocked)
            mode["available"]=True;q("status").click();expect(q("review")).to_be_visible()
            ck("browser","even a sole installed language requires an explicit choice",
               q("language").input_value()=="" and q("language").locator("option").evaluate_all("(a)=>a.map(x=>x.value)")==["","eng"] and q("read").is_disabled())
            q("language").select_option("eng")
            ck("browser","selected eng and visible label agree before reading",q("language").input_value()=="eng" and "英语" in q("read").inner_text())
            expected=cv("image").get_attribute("src").split(",",1)[1]
            ck("browser","private input metadata not present in normalized preview",MARK.encode() not in base64.b64decode(expected,validate=True))
            q("read").evaluate("el=>el.click()");ck("browser","scripted submit not treated as approval",count(READ)==0)
            q("read").click();expect(q("output")).to_have_text(mode["text"])
            ck("browser","exact preview bytes/one selected image/zero unrelated fields",[d for path,d in records if path==READ]==[{"mime":"image/png","base64":expected,"language":"eng"}])
            ck("browser","OCR output inert, attributed, check-first handoff",q("output").locator("*").count()==0 and "本机 OCR" in q("source").inner_text() and q("copy").is_disabled() and q("draft").is_disabled())
            q("checked").check();q("draft").click();expect(p.locator("#ai-source")).to_have_value(MARK)
            ck("browser","preexisting AI source not overwritten",not blocked and count('/api/ai/suggest')==0)
            p.locator("#ai-clear").click();q("draft").click();expect(p.locator("#ai-source")).to_have_value(mode["text"])
            ck("browser","deliberate text handoff still never auto-sends",not blocked and p.evaluate("ocrEvidence.copy.length===0"))
            # Source A is outstanding; choose B, then send a fake late result referring to A.
            p.evaluate("ocrEvidence.pause=true");q("read").click();wait_state(p,"typeof ocrEvidence.pending==='function'")
            ck("browser","pending request referred only to old image",p.evaluate("ocrEvidence.payload.base64")==expected)
            select(png(w=8,h=4,rgb=(72,13,50)));expect(cv("meta")).to_contain_text("8 × 4");expect(q("review")).to_be_hidden()
            p.evaluate("ocrEvidence.pending('STALE OCR FROM OLD IMAGE');ocrEvidence.pause=false")
            p.evaluate("new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)))")
            expect(q("result")).to_be_hidden()
            ck("browser","obsolete source cannot refill output or clear chosen new preview",q("output").text_content()=="" and cv("image").get_attribute("src").split(",")[1]!=expected)
            mode["status"]=408;q("status").click();q("language").select_option("eng");q("read").click();expect(q("result")).to_be_hidden()
            wait_state(p,"document.querySelector('#cv-ocr-read').disabled===false")
            ck("browser","local timeout does not trigger model failover or retry",count(READ)==2 and not blocked)
            mode["status"]=200
            p.evaluate("ocrEvidence.pause=true");q("read").click();wait_state(p,"typeof ocrEvidence.pending==='function'")
            p.locator("#stop").click();p.evaluate("ocrEvidence.pending('STALE AFTER STOP');ocrEvidence.pause=false")
            p.evaluate("new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)))");expect(q("result")).to_be_hidden()
            ck("browser","Stop discards late OCR, never causes real infer/copy/download",q("output").text_content()=="" and not downloads and not blocked and not errors and p.evaluate("ocrEvidence.copy.length===0"))
        br.close()


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("command",nargs="+");args=a.parse_args()
    evidence=api_checks(args.command);browser_checks(args.command)
    print("PASS independent OCR",COUNTS,evidence,"(positive browser output is fabricated; no remote model calls)")
