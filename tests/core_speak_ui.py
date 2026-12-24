"""Real Chromium + synthetic, manually operated speech engine fixture; no audio, secrets, real data, or provider call.
Set SKYPILOT_CHROMIUM to a Chromium executable if it is not on PATH, then python3 tests/core_speak_ui.py.
The native capability probe only queries the browser's localService inventory. It does NOT claim audible output.
"""
import json, os, shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE='http://127.0.0.1:49137/'
ASSET=(Path(__file__).resolve().parents[1]/'web'/'core-speak.mjs').read_text()
HTML="""<!doctype html><meta charset="utf-8"><title>Local speech fixture</title>
<section id="ai-result" hidden><pre id="ai-output"></pre></section>
<details id="vision-panel" open><summary>图</summary><section id="cv-result"><pre id="cv-output">看图建议，合成资料</pre>
<label><input type="checkbox" id="cv-checked">我已核对这份建议</label></section></details>
<details id="voice-panel" open><summary>音</summary><textarea id="voice-transcript">Synthetic transcript draft</textarea>
<div hidden id="voice-pending"><textarea id="voice-result" readonly></textarea></div></details>
<script type="module" src="/core-speak.mjs"></script>"""
FAKE="""(() => {
 const v=(n,l,local=true)=>({name:n,lang:l,localService:local,voiceURI:'fixture:'+n});
 const en=v('English local','en-US'), zh=v('本机中文','zh-CN');
 window.fixture={en,zh,remote:v('remote','zh-CN',false), events:[], cancels:0, requests:0};
 const badLoc=v('bad','!'),missing={name:'ambiguous',lang:'en',voiceURI:'fixture:a'}, dupe=v('ambiguous','en'), cap=v('local but illegal locale','x'.repeat(100));
 const f=fixture;f.list=[f.remote,en,zh,badLoc,missing,dupe,dupe,cap];
 class S extends EventTarget{
   pending=false;speaking=false;getVoices(){return f.list;}
   speak(u){f.events.push({voice:u.voice.name,local:u.voice.localService,lang:u.lang,rate:u.rate,text:u.text});
      f.u=u;this.speaking=true;u.onstart?.();}
   cancel(){this.speaking=false;this.pending=false;f.cancels++;}
 }
 const s=new S;f.s=s;f.update=vs=>{f.list=vs;s.dispatchEvent(new Event('voiceschanged'));};
 f.end=()=>{s.speaking=false;f.u?.onend?.();};f.fail=()=>{s.speaking=false;f.u?.onerror?.();};
 Object.defineProperty(window,'speechSynthesis',{configurable:true,value:s});
 Object.defineProperty(window,'SpeechSynthesisUtterance',{configurable:true,value:class{constructor(text){this.text=text;}}});
 if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia=()=>{f.requests++;throw Error('No microphone allowed');};
})()"""

