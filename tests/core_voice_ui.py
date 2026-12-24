"""Synthetic voice acceptance: Chromium fake microphone ONLY, loopback fixture API, no provider/key.
Run: SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/core_voice_ui.py. Requires Playwright;
ffmpeg with libopus enables the optional WebM sample. Tracks and requests are independently observed.
"""
import base64, io, json, math, os, shutil, struct, subprocess, threading, time, wave
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect

ASSET=(Path(__file__).resolve().parents[1]/'web'/'core-voice.mjs').read_bytes()
TOKEN='synthetic-voice-session'
HTML=b'''<!doctype html><html><head><meta charset="utf-8"><meta name="skypilot-session" content="synthetic-voice-session"><link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/core-hub.css"></head><body><details id="tool" class="card core-input-card" open><summary>Voice test</summary><section id="core-voice"></section></details><script type="module" src="/core-voice.mjs"></script></body></html>'''
CSP="default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; img-src 'self' blob: data:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'"
state={'revision':1,'mode':'mock','supported':True,'block':False}; calls=[]; captured=[]; unblock=threading.Event();blocked=threading.Event()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,ctype,data):
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data))); self.send_header('Content-Security-Policy',CSP); self.send_header('Permissions-Policy','microphone=(self), camera=(), display-capture=()'); self.send_header('Cache-Control','no-store'); self.end_headers()
        try:self.wfile.write(data)
        except (ConnectionResetError,BrokenPipeError):pass
    def do_GET(self):
        if self.path=='/':self.send(200,'text/html',HTML)
        elif self.path in ('/styles.css','/core-hub.css'):self.send(200,'text/css',(Path(__file__).resolve().parents[1]/'web'/self.path[1:]).read_bytes())
        elif self.path=='/provider-route.mjs':self.send(200,'text/javascript',(Path(__file__).resolve().parents[1]/'web'/'provider-route.mjs').read_bytes())
        elif self.path=='/core-voice.mjs':self.send(200,'text/javascript',ASSET)
        else:self.send(404,'text/plain',b'not found')
    def do_POST(self):
        port=self.server.server_address[1]; assert self.headers.get('Origin')==f'http://127.0.0.1:{port}' and self.headers.get('X-SkyPilot-Session')==TOKEN
        assert 'Cookie' not in self.headers
        body=json.loads(self.rfile.read(int(self.headers['Content-Length']))); calls.append(self.path)
        if self.path=='/api/ai/status':
            assert body=={};out={'configurationRevision':state['revision'],'ok':True,'configured':True,'audioSupported':state['supported'],'audioModel':'fixture-audio' if state['supported'] else '', 'model':'fixture-text',
                'provider':state['mode'],'destination':'fixture.invalid:8443' if state['mode']=='remote' else '',
                'protocol':'chat-completions' if state['mode']=='remote' else '',
                'inferenceUrl':'https://fixture.invalid:8443/v1/chat/completions' if state['mode']=='remote' else '',
                'audioUrl':'https://fixture.invalid:8443/v1/audio/transcriptions' if state['mode']=='remote' and state['supported'] else ''}
        elif self.path=='/api/ai/transcribe':
            assert self.headers.get('X-SkyPilot-AI-Revision')==str(state['revision']); assert set(body)=={'base64','mime'} and body['mime']=='audio/wav'; clip=base64.b64decode(body['base64'],validate=True); captured.append(clip)
            with wave.open(io.BytesIO(clip),'rb') as wf:
                assert (wf.getsampwidth(),wf.getnchannels(),wf.getframerate())==(2,1,16000)
                assert 0<wf.getnframes()<=240000 and len(clip)==44+2*wf.getnframes()
            if state['block']:blocked.set();unblock.wait(5)
            out={'ok':True,'provider':state['mode'],'text':'<b>合成转写</b> 讨论稿'}
        else:raise AssertionError(self.path)
        self.send(200,'application/json',json.dumps(out).encode())

def tone(seconds=0.4,rate=48000,ch=2):
    buf=io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setnchannels(ch);f.setsampwidth(2);f.setframerate(rate)
        f.writeframes(b''.join(struct.pack('<h',round(12000*math.sin(2*math.pi*i*220/rate)))*ch for i in range(round(seconds*rate))))
    return buf.getvalue()
