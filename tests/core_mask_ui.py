"""Real Chromium raster redaction on synthetic PNG/JPEG and synthetic window.
Offline, intercepted loopback OCR/model routes compare exact approved bytes. They do
not measure live OCR/model behavior. No real desktop, user data or live provider.
"""
import argparse,base64,io,json,os,random
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from core_vision_ui import CAPTURE
WEB=Path(__file__).resolve().parents[1]/'web';BASE='http://127.0.0.1:37489/'
PNG='image/png';JPEG='image/jpeg';ST={'ok':True,'provider':'remote','configured':True,'model':'fixture-vision',
    'destination':'fixture.invalid','protocol':'chat-completions','inferenceUrl':'https://fixture.invalid/v1/chat/completions','audioUrl':'','visionSupported':True,'configurationRevision':1}
SHELL='''<!doctype html><meta charset="utf-8"><meta name="skypilot-session" content="fixture">
<details id="wrap" open><summary>图像工作台</summary><section id="core-vision"></section></details>
<section id="ai-assistant"><textarea id="ai-task"></textarea><textarea id="ai-source"></textarea></section>
<script type="module" src="/core-vision.mjs"></script>'''
def image_source(noisy=False):
    b=io.BytesIO()
    if noisy:
        im=Image.frombytes('RGB',(850,820),random.Random(789).randbytes(850*820*3))
        im.save(b,'JPEG',quality=82)
        return {'name':'synthetic-noise.jpeg','mimeType':JPEG,'buffer':b.getvalue()}
    w,h=7,5;im=Image.new('RGBA',(w,h))
    for y in range(h):
        for x in range(w):
            im.putpixel((x,y),((17+x*34)%256,(31+y*35)%256,(81+x*13+y*7)%256,
                              [255,160,0,110,255,255,255][x]))
    im.save(b,'PNG');return {'name':'synthetic-private-label.png','mimeType':PNG,'buffer':b.getvalue()}
def unpack(url):
    pre,data=url.split(',',1);assert pre=='data:image/png;base64'
    raw=base64.b64decode(data,validate=True);return raw,Image.open(io.BytesIO(raw)).convert('RGBA')
def check_pixels(reference,actual,rects):
    assert actual.size==reference.size
    for y in range(reference.height):
        for x in range(reference.width):
            expected=(0,0,0,255) if any(a<=x<a+w and b<=y<b+h for a,b,w,h in rects) else reference.getpixel((x,y))
            assert actual.getpixel((x,y))==expected,(x,y,actual.getpixel((x,y)),expected)
