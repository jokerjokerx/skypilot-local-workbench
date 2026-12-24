#!/usr/bin/env python3
"""Real packaged SkyPilot + two Chromium tabs, loopback only; no actual providers, sound or credentials.

A pre-dispatch disconnect injects a real version race without ever allowing a live
remote model call. Synthetic speech only checks UI/local voice selection, not
physical sound, OS audio, voice quality, or remote model compatibility.
"""
import argparse
import json
import os
from playwright.sync_api import expect, sync_playwright
from ai_acceptance import running, KEY
from session_revision_acceptance import CHAT, CONFIG, DISCONNECT, REMOTE, REV, rev, snapshot

FAKE_VOICE=r"""
(() => {
 const evidence=window.sessionEvidence={plays:[],messages:[],copies:[],foreign:[],
 local:{voiceURI:'synthetic-local',lang:'zh-CN',name:'Fixture local',localService:true},
 remote:{voiceURI:'synthetic-remote',lang:'zh-CN',name:'Fixture remote',localService:false}};
 class Synthetic extends EventTarget {
  speaking=false; pending=false; voices=[evidence.remote];
  getVoices(){return this.voices}
  speak(u){this.speaking=true;evidence.plays.push({text:u.text,uri:u.voice?.voiceURI});u.onstart?.()}
  cancel(){this.speaking=false}
 }
 class U { constructor(text){this.text=text} }
 Object.defineProperty(window,'SpeechSynthesisUtterance',{value:U});
 const syn=evidence.synth=new Synthetic();
 Object.defineProperty(window,'speechSynthesis',{value:syn});
 const native=BroadcastChannel.prototype.postMessage;
 BroadcastChannel.prototype.postMessage=function(payload){evidence.messages.push([this.name,payload]);return native.call(this,payload)};
 if(navigator.clipboard)Object.defineProperty(navigator.clipboard,'writeText',{value:async s=>evidence.copies.push(s)});
})()
"""
N=0


def check(label,yes):
    global N
    if not yes: raise AssertionError(label)
    N+=1