TRACK='''(() => {window.tracks=[];window.liveURLs=new Set();window.handoffs=[];
const wrap=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices); navigator.mediaDevices.getUserMedia=async c=>{const s=await wrap(c);window.tracks.push(...s.getTracks());if(window.delayMic)await new Promise(r=>setTimeout(r,750));return s};
const make=URL.createObjectURL.bind(URL),drop=URL.revokeObjectURL.bind(URL);URL.createObjectURL=b=>{const u=make(b);window.liveURLs.add(u);return u};URL.revokeObjectURL=u=>{window.liveURLs.delete(u);return drop(u)};
document.addEventListener('skypilot:ai-draft',e=>{if(!window.rejectDraft){window.handoffs.push(e.detail.text);e.preventDefault();}});})();'''

def main():
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=srv.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(srv.server_address[1]); foreign=[];errors=[]
    wav=tone();checks=[]
    def ok(s):checks.append(s)
    with sync_playwright() as pw:
        exe=os.environ.get('SKYPILOT_CHROMIUM') or shutil.which('chromium')
        b=pw.chromium.launch(headless=True,executable_path=exe,args=['--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--disable-background-networking','--no-proxy-server','--disable-dev-shm-usage'])
        c=b.new_context(service_workers='block',permissions=['microphone']);c.set_default_timeout(6000);c.add_init_script(TRACK)
        c.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else (foreign.append(r.request.url),r.abort()))
        p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(base);v=lambda id:p.locator('#voice-'+id);status=v('status');
        expect(v('record')).to_be_enabled();assert not calls and p.evaluate('tracks.length===0');ok('idle has zero requests/capture')
        v('transcript').fill('手写草稿');v('handoff').click();assert p.evaluate('handoffs')==['手写草稿'] and not calls
        p.evaluate('window.rejectDraft=true');v('handoff').click();expect(status).to_contain_text('没有接收');p.evaluate('window.rejectDraft=false');v('clear').click();ok('manual handoff is explicit, rejected handoff preserves text')
        def upload(data,name='fixture.wav'):
            v('file').set_input_files({'name':name,'mimeType':'audio/webm' if name.endswith('.webm') else 'audio/wav','buffer':data})
        upload(wav);expect(v('clip')).to_contain_text('0.400 秒');assert not calls and p.evaluate('liveURLs.size')==1
        v('audio').evaluate('a=>a.play()'); v('audio').evaluate('a=>a.pause()');assert not calls;ok('local WAV downsample + preview has no network')
        state['supported']=False;v('preview').click();expect(status).to_contain_text('没有可用');expect(v('confirm')).to_be_hidden();assert not captured
        state['supported']=True;v('preview').click();expect(v('destination')).to_contain_text('本机模拟');expect(v('destination')).to_contain_text('fixture-audio');expect(v('destination')).to_contain_text('12,844');v('cancel').click();assert not captured;ok('absent audio model blocked; mock review/cancel zero sends')
        v('preview').click();v('confirm').evaluate('el=>el.click()');assert not captured;state['mode']='remote';v('confirm').click();expect(status).to_contain_text('配置已变化');assert not captured;ok('untrusted confirm ignored; destination change after review prevents payload');expect(v('audio')).to_be_hidden();expect(v('transcript')).to_have_value('');upload(wav);expect(v('clip')).to_contain_text('0.400 秒');v('preview').click();expect(v('destination')).to_contain_text('https://fixture.invalid:8443/v1/audio/transcriptions');expect(v('destination')).to_contain_text('0.400 秒');assert not captured
        v('confirm').click();expect(v('transcript')).to_have_value('<b>合成转写</b> 讨论稿');assert len(captured)==1 and p.evaluate('handoffs')==['手写草稿'];v('transcript').fill('手改转写');v('handoff').click();assert p.evaluate('handoffs')[-1]=='手改转写';ok('confirmed upload canonical 16k mono only; editable transcript not automatically handed off')
        state['mode']='mock';v('preview').click();v('confirm').click();expect(v('result')).to_have_value('<b>合成转写</b> 讨论稿');expect(v('transcript')).to_have_value('手改转写');v('append').click();expect(v('transcript')).to_have_value('手改转写\n<b>合成转写</b> 讨论稿');ok('new transcription never overwrites typed text')
        state['block']=True;v('preview').click();v('confirm').click();expect(status).to_contain_text('正在本机模拟转写');p.wait_for_timeout(200);assert blocked.is_set();p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");unblock.set();p.wait_for_timeout(200);state['block']=False
        expect(v('transcript')).to_have_value('');expect(v('audio')).to_be_hidden();assert p.evaluate('liveURLs.size===0');ok('global Stop drops late response and revokes URL')
        upload(tone(15.01,8000,1));expect(status).to_contain_text('未使用');upload(b'x'*1048577);expect(status).to_contain_text('未使用');upload(b'fake not audio','fixture.webm');expect(status).to_contain_text('未使用');expect(v('preview')).to_be_disabled();ok('over duration, over size and malformed inputs rejected')
        if shutil.which('ffmpeg'):
            ctx=subprocess.run(['ffmpeg','-v','error','-f','wav','-i','pipe:0','-map_metadata','-1','-c:a','libopus','-f','webm','pipe:1'],input=wav,capture_output=True)
            if ctx.returncode==0:
                upload(ctx.stdout,'fixture.webm');expect(v('clip')).to_contain_text('秒');expect(v('preview')).to_be_enabled();assert 'WebM' not in v('clip').inner_text();v('clear').click();ok('bounded audio-only WebM/Opus decoded to metadata-free WAV')
        prev=len(captured);v('record').evaluate('el=>el.click()');assert p.evaluate('tracks.length===0');v('record').click();expect(status).to_contain_text('正在录音');p.wait_for_timeout(300);v('stop').click();expect(v('preview')).to_be_enabled();assert p.evaluate("tracks.length&&tracks.every(t=>t.readyState==='ended')") and len(captured)==prev
        v('clear').click();v('record').click();expect(status).to_contain_text('正在录音');p.evaluate("document.querySelector('#tool').open=false");assert p.evaluate("tracks.every(t=>t.readyState==='ended')");p.evaluate("document.querySelector('#tool').open=true");expect(v('audio')).to_be_hidden();ok('gesture/indicator/manual stop and panel-close release actual fake browser tracks')
        p.evaluate('window.delayMic=true');v('record').click();v('stop').click();p.wait_for_timeout(900);assert p.evaluate("tracks.every(t=>t.readyState==='ended')");expect(v('preview')).to_be_disabled();p.evaluate('window.delayMic=false');ok('late permission grant releases tracks without recording')
        v('record').click();expect(status).to_contain_text('正在录音');p.evaluate("window.dispatchEvent(new Event('pagehide'))");assert p.evaluate("tracks.every(t=>t.readyState==='ended')");expect(v('preview')).to_be_disabled();ok('pagehide releases microphone')
        v('record').click();expect(status).to_contain_text('正在录音');expect(v('preview')).to_be_enabled(timeout=17500);assert p.evaluate("tracks.every(t=>t.readyState==='ended')") and len(captured)==prev;secs=float(v('clip').inner_text().split('：')[1].split(' 秒')[0]);assert 12<=secs<=15
        v('clear').click();assert p.evaluate('liveURLs.size===0');ok(f'15s automatic limit: {secs:.3f}s clip, zero live tracks')
        uploads=len(captured);upload(wav);v('preview').click();expect(v('confirm')).to_be_enabled()
        state['revision']+=1;v('confirm').click();expect(status).to_contain_text('配置已变化');expect(v('audio')).to_be_hidden()
        assert len(captured)==uploads and p.evaluate('liveURLs.size===0');ok('same host/model with rotated key revision clears clip, zero uploads')
        v('transcript').fill('本地草稿');p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
        expect(v('transcript')).to_have_value('');assert len(captured)==uploads;ok('reconfiguration clears unsent voice draft locally')

        assert not foreign and not errors,(foreign,errors);ok('0 foreign requests, 0 uncaught page errors, no external provider');version=b.version;c.close();b.close()
    srv.shutdown();srv.server_close();print(json.dumps({'pass':len(checks),'checks':checks,'chromium':version,'fixtureStatusCalls':calls.count('/api/ai/status'),'fixtureTranscriptions':len(captured),'external':len(foreign),'errors':errors},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
