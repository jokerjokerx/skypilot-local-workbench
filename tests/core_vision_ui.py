"""Real Chromium + loopback only. Synthetic pixels and fixed model reply, no account or credentials.
Run: SKYPILOT_CHROMIUM=/path/to/chromium python tests/core_vision_ui.py
Requires Pillow, playwright. Uses its own loopback HTTP server; does not contact any model API.
The window-media choice/track is a synthetic test double, not an operating-system chooser test.
"""
import base64, io, json, os, random, struct, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from PIL import Image, PngImagePlugin
from playwright.sync_api import sync_playwright, expect

SOURCE = Path(__file__).resolve().parents[1] / "web" / "core-vision.mjs"
STATUS = dict(protocol='',inferenceUrl='',audioUrl='',configurationRevision=1,ok=True, configured=True, provider="mock", destination="", model="fixture-vision", visionSupported=True)
REPLY = '<img src=x onerror=alert(1)>\n这是合成便签，周五提交。🪁'
DATA = []; REQUESTS=[]; ALERT=[]
SLOW = threading.Event(); SLOW.set()
SHELL = b'''<!doctype html><html><head><meta charset="utf-8"><meta name="skypilot-session" content="fixture-session-only"><link rel="stylesheet" href="/styles.css"><link rel="stylesheet" href="/core-hub.css"><link rel="stylesheet" href="/ai-assistant.css"></head>
<body><script type="module" src="/core-vision.mjs"></script><main></main></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def send_bytes(self, body, mime, code=200):
        try:
            self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers();self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError): pass
    def do_GET(self):
        if self.path=="/":self.send_bytes(SHELL,'text/html;charset=utf-8')
        elif self.path in ('/styles.css','/core-hub.css','/ai-assistant.css'):self.send_bytes(SOURCE.with_name(self.path[1:]).read_bytes(),'text/css')
        elif self.path=="/provider-route.mjs":self.send_bytes(SOURCE.with_name("provider-route.mjs").read_bytes(),"text/javascript")
        elif self.path=="/core-vision.mjs":self.send_bytes(SOURCE.read_bytes(),'text/javascript')
        else:self.send_bytes(b'','text/plain',404)
    def do_POST(self):
        assert self.headers['X-SkyPilot-Session']=='fixture-session-only'
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        REQUESTS.append(self.path)
        if self.path=='/api/ai/status':
            assert body=={};reply=STATUS.copy()
        elif self.path=='/api/ai/vision':
            assert self.headers.get('X-SkyPilot-AI-Revision')==str(STATUS['configurationRevision']);assert set(body)=={'task','mime','base64'};DATA.append(body)
            assert SLOW.wait(5)
            reply=dict(ok=True,provider=STATUS['provider'],suggestion=dict(kind='summary',text=REPLY))
        else:self.send_bytes(b'','text/plain',404);return
        self.send_bytes(json.dumps(reply).encode(),'application/json')

CAPTURE = """() => {
  const existing=navigator.mediaDevices||{}; window.testMedia='window'; window.trackStops=0;window.testStreams=0;
  const get=async function(options){
    window.lastPickerOptions=options;
    if(window.testMedia==='late')await new Promise(r=>window.releasePicker=r);
    if(window.testMedia==='reject')throw new DOMException('denied','NotAllowedError');
    const c=document.createElement('canvas');c.width=640;c.height=480;
    const ctx=c.getContext('2d');ctx.fillStyle='#073';ctx.fillRect(0,0,640,480);
    const s=c.captureStream(20),t=s.getVideoTracks()[0];
    Object.defineProperty(t,'getSettings',{value:()=>({displaySurface:window.testMedia==='late'?'window':window.testMedia})});
    const stop=t.stop.bind(t); Object.defineProperty(t,'stop',{value:()=>{if(t.readyState==='live')window.trackStops++;stop();}});
    const timer=setInterval(()=>{if(t.readyState==='ended'){clearInterval(timer);return;}ctx.fillStyle='#fff';ctx.fillRect(12,12,20,20);},30);
    window.testStreams++;return s;
  };
  Object.defineProperty(existing,'getDisplayMedia',{value:get,configurable:true});
  if(!navigator.mediaDevices)Object.defineProperty(navigator,'mediaDevices',{value:existing});
}"""
def png():
    raw=io.BytesIO(); metadata=PngImagePlugin.PngInfo();metadata.add_text('Comment','unique_synthetic_marker_not_for_transport')
    img=Image.new('RGB',(3072,1536),(190,40,20));img.paste((23,77,200),(512,512,1024,1024))
    img.save(raw,'PNG',pnginfo=metadata);return raw.getvalue()
def jpeg():
    raw=io.BytesIO(); Image.new('RGB',(120,80),(255,128,0)).save(raw,format='JPEG',comment=b'fixture-comment-not-for-transport');return raw.getvalue()
def file(name,mime,buf): return {'name':name,'mimeType':mime,'buffer':buf}
def wait_for(test):
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        if test(): return
        time.sleep(.01)
    assert test()
def run():
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);srv.daemon_threads=True;threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
      with sync_playwright() as p:
        options=dict(headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--disable-background-networking'])
        if os.environ.get('SKYPILOT_CHROMIUM'): options['executable_path']=os.environ['SKYPILOT_CHROMIUM']
        browser=p.chromium.launch(**options)
        ctx=browser.new_context(accept_downloads=True,locale='zh-CN'); pg=ctx.new_page()
        page_errors=[];external=[]
        pg.on('pageerror',lambda exc: page_errors.append(str(exc)));pg.on('dialog',lambda dlg:(ALERT.append(dlg.message),dlg.dismiss()))
        pg.on('request',lambda rq: external.append(rq.url) if rq.url.startswith(('http:','https:')) and not rq.url.startswith('http://127.0.0.1:'+str(srv.server_port)+'/') else None)
        pg.add_init_script('('+CAPTURE+')()'); pg.goto(f'http://127.0.0.1:{srv.server_port}/')
        # Exercise dynamic mounting when the module evaluates before the shell.
        pg.evaluate("document.querySelector('main').innerHTML='<section id=\"ai-assistant\" class=\"card ai-card\"><div class=\"ai-fields\"><div><textarea id=\"ai-task\"></textarea></div><div><textarea id=\"ai-source\"></textarea></div></div></section><details id=\"fixture-wrap\" class=\"card core-input-card\" open><summary>fixture vision</summary><section id=\"core-vision\"></section></details>'")
        pg.evaluate("""document.addEventListener('skypilot:ai-draft',e=>{const t=document.getElementById('ai-source');if(t.value)return;t.value=e.detail.text;e.preventDefault();})""")
        v=lambda key:pg.locator('#cv-'+key)
        expect(v('mode')).to_contain_text('fixture-vision'); assert not DATA
        v('file').set_input_files(file('private-name.png','image/png',png())); expect(v('image')).to_be_visible()
        expect(v('meta')).to_contain_text('2048 × 1024'); expect(v('review')).to_be_disabled()
        assert pg.evaluate('document.body.textContent.includes("private-name")') is False
        v('zoom').click();expect(v('image')).to_have_attribute('width','2048');v('zoom').click();expect(v('image')).to_have_attribute('width','480')
        inp='请整理便签。📌';v('task').fill(inp);v('review').click();expect(v('approval')).to_be_visible()
        expect(v('destination')).to_contain_text('本机模拟');expect(v('exact-task')).to_have_text(inp)
        # Synthetic JS click is not human consent. Cancellation also sends nothing.
        pg.evaluate("document.getElementById('cv-confirm').click()");v('back').click();assert not DATA
        v('review').click();expect(v('confirm')).to_be_enabled()
        # The actual preview encoded bytes must be exactly those sent.
        actual=v('image').get_attribute('src').split(',')[1];v('confirm').click();expect(v('output')).to_have_text(REPLY)
        assert len(DATA)==1 and DATA[0]==dict(task=inp,mime='image/png',base64=actual)
        sent=base64.b64decode(actual,validate=True); assert len(sent)<=1024**2 and b'unique_synthetic_marker' not in sent
        parsed=Image.open(io.BytesIO(sent)); assert parsed.size==(2048,1024) and parsed.convert('RGB').getpixel((18,18))==(190,40,20)
        assert not v('output').locator('img').count() and not ALERT
        expect(v('copy')).to_be_disabled();expect(v('download')).to_be_disabled()
        expect(v('draft')).to_be_disabled();v('checked').check();expect(v('copy')).to_be_enabled();expect(v('draft')).to_be_enabled()
        pg.locator('#ai-task').fill('保留旧任务');v('draft').click();expect(v('state')).to_contain_text('未覆盖');expect(pg.locator('#ai-source')).to_have_value('')
        pg.locator('#ai-task').fill('');pg.locator('#ai-source').fill('保留旧正文');v('draft').click();expect(pg.locator('#ai-source')).to_have_value('保留旧正文')
        pg.locator('#ai-source').fill('');v('draft').click();expect(pg.locator('#ai-source')).to_have_value('【本机模拟识图，未连接在线模型】\n'+REPLY);assert len(DATA)==1
        with pg.expect_download() as dl:v('download').click()
        assert dl.value.suggested_filename=='SkyPilot-识图建议.txt'
        assert Path(dl.value.path()).read_bytes()==REPLY.encode()
        v('clear').click();expect(v('image')).to_be_hidden();expect(v('output')).to_have_text('')
        # Wrong file and huge advertised dimensions both fail before preview.
        v('file').set_input_files(file('fake.png','image/png',b'plain text not a PNG file.'*4));expect(v('state')).to_contain_text('不是支持')
        bomb=bytearray(png());bomb[16:20]=struct.pack('>I',100000)
        v('file').set_input_files(file('invalid.png','image/png',bytes(bomb)));expect(v('state')).to_contain_text('解码上限')
        noisy=io.BytesIO();rng=random.Random(42); Image.frombytes('RGB',(1600,1200),rng.randbytes(1600*1200*3)).save(noisy,format='PNG')
        v('file').set_input_files(file('noise.png','image/png',noisy.getvalue()));expect(v('image')).to_be_visible()
        reduced=base64.b64decode(v('image').get_attribute('src').split(',')[1])
        reduced_size=Image.open(io.BytesIO(reduced)).size
        assert 0<len(reduced)<=1024*1024 and reduced_size[0]<1600 and reduced_size[1]<1200
        v('file').set_input_files(file('selected.jpeg','image/jpeg',jpeg()));expect(v('meta')).to_contain_text('image/jpeg')
        jp=base64.b64decode(v('image').get_attribute('src').split(',')[1]);assert b'fixture-comment' not in jp
        # Replace provider after human review; should fail closed. No additional image uploads.
        v('task').fill('合成问题');v('review').click();expect(v('approval')).to_be_visible()
        STATUS.update(provider='remote',protocol='chat-completions',inferenceUrl='https://fixture.invalid:8443/v1/chat/completions',audioUrl='',destination='fixture.invalid:8443',model='synthetic-vision')
        v('confirm').click();expect(v('state')).to_contain_text('模型设置已改变');expect(v('image')).to_be_hidden()
        expect(v('task')).to_have_value('');expect(v('approval')).to_be_hidden();assert len(DATA)==1
        # A changed route now clears the prior material; reselect and review explicitly.
        v('file').set_input_files(file('selected-again.png','image/png',png()));expect(v('image')).to_be_visible();v('task').fill('重新核对合成问题')
        v('review').click();expect(v('destination')).to_contain_text('fixture.invalid:8443');expect(v('destination')).to_contain_text('synthetic-vision')
        v('task').fill('新的问题');expect(v('approval')).to_be_hidden();assert len(DATA)==1
        # Cancel pending request; later success must not resurrect output/image/state.
        v('review').click();expect(v('confirm')).to_be_enabled();SLOW.clear();v('confirm').click()
        wait_for(lambda:len(DATA)==2);pg.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");SLOW.set()
        expect(v('image')).to_be_hidden();expect(v('task')).to_have_value('');expect(v('result')).to_be_hidden()
        # Fake media-device track. Real browser draws one frame and releases object before preview.
        pg.evaluate("window.testMedia='monitor'");v('shot').click();expect(v('state')).to_contain_text('整屏')
        assert pg.evaluate('trackStops===1&&testStreams===1')
        pg.evaluate("window.testMedia='browser'");v('shot').click();expect(v('state')).to_contain_text('标签页')
        assert pg.evaluate('trackStops===2&&testStreams===2')
        pg.evaluate("window.testMedia='window'");v('shot').click();expect(v('meta')).to_contain_text('共享已结束')
        assert pg.evaluate("trackStops===3&&testStreams===3&&lastPickerOptions.audio===false")
        assert len(DATA)==2;expect(v('meta')).to_contain_text('640 × 480');v('clear').click()
        pg.evaluate("window.testMedia='late'");v('shot').click();pg.wait_for_function("typeof window.releasePicker==='function'")
        pg.evaluate("document.dispatchEvent(new Event('skypilot:stop')); window.releasePicker()")
        pg.wait_for_function('trackStops===4&&testStreams===4');expect(v('image')).to_be_hidden()
        # Collapsing the pane revokes even a still-open native picker, without taking later pixels.
        pg.evaluate("delete window.releasePicker; window.testMedia='late'");v('shot').click()
        pg.wait_for_function("typeof window.releasePicker==='function'")
        pg.locator('#fixture-wrap > summary').click()
        pg.evaluate('window.releasePicker()');pg.wait_for_function('trackStops===5&&testStreams===5')
        pg.locator('#fixture-wrap > summary').click();expect(v('image')).to_be_hidden()
        assert len(DATA)==2 and not page_errors and not external and not ALERT
        # A replacement key with identical destination and model must invalidate all pixels.
        v('file').set_input_files(file('local.png','image/png',png()));expect(v('image')).to_be_visible()
        v('task').fill('未发送');v('review').click();expect(v('approval')).to_be_visible()
        STATUS['configurationRevision']+=1;v('confirm').click();expect(v('image')).to_be_hidden();expect(v('task')).to_have_value('')
        expect(v('approval')).to_be_hidden();assert len(DATA)==2
        # Capability false must still permit offline local preview.
        STATUS.update(provider='none',protocol='',inferenceUrl='',audioUrl='',model='',destination='',configured=False,visionSupported=False)
        v('refresh').click();expect(v('mode')).to_contain_text('未配置')
        v('file').set_input_files(file('local.png','image/png',png()));expect(v('image')).to_be_visible()
        v('task').fill('未启用');expect(v('review')).to_be_disabled();assert len(DATA)==2
        print(json.dumps({'browser':browser.version,'vision_requests_with_explicit_consent':len(DATA),
                          'external_requests':len(external),'page_errors':len(page_errors),'synthetic_window_tracks_released':5,
                          'sent_preview_dimensions':parsed.size,'high_entropy_reencoded':[reduced_size,len(reduced)],'sent_preview_bytes':len(sent),'txt_bytes':len(REPLY.encode()),
                          'result':'PASS'},ensure_ascii=False))
        ctx.close();browser.close()
    finally: SLOW.set();srv.shutdown();srv.server_close()
if __name__=='__main__': run()