def run(cmd):
    global N
    N=0
    with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as s, sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ.get("SKYPILOT_CHROMIUM") or None,args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        c=b.new_context(viewport={"width":900,"height":700},locale="zh-CN",service_workers="block");c.add_init_script(FAKE_VOICE)
        blocked=[];records=[];errors=[];downloads=[];race=[];race_context={"pending":False}
        def guard(route):
            req=route.request
            if not req.url.startswith(s.url+"/"):
                blocked.append(req.resource_type);route.abort();return
            path=req.url[len(s.url):];h=req.headers
            if req.method=="POST":
                data=req.post_data_json
                records.append((path,h.get(REV.lower()),data))
                if path in (CHAT,"/api/ai/vision","/api/ai/transcribe"):
                    if path==CHAT and race_context["pending"]:
                        # Force exact ordering AFTER client's last status, BEFORE server inference.
                        race_context["pending"]=False;current=snapshot(s,"remote")
                        old=h.get(REV.lower())
                        assert old==str(current),"client submitted unreviewed/non-current revision"
                        off=s.api(DISCONNECT,{},headers=rev(current))
                        assert off["provider"]=="none"
                        race.append(old)
                    else:
                        blocked.append("unexpected-inference");route.abort();return
            route.continue_()
        c.route("**/*",guard)
        def new():
            p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda e:downloads.append(e.suggested_filename))
            p.set_default_timeout(7000);p.goto(s.url+"/",wait_until="networkidle");return p
        def elm(p,k): return p.locator("#"+k)
        def open_settings(p): p.locator('[data-open-model-settings]').first.click();expect(elm(p,"ms-review")).to_be_enabled()
        def fill_settings(p,key):
            for k,value in (("base",REMOTE["baseUrl"]),("model",REMOTE["model"]),("audio",REMOTE["audioModel"]),("key",key)):
                elm(p,"ms-"+k).fill(value)
        def hide_secret(p):
            check("no synthetic credential in page text or URL",KEY not in p.locator("body").inner_text() and KEY not in p.url)
            check("no key in serialized DOM / public status / html attributes",KEY not in p.content())
            state=p.evaluate("""async()=>({ls:{...localStorage},ss:{...sessionStorage},cookies:document.cookie,dbs:(await indexedDB.databases()).map(d=>d.name),caches:await caches.keys(),bc:sessionEvidence.messages,copies:sessionEvidence.copies})""")
            check("no key in browser stores or broadcast/clipboard",KEY not in json.dumps(state) and not state['copies'] and not state['dbs'] and not state['caches'])
        def count(path):return sum(p==path for p,_,_ in records)
        with c:
            a=new();z=new()
            open_settings(a);open_settings(z)
            expect(elm(z,"ms-key")).to_have_attribute("type","password");expect(elm(z,"ms-key")).to_have_attribute("autocomplete","off")
            fill_settings(z,"");elm(z,"ms-review").click();expect(elm(z,"ms-preview")).to_be_hidden()
            check("empty key never configured",count(CONFIG)==0)
            fill_settings(z,KEY);elm(z,"ms-review").click();expect(elm(z,"ms-preview")).to_be_visible()
            expect(elm(z,"ms-chat-destination")).to_have_text(REMOTE["baseUrl"]+"/chat/completions")
            hide_secret(z)
            # Collapsing is distinct from “back to edit”: explicitly closing this wizard
            # must not leave a masked credential/reusable approval in the hidden panel.
            elm(z,"model-settings").locator("summary").click()
            expect(elm(z,"ms-key")).to_have_value("")
            open_settings(z);expect(elm(z,"ms-preview")).to_be_hidden();expect(elm(z,"ms-confirm")).to_be_disabled()
            check("close/reopen erased unsaved key, invalidated approval, and did not write settings",count(CONFIG)==0)
            fill_settings(z,KEY);elm(z,"ms-review").click();expect(elm(z,"ms-preview")).to_be_visible()
            check("preview only; no config or provider call",count(CONFIG)==count(CHAT)==0)
            # A has unsaved sensitive settings and a pending mock-text review.
            fill_settings(a,KEY);elm(a,"ai-task").fill("summary");elm(a,"ai-source").fill("合成跨标签记录");elm(a,"ai-preview").click()
            expect(elm(a,"ai-confirm")).to_be_visible();initial=snapshot(s,"mock")
            elm(z,"ms-confirm").click();expect(elm(z,"ms-key")).to_have_value("");expect(elm(z,"ms-current")).to_contain_text("已配置在线模型")
            expect(elm(a,"ai-confirm")).to_be_hidden();expect(elm(a,"ms-key")).to_have_value("")
            check("configuration goes only to loopback once with exact key/body/review version",
                  [(h,d) for p,h,d in records if p==CONFIG]==[(str(initial),{**REMOTE,'protocol':'chat-completions'})])
            check("cross-tab reset no model calls",count(CHAT)==0 and not blocked)
            hide_secret(a);hide_secret(z)
            check("credentials nowhere except the one intended configure POST",all(KEY not in json.dumps(d) for path,_,d in records if path!=CONFIG))

            # New review reflects remote mode, but the newly disconnected backend refuses submission.
            elm(a,"ai-task").fill("summary");elm(a,"ai-source").fill("本机合成文本，不会发送到真实服务")
            elm(a,"ai-preview").click();expect(elm(a,"ai-confirm")).to_be_visible()
            race_context["pending"]=True
            with a.expect_response(lambda resp: resp.url==s.url+CHAT) as reply:
                elm(a,"ai-confirm").click()
            check("atomic server guard refused after-last-check change",reply.value.status==409 and len(race)==1)
            expect(elm(a,"ai-output")).to_have_text("");expect(elm(a,"ai-confirm")).to_be_hidden()
            check("no auto-retry, backend stays disconnected",count(CHAT)==1 and snapshot(s,"none")>initial)
            elm(z,"ms-refresh").click();expect(elm(z,"ms-current")).to_contain_text("尚未配置")
            hide_secret(z)

            # Explicit user playback only; fixture starts with a remote-only catalog.
            wrap=elm(a,"core-voice-wrap")
            if not wrap.evaluate("el=>el.open"): wrap.locator("summary").click()
            draft=elm(a,"voice-transcript");draft.fill("合成朗读 <片段>")
            box=a.locator('[data-speak-for="voice-transcript"]');launch=box.get_by_role("button",name="朗读这段：语音文字草稿")
            launch.click();start=box.get_by_role("button",name="核对无误，开始朗读");expect(start).to_be_disabled()
            check("no system or network speech fallback",a.evaluate("sessionEvidence.plays.length===0"))
            a.evaluate("""sessionEvidence.synth.voices=[sessionEvidence.remote,sessionEvidence.local];sessionEvidence.synth.dispatchEvent(new Event('voiceschanged'))""")
            expect(start).to_be_enabled()
            check("enumerating or previewing voices never plays",a.evaluate("sessionEvidence.plays.length===0"))
            expected=box.locator("pre").text_content();start.click()
            check("explicit playback uses only local voice and exact reviewed string",a.evaluate("sessionEvidence.plays")==[{"text":expected,"uri":"synthetic-local"}] and expected=='合成朗读 ＜片段＞')
            draft.fill("新的合成草稿");expect(box.locator("pre")).to_have_count(0)
            check("editing cancels playback",not a.evaluate("sessionEvidence.synth.speaking"))
            check("no extra external inference, audio service, download or browser error",not blocked and not errors and not downloads and count(CHAT)==1 and count('/api/ai/transcribe')==0)
        b.close()
    print(f"PASS {N} packaged cross-tab / local-voice assertions. One stale loopback text attempt returned 409; no online inference, real audio or external requests.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("command",nargs="+");run(p.parse_args().command)