def main():
    checks=[]; seen=[]; bad=[]; errors=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ.get('SKYPILOT_CHROMIUM') or shutil.which('chromium'),args=['--no-proxy-server','--disable-background-networking','--disable-dev-shm-usage'])
        def ctx(script=None):
            c=b.new_context(service_workers='block',permissions=[]); c.set_default_timeout(4000)
            def route(r):
                u=r.request.url;seen.append((r.request.method,u))
                headers={'Content-Security-Policy':"default-src 'none'; script-src 'self'; connect-src 'none'; base-uri 'none'; media-src 'none'; frame-ancestors 'none'", 'Permissions-Policy':'microphone=(), camera=(), display-capture=()'}
                if r.request.method=='GET' and u==BASE:r.fulfill(content_type='text/html; charset=utf-8',body=HTML,headers=headers)
                elif r.request.method=='GET' and u==BASE+'core-speak.mjs':r.fulfill(content_type='text/javascript',body=ASSET,headers=headers)
                else:bad.append(r.request.method+' '+u);r.abort()
            c.route('**/*',route)
            if script:c.add_init_script(script)
            p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(BASE);p.wait_for_selector('[data-speak-for]',state='attached');return c,p
        native,np=ctx()
        probe=np.evaluate("""() => ({api:typeof speechSynthesis==='object'&&typeof SpeechSynthesisUtterance==='function',
         local:window.speechSynthesis?.getVoices().filter(v=>v.localService===true).length??0})""")
        if not probe['api'] or probe['local']==0:
            native_g=np.locator('[data-speak-for="voice-transcript"]')
            native_g.get_by_role('button',name='朗读这段：语音文字草稿').click()
            expect(native_g.get_by_role('status')).to_contain_text('不会')
            if probe['api']:expect(native_g.locator('[data-speak-start]')).to_be_disabled()
            else:expect(native_g.locator('[data-speak-start]')).to_have_count(0)
            checks.append('native headless environment: unavailable local voice has visible explanation, no playback')
        native.close()
        c,p=ctx(FAKE)
        ev=lambda:p.evaluate('fixture.events')
        def grp(id):return p.locator('[data-speak-for="'+id+'"]')
        g=grp('voice-transcript'); ai=grp('ai-output');vis=grp('cv-output');new=grp('voice-result')
        launch=lambda s:s.get_by_role('button',name='朗读这段',exact=False).first
        start=lambda s:s.locator('[data-speak-start]')
        stop=lambda s:s.locator('[data-speak-stop]')
        stat=lambda s:s.get_by_role('status')
        assert not ev() and p.locator('[data-speak-for]').count()==4
        expect(launch(ai)).to_be_hidden();expect(launch(new)).to_be_hidden();checks.append('no automatic reading, four scoped sources, hidden outputs unreachable')
        launch(g).evaluate('e=>e.click()');expect(start(g)).to_have_count(0)
        launch(g).click();expect(g.locator('pre')).to_have_text('Synthetic transcript draft')
        assert g.locator('select').first.locator('option').all_text_contents()==['English local · en-US','本机中文 · zh-CN'];assert not ev()
        start(g).evaluate('e=>e.click()');assert not ev()
        g.locator('select').first.select_option(index=0);g.locator('select').last.select_option('1.15');start(g).click()
        assert ev()==[dict(voice='English local',local=True,lang='en-US',rate=1.15,text='Synthetic transcript draft')]
        expect(stat(g)).to_contain_text('正在使用');stop(g).click();expect(g.locator('pre')).to_have_count(0);assert p.evaluate('fixture.cancels===1');checks.append('trusted review and start; remote/ambiguous/invalid voices excluded; chosen voice, rate, text match')
        launch(vis).click();expect(stat(vis)).to_contain_text('先勾选');expect(start(vis)).to_have_count(0)
        p.locator('#cv-checked').check();launch(vis).click();start(vis).click();p.locator('#cv-checked').uncheck();expect(vis.locator('pre')).to_have_count(0)
        assert p.evaluate('!fixture.s.speaking');checks.append('vision review checkbox is required and revocation cancels')
        p.locator('#voice-transcript').fill('A'*2001);assert len(p.locator('#voice-transcript').input_value())==2001,'test browser did not type; check installed fonts/fontconfig';launch(g).click();expect(stat(g)).to_contain_text('不会截断');expect(start(g)).to_have_count(0)
        p.locator('#voice-transcript').fill('A'*2000);launch(g).click();expect(g.locator('pre')).to_have_text('A'*2000);p.locator('#voice-transcript').fill('Changed');expect(g.locator('pre')).to_have_count(0)
        checks.append('2000/2001 boundary, no truncation, edit invalidates review')
        p.evaluate("""() => {document.querySelector('#ai-output').textContent='<speak><audio src="https://fixture.invalid/example"/></speak>';document.querySelector('#ai-result').hidden=false;}""")
        launch(ai).click();txt=ai.locator('pre').inner_text();assert txt.startswith('＜speak＞') and ai.locator('audio,speak,img').count()==0
        start(ai).click();assert ev()[-1]['text']==txt;p.evaluate('fixture.end()');expect(stat(ai)).to_contain_text('已结束');expect(ai.locator('pre')).to_have_count(0);checks.append('SSML bracket neutralization, exact reviewed text and end cleanup')
        p.evaluate('fixture.update([fixture.remote])');launch(g).click();expect(start(g)).to_be_disabled();expect(stat(g)).to_contain_text('不会使用在线')
        before=len(ev());p.evaluate('fixture.update([fixture.zh])');expect(start(g)).to_be_enabled();assert len(ev())==before
        p.evaluate('fixture.list=[fixture.remote]');start(g).click();expect(start(g)).to_be_disabled();assert len(ev())==before
        p.evaluate('fixture.update([fixture.zh])');start(g).click();p.evaluate('fixture.update([fixture.remote])');expect(stat(g)).to_contain_text('已不可用');assert p.evaluate('!fixture.s.speaking');checks.append('late/disappearing voices and revalidation at play; never fall back')
        p.evaluate('fixture.update([fixture.zh,fixture.en])');launch(g).click();p.evaluate('fixture.s.pending=true');before=len(ev());start(g).click();expect(stat(g)).to_contain_text('未加入队列');assert len(ev())==before;p.evaluate('fixture.s.pending=false');start(g).click()
        late=p.evaluate_handle('() => ({f:fixture.u.onend})');p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");expect(g.locator('pre')).to_have_count(0)
        late.evaluate('o=>o.f()');expect(stat(g)).to_be_empty();assert p.evaluate('!fixture.s.speaking')
        launch(g).click();start(g).click();p.evaluate("window.dispatchEvent(new Event('pagehide'))");expect(g.locator('pre')).to_have_count(0);assert p.evaluate('!fixture.s.speaking');checks.append('no queue, global Stop and pagehide cancel and discard; stale callbacks ignored')
        for action in ["document.querySelector('#voice-panel').open=false","document.dispatchEvent(new Event('skypilot:provider-changed'))","document.querySelector('#voice-transcript').value='Silent mutation'"]:
            launch(g).click();start(g).click();p.evaluate(action);expect(g.locator('pre')).to_have_count(0);assert p.evaluate('!fixture.s.speaking');p.evaluate("document.querySelector('#voice-panel').open=true")
        checks.append('panel collapse, provider change, and programmatic source edit cancel playback')
        p.evaluate("document.querySelector('#voice-result').value='New transcript';document.querySelector('#voice-pending').hidden=false");launch(new).click();expect(new.locator('pre')).to_have_text('New transcript');start(new).click();p.evaluate('fixture.fail()');expect(stat(new)).to_contain_text('没有切换');checks.append('new transcript separated from draft; error never switches service')
        assert p.evaluate("localStorage.length===0 && sessionStorage.length===0 && document.cookie==='' && fixture.requests===0")
        assert not bad and not errors and all(x[0]=='GET' for x in seen);checks.append('no uploads, foreign requests, persistence, microphone calls or page exceptions')
        c.close();version=b.version;b.close()
    print(json.dumps({'checks':checks,'pass':len(checks),'browser':version,'nativeCapabilitySnapshot':probe,'audibleHardware':'not verified','external':bad,'errors':errors},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
