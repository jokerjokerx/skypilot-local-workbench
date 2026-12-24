"""Loopback, isolated Chromium. Native capability probe never calls start/install and uses no mic.
All positive paths inject an inert implementation, not a real language pack or speech-to-text proof.
Run with SKYPILOT_CHROMIUM=/path/to/headless_shell python3 tests/local_dictation_ui.py.
"""
import json, os, shutil, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
ASSET=(Path(__file__).resolve().parents[1]/'web'/'core-voice.mjs').read_bytes()
HTML=b"""<!doctype html><meta charset=utf-8><meta name=skypilot-session content=synthetic-only><details id=tool open><summary>Voice</summary><section id=core-voice></section></details><script type=module src=/core-voice.mjs></script>"""
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        if self.path not in ('/','/core-voice.mjs','/provider-route.mjs'): self.send_error(404);return
        data=HTML if self.path=='/' else ASSET if self.path=='/core-voice.mjs' else (Path(__file__).resolve().parents[1]/'web'/'provider-route.mjs').read_bytes()
        self.send_response(200);self.send_header('Content-Type','text/html' if self.path=='/' else 'text/javascript')
        self.send_header('Permissions-Policy','on-device-speech-recognition=(self), microphone=(self), camera=(), display-capture=()')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; connect-src 'none'; media-src 'none'; base-uri 'none'")
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)

STUB="""(() => {
const S=window.fixture={mode:'available',checks:[],starts:[],aborts:0,stops:0,installs:0,media:0,drafts:[],occupied:false};
class Local {
  constructor(){if(!S.noFlag)Object.defineProperty(this,'processLocally',{get(){return S.rejectFlag?false:this._local},set(v){this._local=v}})}
  static available(o){S.checks.push(o);if(S.mode==='delay')return new Promise(r=>S.resolve=r);if(S.mode==='throw')throw Error();return Promise.resolve(S.mode)}
  static install(){S.installs++;throw Error()}
  start(){if(this.processLocally!==true)throw Error('nonlocal attempt');S.rec=this;S.starts.push([this.lang,this.processLocally,this.continuous,this.interimResults]);S.saved={r:this.onresult,e:this.onend,s:this.onstart};this.onstart()}
  abort(){S.aborts++}stop(){S.stops++}
}
Object.defineProperty(window,'SpeechRecognition',{configurable:true,value:Local});
if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=()=>{S.media++;throw Error()};
document.addEventListener('skypilot:ai-draft',e=>{if(!S.occupied){S.drafts.push(e.detail);e.preventDefault()}});
S.results=(...items)=>items.map(([text,fin])=>({isFinal:fin,0:{transcript:text}}));
})();"""

