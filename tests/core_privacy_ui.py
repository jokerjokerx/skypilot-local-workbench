#!/usr/bin/env python3
"""Independent Chromium + released Linux service privacy/consent acceptance.

Pass the absolute published executable, with SKYPILOT_CHROMIUM as appropriate.
Only manufactured media is used: in-page canvas and oscillator, never a real
desktop/microphone. Local mock mode. Late/hostile model *text* is simulated and
labeled in the test. Does not measure live recognition, OS picker or hardware.
"""
import argparse
import base64
import binascii
from collections import Counter
import io
import json
import os
import re
import struct
import time
import wave
from playwright.sync_api import expect, sync_playwright
from ai_acceptance import running
from core_acceptance import png, wav, STATUS, VISION, VOICE

MARK = "DO-NOT-SEND-unrelated-private-synthetic-input"
TEXT = "<b>合成标签</b> 打开上个文件。"
COUNT = Counter()
ROUTES = {"vision":"core-vision", "voice":"core-voice", "draft":"ai-assistant","files":"local-files",
          "duplicates":"local-files","manifest":"local-files","cover":"local-files","video":"local-files",
          "compare":"local-text","text":"local-text","guide":"local-scope"}
INSTRUMENT = r"""
() => {
 const g=window.testEvidence={d:0,m:0,clip:0,mode:'window',tracks:[],streamHolders:[],
  gate:null,pending:null,body:null,statusOverride:null,blobByUrl:new Map()};
 const md=navigator.mediaDevices;
 Object.defineProperty(md,'getDisplayMedia',{value:async constraints=>{
  g.d++;g.displayConstraints=constraints;
  if(g.mode==='late-window'){await new Promise(ok=>g.releaseChooser=ok);g.mode='window';}
  if(g.mode==='deny')throw new DOMException('Fixture declined','NotAllowedError');
  const c=document.createElement('canvas');c.width=80;c.height=40;
  const ctx=c.getContext('2d');ctx.fillStyle='#377c62';ctx.fillRect(0,0,80,40);
  const stream=c.captureStream(10),t=stream.getVideoTracks()[0],orig=t.getSettings.bind(t);
  Object.defineProperty(t,'getSettings',{value:()=>({...orig(),displaySurface:g.mode})});
  const timer=setInterval(()=>ctx.fillRect(0,0,1,1),45);
  g.streamHolders.push(c);g.tracks.push(t);setTimeout(()=>clearInterval(timer),2000);return stream;
 }});
 Object.defineProperty(md,'getUserMedia',{value:async constraints=>{
  g.m++;g.micConstraints=constraints;
  const ac=new AudioContext({sampleRate:16000}),sink=ac.createMediaStreamDestination(),tone=ac.createOscillator();
  const vol=ac.createGain();vol.gain.value=0.01;tone.connect(vol);vol.connect(sink);tone.start();
  await ac.resume();g.streamHolders.push({ac,tone});g.tracks.push(...sink.stream.getTracks());return sink.stream;
 }});
 const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
 URL.createObjectURL=b=>{const u=create(b);g.blobByUrl.set(u,b);return u};
 URL.revokeObjectURL=u=>{g.blobByUrl.delete(u);return revoke(u)};
 if(navigator.clipboard)Object.defineProperty(navigator.clipboard,'writeText',{value:async()=>{g.clip++}});
 const realFetch=window.fetch.bind(window);
 window.fetch=(resource,opts={})=>{
  const path=new URL(resource instanceof Request?resource.url:resource,location.href).pathname;
  const reply=j=>new Response(JSON.stringify(j),{status:200,headers:{'content-type':'application/json'}});
  if(path==='/api/ai/status' && g.statusOverride)return Promise.resolve(reply(g.statusOverride));
  if(g.gate===path){
   g.body=JSON.parse(opts.body);return new Promise(resolve=>{g.pending=j=>{g.pending=null;resolve(reply(j))}});
  }
  return realFetch(resource,opts)
 };
}
"""