def run():
    calls=[];assets=[];foreign=[];errors=[];unexpected=[];ai=[];ocr=[];checks=[]
    def route(r):
        req=r.request
        if not req.url.startswith(BASE):foreign.append(req.url);r.abort();return
        path=req.url[len(BASE):]
        if not path:r.fulfill(body=SHELL,content_type='text/html;charset=utf-8');return
        if path in ['core-vision.mjs','vision-mask.mjs','provider-route.mjs'] and req.method=='GET':
            assets.append(path);r.fulfill(body=(WEB/path).read_bytes(),content_type='text/javascript');return
        assert req.method=='POST' and req.header_value('x-skypilot-session')=='fixture'
        calls.append(path);body=req.post_data_json
        if path=='api/ai/status':assert body=={};r.fulfill(json=ST);return
        if path=='api/ocr/status':assert body=={};r.fulfill(json=dict(ok=True,available=True,languages=['eng'],reason=''));return
        if path=='api/ai/vision':
            assert set(body)=={'task','mime','base64'} and req.header_value('x-skypilot-ai-revision')=='1'
            ai.append(body);r.fulfill(json=dict(ok=True,provider='remote',suggestion=dict(text='synthetic reviewed reply')));return
        if path=='api/ocr/read':
            assert set(body)=={'mime','base64','language'};ocr.append(body)
            r.fulfill(json=dict(ok=True,provider='local-ocr',language=body['language'],text='synthetic OCR receipt'));return
        unexpected.append(path);r.abort()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--no-proxy-server','--disable-background-networking','--disable-dev-shm-usage'])
        c=b.new_context(service_workers='block');p=c.new_page();p.set_default_timeout(4000);c.route('**/*',route)
        p.on('pageerror',lambda e:errors.append(str(e)));p.add_init_script('('+CAPTURE+')()')
        p.add_init_script("""(()=>{const old=HTMLCanvasElement.prototype.toBlob;
         HTMLCanvasElement.prototype.toBlob=function(cb,type,...args){
           if(window.holdMask&&type==='image/png'){
              return old.call(this,b=>{window.releaseMask=()=>cb(b)},type,...args);
           } return old.call(this,cb,type,...args);
         };
         const f=window.fetch.bind(window);window.fetch=async (...args)=>{const response=await f(...args);
           if(args[0]===window.pauseRead){const j=await response.json();await new Promise(r=>window.releaseRead=r);
             return new Response(JSON.stringify(j),{status:200,headers:{'content-type':'application/json'}});}
           return response;};
        })()""")
        p.goto(BASE,wait_until='networkidle');v=lambda id:p.locator('#cv-'+id)
        def pick(noisy=False):v('file').set_input_files(image_source(noisy));expect(v('image')).to_be_visible()
        def start():v('mask-start').click();expect(v('mask-x')).to_be_enabled();expect(v('mask-editor')).to_be_visible()
        def rect(x,y,w,h):
            for key,value in zip(('x','y','w','h'),(x,y,w,h)):v('mask-'+key).fill(str(value))
        def add(r):rect(*r);v('mask-add').click()
        def ready():expect(v('mask-confirm')).to_be_enabled()
        def read_ocr():
            v('ocr-status').click();v('ocr-language').select_option('eng');v('ocr-read').click();expect(v('ocr-output')).to_have_text('synthetic OCR receipt')
        def note(n,condition=True):
            if not condition:raise AssertionError(n)
            checks.append(n)
        pick();original=v('image').get_attribute('src');_,reference=unpack(original)
        note('ordinary selection does not load optional editor/send image','vision-mask.mjs' not in assets and not ai and not ocr)
        v('task').fill('synthetic task');v('review').click();expect(v('approval')).to_be_visible()
        v('ocr').locator('summary').click();read_ocr();note('old OCR receipt and remote approval present before edit',ocr[0]['base64']==original.split(',')[1])
        start();expect(v('approval')).to_be_hidden();expect(v('ocr-output')).to_have_text('')
        expect(v('review')).to_be_disabled();expect(v('ocr-status')).to_be_disabled();expect(v('mask-confirm')).to_be_disabled()
        v('confirm').evaluate('e=>e.click()')
        note('entering editor revokes old approval and result before any new pixels are accepted',not ai and len(ocr)==1)
        rect('1.5',0,1,1);expect(v('mask-add')).to_be_disabled()
        rect(6,4,2,1);expect(v('mask-add')).to_be_disabled();v('mask-clear-fields').click()
        note('fractional and out-of-bounds fields refused, no clipping or hidden defaults')
        r1=(1,1,3,2);r2=(3,2,4,3)
        add(r1);ready();raw1,pix=unpack(v('image').get_attribute('src'));check_pixels(reference,pix,[r1])
        v('zoom').click();expect(v('image')).to_have_attribute('width','7');v('zoom').click()
        add(r2);ready();data,actual=unpack(v('image').get_attribute('src'));check_pixels(reference,actual,[r1,r2])
        note('real decoded PNG fully opaque selected pixels, every other RGBA byte identical, overlaps + final corner',actual.getpixel((6,4))==(0,0,0,255))
        v('mask-undo').click();ready();_,unmasked_last=unpack(v('image').get_attribute('src'));check_pixels(reference,unmasked_last,[r1])
        add(r2);ready();v('mask-x').fill('4');expect(v('mask-confirm')).to_be_disabled()
        v('mask-clear-fields').click();ready();v('mask-confirm').evaluate('e=>e.click()')
        expect(v('review')).to_be_disabled();expect(v('mask-editor')).to_be_visible()
        approved=v('image').get_attribute('src');v('mask-confirm').click();expect(v('mask-editor')).to_be_hidden()
        assert v('image').get_attribute('src')==approved and approved!=original
        note('undo re-rasterizes pixels; pending fields and synthetic confirmation cannot accept stale preview',not ai and len(ocr)==1)
        read_ocr();v('review').click();expect(v('approval')).to_be_visible();v('confirm').click();expect(v('output')).to_have_text('synthetic reviewed reply')
        payload=approved.split(',')[1]
        note('same exact confirmed PNG bytes used by separate trusted OCR and model actions',
             ai==[{'task':'synthetic task','mime':PNG,'base64':payload}] and ocr[-1]=={'language':'eng','mime':PNG,'base64':payload})
        start();add((0,0,1,1));ready();v('mask-undo').click();expect(v('image')).to_be_hidden()
        expect(v('mask-confirm')).to_be_disabled();v('mask-cancel').click();expect(v('image')).to_be_hidden()
        expect(v('review')).to_be_disabled();note('removing all masks/cancel never restores unmasked input')
        for action in ('stop','replace','close','provider'):
            pick();start();p.evaluate("window.holdMask=true;delete window.releaseMask")
            add((0,0,1,1));p.wait_for_function("typeof releaseMask==='function'")
            p.evaluate('window.holdMask=false')
            if action=='stop':p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
            elif action=='provider':p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
            elif action=='close':p.locator('#wrap > summary').click()
            else:pick(noisy=True)
            p.evaluate('releaseMask()');p.wait_for_timeout(70)
            if action=='close':p.locator('#wrap > summary').click()
            expect(v('mask-editor')).to_be_hidden()
            if action=='replace':expect(v('meta')).to_contain_text('image/jpeg')
            else:expect(v('image')).to_be_hidden()
        note('Stop, replacing image, closing card and provider change all reject a late real PNG encoder result')
        pick(noisy=True);expect(v('meta')).to_contain_text('image/jpeg');start();add((0,0,1,1))
        expect(v('mask-state')).to_contain_text('1 MiB');expect(v('image')).to_be_hidden()
        assert not v('image').get_attribute('src');expect(v('mask-confirm')).to_be_disabled()
        expect(v('ocr-status')).to_be_disabled();expect(v('review')).to_be_disabled()
        add((0,0,850,820));ready();small,complete=unpack(v('image').get_attribute('src'))
        assert complete.size==(850,820) and complete.getextrema()==((0,0),(0,0),(0,0),(255,255))
        v('mask-confirm').click()
        note('real noisy JPEG -> >1MiB PNG rejected without source fallback; explicit full-cover succeeds at original size',len(small)<=1024*1024)
        v('clear').click();v('shot').click();expect(v('meta')).to_contain_text('共享已结束');assert p.evaluate('trackStops===1')
        start();add((0,0,10,10));ready();window_bytes,win_image=unpack(v('image').get_attribute('src'))
        assert win_image.size==(640,480) and win_image.getpixel((9,9))==(0,0,0,255)
        v('mask-confirm').click()
        note('one synthetic window frame can be raster-masked without reacquiring screen share',p.evaluate('trackStops===1&&testStreams===1'))
        # The original was independently sent before redacting. A delayed, already-authorized
        # reply must not repopulate the old OCR/model result once the editor is entered.
        for kind in ('ocr','model'):
            pick()
            path='/api/ocr/read' if kind=='ocr' else '/api/ai/vision'
            p.evaluate('path=>{window.pauseRead=path;delete window.releaseRead}',path)
            if kind=='ocr':
                v('ocr-status').click();v('ocr-language').select_option('eng');v('ocr-read').click()
            else:
                v('task').fill('synthetic delayed request');v('review').click();v('confirm').click()
            p.wait_for_function("typeof releaseRead==='function'");start()
            p.evaluate('window.pauseRead=null;window.releaseRead()');p.wait_for_timeout(80)
            expect(v('ocr-output')).to_have_text('');expect(v('output')).to_have_text('')
            expect(v('review')).to_be_disabled();expect(v('ocr-status')).to_be_disabled()
            v('mask-cancel').click()
        note('late original model/OCR replies discarded while editing; no claim that prior transmissions can be recalled')
        note('no remote endpoint, page error or unasked action',not foreign and not errors and not unexpected and len(ai)==2 and len(ocr)==3)
        c.close();b.close();return {'result':'pass','chromium':b.version,'groups':len(checks),'checks':checks,
            'referencePixels':reference.width*reference.height,'overlapOutputBytes':len(data),'noiseRecoverySize':complete.size,
            'fullOpaquePngBytes':len(small),'syntheticWindowPngBytes':len(window_bytes),
            'externalRequests':len(foreign),'actualRemoteProviderCalls':0,'uncaughtErrors':errors}