def main():
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=srv.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(srv.server_port)
    checks=[];foreign=[];writes=[];errors=[];native={}
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True,executable_path=os.environ.get('SKYPILOT_CHROMIUM') or shutil.which('chromium'),args=['--disable-background-networking','--no-proxy-server','--disable-dev-shm-usage'])
        def context(stub=False):
            # For the inert fixture only, represent an interactive UA. Native headless shell advertises
            # the standard API but can crash its renderer in available(); production must not invoke it.
            opts={'user_agent':'SkyPilot-Synthetic-Interactive-Client'} if stub else {}
            c=b.new_context(service_workers='block',permissions=[],**opts);c.set_default_timeout(5000)
            if stub:c.add_init_script(STUB)
            def route(r):
                q=r.request
                if not q.url.startswith(base+'/'):foreign.append(q.url);r.abort()
                elif q.method!='GET':writes.append(q.url);r.abort()
                else:r.continue_()
            c.route('**/*',route)
            p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(base);expect(p.locator('#dict-start')).to_be_visible()
            return c,p
        # Native API presence and capability query only; no permission grant or microphone device.
        c,p=context();native['chromium']=b.version
        native.update(p.evaluate("""() => ({standard:typeof window.SpeechRecognition==='function',prefixed:typeof window.webkitSpeechRecognition==='function',secure:isSecureContext})"""))
        for lang in ('en-US','zh-CN'):
            p.select_option('#dict-lang',lang)
            if 'HeadlessChrome/' in p.evaluate('navigator.userAgent'):
                expect(p.locator('#dict-check')).to_be_disabled();expect(p.locator('#dict-status')).to_contain_text('无头浏览器')
            elif p.locator('#dict-check').is_enabled():
                p.click('#dict-check');expect(p.locator('#dict-check')).to_be_enabled(timeout=5500)
            native[lang]={'ready':p.locator('#dict-start').is_enabled(),'message':p.locator('#dict-status').inner_text()}
        checks.append('native Chromium capability only: no microphone permission, no recognition start');c.close()
        c,p=context(True);d=lambda s:p.locator('#dict-'+s);v=lambda s:p.locator('#voice-'+s)
        expect(d('check')).to_be_disabled();expect(d('start')).to_be_disabled();expect(d('text')).not_to_be_editable();expect(d('handoff')).to_be_disabled();assert p.evaluate('fixture.checks.length+fixture.starts.length')==0
        d('lang').select_option('zh-CN');d('check').evaluate('e=>e.click()');assert p.evaluate('fixture.checks.length')==0
        def capability(mode='available'):
            p.evaluate('(v)=>fixture.mode=v',mode);d('check').click();expect(d('check')).to_be_enabled(timeout=5500)
        for val in ('downloadable','downloading','unavailable','unknown',True,False,None,'throw'):
            capability(val);expect(d('start')).to_be_disabled()
        checks.append('all non-available states and exceptions refuse recognition without install/fallback')
        for flag in ('noFlag','rejectFlag'):
            p.evaluate(f'fixture.{flag}=true');capability();expect(d('start')).to_be_disabled();p.evaluate(f'fixture.{flag}=false')
        capability();expect(d('start')).to_be_enabled();assert p.evaluate("fixture.checks.every(o=>o.processLocally===true&&o.langs.length===1&&o.langs[0]==='zh-CN')");d('start').evaluate('e=>e.click()');assert p.evaluate('fixture.starts.length===0')
        p.evaluate('fixture.rejectFlag=true');d('start').click();expect(d('start')).to_be_disabled();assert p.evaluate('fixture.starts.length===0');p.evaluate('fixture.rejectFlag=false')
        checks.append('missing/false property and start-time lost local guarantee deny; JS clicks ignored')
        d('lang').select_option('en-US');capability();d('start').click()
        expect(d('status')).to_contain_text('正在本机听写');expect(v('record')).to_be_disabled();expect(v('file')).to_be_disabled()
        assert p.evaluate("JSON.stringify(fixture.starts)==='[[\"en-US\",true,false,false]]'")
        p.evaluate("fixture.rec.onresult({resultIndex:0,results:fixture.results(['draft',false])})");expect(d('text')).to_have_value('')
        p.evaluate("fixture.rec.onresult({resultIndex:0,results:fixture.results(['weekly',true],['report',true])})");d('stop').click()
        p.evaluate("fixture.rec.onend()");expect(d('text')).to_have_value('weekly report');assert p.evaluate('fixture.drafts.length===0 && fixture.stops===1')
        d('text').fill('reviewed work note');p.evaluate('fixture.occupied=true');d('handoff').click();expect(d('status')).to_contain_text('没有接收');expect(d('text')).to_have_value('reviewed work note');p.evaluate('fixture.occupied=false')
        d('handoff').evaluate('e=>e.click()');assert p.evaluate('fixture.drafts.length')==0;d('handoff').click();assert p.evaluate('fixture.drafts')==[{'text':'reviewed work note','origin':'localDictation'}]
        checks.append('trusted click, visible listening, mutual exclusion, final-only editable draft; explicit handoff rejects occupied destination')
        d('cancel').click();d('lang').select_option('zh-CN')
        for why in ('cancel','global','close','pagehide','background'):
            capability();d('start').click()
            if why=='cancel':d('cancel').click()
            elif why=='global':p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
            elif why=='close':p.evaluate("document.querySelector('#tool').open=false");p.wait_for_timeout(30);p.evaluate("document.querySelector('#tool').open=true")
            elif why=='pagehide':p.evaluate("window.dispatchEvent(new Event('pagehide'))")
            else:p.evaluate("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));delete document.hidden")
            p.evaluate("fixture.saved.s();fixture.saved.r({resultIndex:0,results:fixture.results(['late',true])});fixture.saved.e()")
            expect(d('text')).to_have_value('');expect(d('start')).to_be_disabled()
        checks.append('abort and stale results ignored after cancel, Stop, panel close, pagehide, document hidden')
        p.evaluate("fixture.mode='delay'");d('check').click();d('cancel').click();p.evaluate("fixture.resolve('available')");expect(d('start')).to_be_disabled()
        p.evaluate("fixture.mode='delay'");d('check').click();expect(d('check')).to_be_enabled(timeout=5500);p.evaluate("fixture.resolve('available')");expect(d('start')).to_be_disabled()
        checks.append('slow availability check is cancellable, time bounded and late availability cannot unlock')
        capability();d('start').click();p.evaluate("fixture.rec.onresult({resultIndex:0,results:fixture.results(['too long'.repeat(3000),true])})");expect(d('status')).to_contain_text('太长');expect(d('text')).to_have_value('')
        d('start').click();p.evaluate("fixture.rec.onerror({error:'language-not-supported'})");expect(d('text')).to_have_value('');before=p.evaluate('fixture.starts.length');p.wait_for_timeout(100);assert p.evaluate('fixture.starts.length')==before
        d('start').click();p.evaluate("fixture.rec.onresult({resultIndex:0,results:fixture.results(['本机',true],['样例',true])})");expect(d('status')).to_contain_text('15 秒上限',timeout=17000);expect(d('text')).to_have_value('本机样例')
        checks.append('oversize output and recognizer errors fail closed; actual 15s wall-clock abort, no restart, zh final concatenation')
        assert p.evaluate('fixture.media===0 && fixture.installs===0 && fixture.aborts>=9')
        d('cancel').click();v('transcript').fill('typed');v('handoff').click();assert p.evaluate('fixture.drafts.at(-1)')=={'text':'typed','origin':'speech'}
        checks.append('typed mode still works; no real microphone, pack downloads or network writes')
        assert not foreign and not writes and not errors,(foreign,writes,errors)
        c.close();b.close()
    srv.shutdown();srv.server_close()
    print(json.dumps({'passed':len(checks),'checks':checks,'native':native,'external':len(foreign),'writes':len(writes),'errors':errors},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