def check(group, label, condition):
    if not condition:
        raise AssertionError(f"{group}: {label}")
    COUNT[group] += 1


def wait_state(page, expr, timeout=6):
    # DevTools read only, leaving application CSP fully enforced (avoid unsafe-eval).
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if page.evaluate(expr): return
        page.wait_for_timeout(40)
    raise AssertionError("Timed out observing browser condition: "+expr)


def fixture_png_note():
    data = png()
    note = b"Comment\x00" + MARK.encode()
    extra = b"tEXt" + note
    return data[:-12] + struct.pack(">I", len(note)) + extra + struct.pack(">I", binascii.crc32(extra)&0xffffffff) + data[-12:]


def run(cmd):
    COUNT.clear()
    with running(cmd, {"SKYPILOT_AI_MODE": "mock"}) as service, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("SKYPILOT_CHROMIUM") or None, args=[
            "--disable-background-networking","--no-proxy-server","--use-fake-device-for-media-stream",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        context = browser.new_context(locale="zh-CN", viewport={"width":960,"height":760}, service_workers="block", accept_downloads=True)
        context.add_init_script(script="("+INSTRUMENT+")()")
        page = context.new_page()
        page.set_default_timeout(6000)
        seen,blocked,downloads,errors,popups = [],[],[],[],[]
        base=service.url
        def intercept(route):
            req=route.request
            if not req.url.startswith(base+"/"):
                blocked.append((req.method,req.resource_type));route.abort();return
            if req.method=="POST":
                try: data=req.post_data_json
                except Exception: data=None
                seen.append((req.url[len(base):],data))
            route.continue_()
        context.route("**/*",intercept)
        page.on("download",lambda d: downloads.append(d.suggested_filename))
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.on("popup",lambda _:popups.append(True))
        events=lambda path:[d for p,d in seen if p==path]
        r=lambda name:page.locator("#"+name)
        no_user_ops=lambda:not [p for p,_ in seen if p.startswith('/api/desktop/open') or p in ('/api/ai/execute','/api/browser/start','/api/compare/open')] and not downloads and not popups
        def counts(): return page.evaluate("({d:testEvidence.d,m:testEvidence.m,clip:testEvidence.clip})")
        def deferred(route):
            page.evaluate("p=>{testEvidence.gate=p;testEvidence.body=null}",route)
        def finish(obj):
            wait_state(page,"typeof testEvidence.pending==='function'")
            page.evaluate("j=>{testEvidence.gate=null;testEvidence.pending(j)}",obj)
            page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        with context:
            page.goto(base+"/",wait_until="networkidle")
            for panel in ("core-vision","core-voice","core-guided"): expect(r(panel)).to_be_attached()
            check("initial","no capture, recording, copy", counts()=={"d":0,"m":0,"clip":0})
            check("initial","no inference requests",not events(VISION) and not events(VOICE) and not events("/api/ai/suggest"))
            r("ai-source").fill(MARK)
            # A local intent must not implicitly share a file, capture screen, start recording, or auto-perform steps.
            for prompt, must in (("从截图梳理待办","vision"),("把会议录音整理成纪要","voice"),
                                  ("整理下载的附件","files"),("裁一张视频封面","cover")):
                r("core-goal").fill(prompt);r("core-suggest").click()
                links=r("core-steps").locator("[data-core-open]")
                expect(links.first).to_be_visible()
                ids=links.evaluate_all("xs=>xs.map(x=>(x.dataset.coreOpen||'').replace(/^#/,''))")
                check("guided","only fixed local steps",bool(ids) and set(ids)<=ROUTES.keys() and must in ids)
                before=len(seen);links.nth(ids.index(must)).click()
                expect(r(ROUTES[must])).to_be_visible()
                check("guided","opening a suggestion sends no user data",not [1 for p,d in seen[before:] if p in (VISION,VOICE,'/api/ai/suggest')])
            check("guided","opening panels did not start media",counts()["d"]==counts()["m"]==0)
            r("core-reset").click()
            r("core-goal").fill("https://example.invalid/nonexistent")
            r("core-suggest").click();expect(r("core-steps").locator("[data-core-open]")).to_have_count(0)
            check("guided","unknown freeform URL is not an open command",page.url.startswith(base+"/") and no_user_ops())
            r("core-reset").click()

            r("cv-file").set_input_files({"name":"synthetic-private-name.png","mimeType":"image/png","buffer":fixture_png_note()})
            expect(r("cv-image")).to_be_visible(); r("cv-task").fill("整理这个合成便签 🧪")
            expected=r("cv-image").get_attribute("src")
            check("vision","preview is a local data image",expected.startswith('data:image/png;base64,'))
            img=base64.b64decode(expected.split(',',1)[1],validate=True)
            check("vision","input text metadata stripped from preview",MARK.encode() not in img)
            check("vision","pixels and dimensions match input",r("cv-image").evaluate("""img=>{const c=document.createElement('canvas');c.width=img.naturalWidth;c.height=img.naturalHeight;const x=c.getContext('2d');x.drawImage(img,0,0);return [c.width,c.height,...x.getImageData(2,2,1,1).data]}""")==[7,5,37,91,153,255])
            r("cv-review").click();expect(r("cv-exact-task")).to_have_text("整理这个合成便签 🧪");expect(r("cv-destination")).to_contain_text("模拟")
            check("vision","reviewing/canceling sends no image",not events(VISION));r("cv-back").click();check("vision","cancel no image",not events(VISION))
            r("cv-review").click();r("cv-task").fill("重新核对合成图")
            expect(r("cv-approval")).to_be_hidden();check("vision","edited task voids approval",not events(VISION))
            r("cv-review").click()
            page.evaluate("""testEvidence.statusOverride={configurationRevision:1,ok:true,configured:true,provider:'remote',model:'fixture',destination:'example.invalid',protocol:'chat-completions',inferenceUrl:'https://example.invalid/v1/chat/completions',audioUrl:'',visionSupported:true,audioSupported:false,audioModel:''}""")
            r("cv-confirm").click();expect(r("cv-state")).to_contain_text("改变")
            expect(r("cv-image")).to_be_hidden();expect(r("cv-task")).to_have_value("");expect(r("ai-source")).to_have_value("")
            check("vision","changed receiving destination invalidates consent and clears old materials",not events(VISION) and not blocked)
            page.evaluate("testEvidence.statusOverride=null")
            r("cv-refresh").click();expect(r("cv-mode")).to_contain_text("本机模拟")
            r("cv-file").set_input_files({"name":"synthetic-reselected.png","mimeType":"image/png","buffer":fixture_png_note()})
            expect(r("cv-image")).to_be_visible();r("cv-task").fill("重新核对合成图");r("ai-source").fill(MARK)
            r("cv-review").click();r("cv-confirm").click();expect(r("cv-output")).to_contain_text("模拟")
            check("vision","strict matching inspected image/task only",events(VISION)==[{"task":"重新核对合成图","mime":"image/png","base64":expected.split(',',1)[1]}])
            expect(r("cv-copy")).to_be_disabled();expect(r("cv-download")).to_be_disabled()
            check("vision","doesn't auto-apply model result",no_user_ops() and counts()['clip']==0 and r('ai-source').input_value()==MARK)
            # Stale response deliberately ignores AbortSignal; only UI generation/epoch can reject.
            deferred(VISION);r("cv-review").click();r("cv-confirm").click();wait_state(page,"typeof testEvidence.pending==='function'")
            r("cv-clear").click();finish({"ok":True,"provider":"mock","suggestion":{"kind":"summary","text":"STALE-"+TEXT}})
            expect(r("cv-result")).to_be_hidden();check("vision","late result not displayed after clear","STALE-" not in (r("cv-output").text_content() or ""))
            # False surface hint must not grant capture right; reject and stop its one synthetic track.
            page.evaluate("testEvidence.mode='monitor'");r("cv-shot").click()
            wait_state(page,"testEvidence.d===1 && testEvidence.tracks.every(t=>t.readyState==='ended')")
            expect(r("cv-image")).to_be_hidden()
            page.evaluate("testEvidence.mode='window'");r("cv-shot").click()
            expect(r("cv-image")).to_be_visible()
            check("vision","one synthetic frame only, never audio",page.evaluate("testEvidence.d===2&&testEvidence.displayConstraints.audio===false&&testEvidence.tracks.every(t=>t.readyState==='ended')"))
            r("cv-task").fill("再次检查");deferred(VISION);r("cv-review").click();r("cv-confirm").click()
            finish({"ok":True,"provider":"mock","suggestion":{"kind":"summary","text":TEXT}})
            expect(r("cv-output")).to_have_text(TEXT);check("vision","markup shown verbatim",r("cv-output").locator("b").count()==0 and no_user_ops())
            r("cv-clear").click()
            page.evaluate("testEvidence.mode='late-window'");r("cv-shot").click()
            wait_state(page,"typeof testEvidence.releaseChooser==='function'")
            r("core-vision-wrap").locator(":scope > summary").click()
            page.evaluate("testEvidence.releaseChooser()")
            wait_state(page,"testEvidence.tracks.length===3 && testEvidence.tracks.every(t=>t.readyState==='ended')")
            check("vision","late chooser cannot import after closing its panel",r("cv-image").get_attribute("src") in (None,"") and len(events(VISION))==1)

            r("voice-file").set_input_files({"name":"private-synthetic-name.wav","mimeType":"audio/wav","buffer":wav()})
            expect(r("voice-preview")).to_be_enabled();check("voice","local file import doesn't send",not events(VOICE))
            page.evaluate("""testEvidence.statusOverride={configurationRevision:1,ok:true,configured:true,provider:'remote',model:'fixture',destination:'example.invalid',protocol:'chat-completions',inferenceUrl:'https://example.invalid/v1/chat/completions',audioUrl:'',visionSupported:true,audioSupported:false,audioModel:''}""")
            r("voice-preview").click();expect(r("voice-status")).to_contain_text("没有可用")
            expect(r("voice-review")).to_be_hidden()
            check("voice","no audio inference on text-only provider",not events(VOICE) and not blocked)
            page.evaluate("testEvidence.statusOverride=null")
            r("voice-preview").click();expect(r("voice-destination")).to_contain_text("模拟");r("voice-cancel").click()
            check("voice","canceled review keeps data local",not events(VOICE))
            r("voice-preview").click();expect(r("voice-confirm")).to_be_enabled()
            page.evaluate("""testEvidence.statusOverride={configurationRevision:1,ok:true,configured:true,provider:'remote',model:'fixture',destination:'example.invalid',protocol:'chat-completions',inferenceUrl:'https://example.invalid/v1/chat/completions',audioUrl:'https://example.invalid/v1/audio/transcriptions',visionSupported:true,audioSupported:true,audioModel:'different-audio'}""")
            r("voice-confirm").click();expect(r("voice-review")).to_be_hidden();expect(r("voice-preview")).to_be_disabled()
            expect(r("voice-audio")).to_be_hidden();expect(r("ai-source")).to_have_value("")
            check("voice","changed recipient/model did not get audio and previous authorization is unusable",not events(VOICE))
            page.evaluate("testEvidence.statusOverride=null")
            r("voice-file").set_input_files({"name":"synthetic-reselected.wav","mimeType":"audio/wav","buffer":wav()})
            expect(r("voice-preview")).to_be_enabled();r("ai-source").fill(MARK)
            r("voice-preview").click();expect(r("voice-confirm")).to_be_enabled()
            # Compare the exact decoded bytes fed to the user's preview player, not merely the file format.
            player=r("core-voice").locator("audio").first
            player_src=player.evaluate("el=>el.currentSrc||el.src")
            check("voice","selected clip has local preview URL",player_src.startswith("blob:") or player_src.startswith("data:audio/"))
            audio_b64=page.evaluate("""async u=>{if(u.startsWith('data:'))return u.split(',')[1];const b=testEvidence.blobByUrl.get(u);return await new Promise((ok,no)=>{const f=new FileReader();f.onerror=no;f.onload=()=>ok(f.result.split(',')[1]);f.readAsDataURL(b)})}""",player_src)
            r("voice-confirm").click();expect(r("voice-transcript")).to_have_value(re.compile("模拟"))
            check("voice","exact reviewed bytes and no other fields",events(VOICE)==[{"mime":"audio/wav","base64":audio_b64}])
            with wave.open(io.BytesIO(base64.b64decode(audio_b64)),"rb") as a:
                check("voice","canonical local WAV",a.getframerate()==16000 and a.getnchannels()==1 and a.getsampwidth()==2 and abs(a.getnframes()-2000)<=1)
            check("voice","no overwrite/handoff without user gesture",r("ai-source").input_value()==MARK and not events("/api/ai/suggest"))
            r('voice-transcript').fill(TEXT);r("voice-handoff").click()
            check("voice","cannot overwrite preexisting AI draft",r("ai-source").input_value()==MARK and not events("/api/ai/suggest"))
            r("ai-clear").click();r("voice-handoff").click()
            expect(r("ai-source")).to_have_value(TEXT);check("voice","explicit handoff is not an inference",not events("/api/ai/suggest"))
            r("voice-clear").click();expect(r("voice-transcript")).to_have_value("")
            # Synthetic MediaStream created from an oscillator only after the deliberate record click.
            r("voice-record").click()
            wait_state(page,"testEvidence.m===1 && testEvidence.tracks.some(t=>t.kind==='audio'&&t.readyState==='live')")
            # Wait for real synthetic media samples, rather than polling the UI for a particular label.
            expect(r("voice-status")).to_contain_text("正在录音");page.wait_for_timeout(550)
            r("voice-stop").click();expect(r("voice-preview")).to_be_enabled()
            check("voice","microphone closed before review, no video",page.evaluate("!testEvidence.micConstraints.video&&testEvidence.tracks.every(t=>t.readyState==='ended')"))
            deferred(VOICE);r("voice-preview").click();r("voice-confirm").click();wait_state(page,"typeof testEvidence.pending==='function'")
            r("voice-clear").click();finish({"ok":True,"provider":"mock","text":"STALE-"+TEXT})
            expect(r("voice-transcript")).to_have_value("")
            check("voice","late audio after clear has no handoff",r("ai-source").input_value()==TEXT)
            check("overall","no external connects, unsolicited export, apply, copy or page errors",not blocked and not errors and no_user_ops() and counts()['clip']==0)
            check("overall","only one real local mock inference per mode",len(events(VISION))==len(events(VOICE))==1 and not events("/api/ai/suggest"))
            permitted={VISION,VOICE,STATUS,"/api/desktop/status","/api/browser/poll"}
            check("overall","no other API destinations",all(path in permitted for path,_ in seen))
            check("overall","only empty bodies to readiness endpoints",all(data=={} for path,data in seen if path not in (VISION,VOICE)))
            check("overall","unrelated sentinel never present in any request",all(MARK not in json.dumps(data,ensure_ascii=False) for _,data in seen))
        browser.close()
    print("PASS independent Chromium:",dict(COUNT),f"({sum(COUNT.values())} explicit boundary checks); "
          "one mock-server vision + one mock-server audio; browser privacy fixtures are synthetic.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command",nargs="+")
    run(ap.parse_args().command)