def service_run(cmd):
    from ai_acceptance import running
    with sync_playwright() as pw,running(cmd,{'SKYPILOT_AI_MODE':'mock'}) as s:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--no-proxy-server','--disable-background-networking'])
        c=b.new_context(service_workers='block');p=c.new_page();out=[];errors=[];bodies=[];helper=[]
        def guard(route):
            request=route.request
            if not request.url.startswith(s.url+'/'):out.append(request.url);route.abort();return
            if request.url.endswith('/api/ai/vision'):bodies.append(request.post_data_json)
            if request.url.endswith('/vision-mask.mjs'):helper.append(request.url)
            route.continue_()
        c.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(s.url,wait_until='networkidle');p.locator('#core-vision-wrap > summary').click();v=lambda k:p.locator('#cv-'+k)
        v('file').set_input_files(image_source());expect(v('image')).to_be_visible();_,original=unpack(v('image').get_attribute('src'))
        v('mask-start').click();expect(v('mask-x')).to_be_enabled()
        shape=(2,1,5,4)
        for k,val in zip('xywh',shape):v('mask-'+k).fill(str(val))
        v('mask-add').click();expect(v('mask-confirm')).to_be_enabled();url=v('image').get_attribute('src')
        raw,actual=unpack(url);check_pixels(original,actual,[shape]);assert len(helper)==1 and not bodies
        v('mask-confirm').click();expect(v('mask-editor')).to_be_hidden()
        v('task').fill('synthetic note');v('review').click()
        with p.expect_response(lambda r:r.url.endswith('/api/ai/vision')) as result:v('confirm').click()
        assert result.value.status==200,result.value.text()
        j=result.value.json();assert j.get('ok') is True and j.get('provider')=='mock'
        expect(v('output')).to_have_text(j['suggestion']['text'])
        assert bodies==[{'task':'synthetic note','mime':PNG,'base64':url.split(',')[1]}] and not out and not errors
        p.locator('#stop').click();expect(v('image')).to_be_hidden();expect(v('output')).to_have_text('')
        c.close();b.close();return {'mode':'actual compiled HTTP application with built-in mock model; no response interception',
            'chromium':b.version,'realHelperRequests':len(helper),'exactMaskedImageRequests':len(bodies),
            'decodedPixelsVerified':actual.width*actual.height,'maskedPngBytes':len(raw),'actualRemoteCalls':0,'pageErrors':0}
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--service',nargs='+');args=a.parse_args()
    print(json.dumps(service_run(args.service) if args.service else run(),ensure_ascii=False,indent=2))
