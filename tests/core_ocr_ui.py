"""Chromium UI evidence. Synthetic data, no external endpoints or clipboard writes.
Default: real image normalization, production UI and English Tesseract over an intercepted
test transport; failure/race replies are simulated. --service CMD [ARGS] targets the real
published HTTP service, with no API interception, and accepts its real availability gate.
Optional runtime test depends on Python Playwright, Pillow, a system font, Chromium;
default positive recognition uses system Tesseract 5 plus eng.traineddata. Chinese cases
use explicitly marked fixtures unless --fixture-cjk-data provides pinned official test data.
This option never applies to the packaged service or modifies its trust gate.
"""
import argparse, base64, hashlib, io, json, os, re, subprocess
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image, ImageDraw, ImageFont, PngImagePlugin
from playwright.sync_api import expect, sync_playwright

WEB=Path(__file__).resolve().parents[1]/'web'
BASE='http://127.0.0.1:39871/'
AI_STATUS=dict(ok=True,protocol='',inferenceUrl='',audioUrl='',configured=False,provider='none',model='',destination='',configurationRevision=1,visionSupported=False)
SENTENCES=['Team notes', 'Review final draft by Friday', 'Owner: Alice']
TESS='/usr/bin/tesseract'
DATA='/usr/share/tesseract-ocr/5/tessdata'
META='synthetic metadata, not agreed input'
CHINESE={'chi_sim':['周五复核封面','小林确认会议时间','完成后更新记录'],
    'chi_tra':['週五複核封面','小林確認會議時間','完成後更新記錄']}
PINS={'chi_sim':'a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730',
      'chi_tra':'529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b'}
def synthetic_png(language='eng'):
    img=Image.new('RGB',(750,240),'white');d=ImageDraw.Draw(img)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',34)
    if language in CHINESE:
        font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',34,index=2 if language=='chi_sim' else 3)
    for i,line in enumerate(CHINESE.get(language,SENTENCES)):d.text((32,20+64*i),line,font=font,fill='black')
    out=io.BytesIO();meta=PngImagePlugin.PngInfo();meta.add_text('Comment',META)
    img.save(out,'PNG',pnginfo=meta);return out.getvalue()
def image_payload(language='eng'):
    return {'name':'synthetic-private-name.png','mimeType':'image/png','buffer':synthetic_png(language)}
def browser(pw):
    return pw.chromium.launch(headless=True,executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
def synthetic_route_test(b,cjk_test_data=None):
    if cjk_test_data:
        cjk_test_data=Path(cjk_test_data).resolve()
        for lang,pin in PINS.items():
            assert hashlib.sha256((cjk_test_data/(lang+'.traineddata')).read_bytes()).hexdigest()==pin
    html=(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','fixture')
    html=re.sub(r'<script[^>]*src="/(?!(?:ai-assistant|core-vision)\.mjs")[^"]+"[^>]*></script>','',html)
    c=b.new_context(service_workers='block',locale='zh-CN');p=c.new_page()
    p.set_default_timeout(5000)
    checks=[];outside=[];errors=[];extras=[];posts=[];reads=[];calls=[]
    cjk_outputs={}
    state=dict(available=False,lang=['eng'],reply=None,code=200)
    def safe(route):
        r=route.request
        if not r.url.startswith(BASE):outside.append(r.url);route.abort();return
        key=r.url[len(BASE):]
        if key=='':route.fulfill(body=html,content_type='text/html;charset=utf-8');return
        if r.method=='GET' and key in {'core-vision.mjs','ai-assistant.mjs','local-file-label.mjs','provider-route.mjs','quote-locator.mjs','ai-assistant.css','styles.css','local-text.css','task-palette.css','core-hub.css'}:
            route.fulfill(body=(WEB/key).read_bytes(),content_type='text/javascript' if key.endswith('.mjs') else 'text/css');return
        assert r.method=='POST' and r.header_value('x-skypilot-session')=='fixture'
        body=r.post_data_json;posts.append(key)
        if key=='api/ai/status':
            assert body=={};route.fulfill(json=AI_STATUS);return
        if key=='api/ocr/status':
            assert body=={} and not r.header_value('x-skypilot-ai-revision')
            route.fulfill(json={'ok':True,'available':state['available'],'languages':state['lang'] if state['available'] else [],'reason':''});return
        if key=='api/ocr/read':
            assert set(body)=={'mime','base64','language'} and not r.header_value('x-skypilot-ai-revision')
            l=body['language'];assert body['mime']=='image/png' and l in state['lang'] and l in ('eng','chi_sim','chi_tra')
            pixels=base64.b64decode(body['base64'],validate=True);assert META.encode() not in pixels
            reads.append(body);defaults=dict(ok=True,provider='local-ocr',language=l)
            if state['code']!=200:route.fulfill(status=state['code'],json=dict(ok=False,error='synthetic'));return
            if state['reply'] is not None:route.fulfill(json={**defaults,**state['reply']});return
            # Test-only driver with fixed args. No disk input, no service options or fallback.
            if l in CHINESE and not cjk_test_data:
                result='\n'.join(CHINESE[l]);cjk_outputs[l]={'mode':'fixed synthetic reply','text':result}
                route.fulfill(json={**defaults,'text':result});return
            result=subprocess.run([TESS,'stdin','stdout','--tessdata-dir',DATA if l=='eng' else str(cjk_test_data),'-l',l,'--psm','6'],
                cwd='/',env={'LC_ALL':'C','OMP_THREAD_LIMIT':'1'},input=pixels,stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,timeout=8,check=True).stdout.decode('utf-8').rstrip('\r\n\f')
            calls.append(l)
            if l in CHINESE:cjk_outputs[l]={'mode':'real Tesseract on normalized synthetic pixels','text':result,'expected':CHINESE[l]}
            route.fulfill(json={**defaults,'text':result});return
        extras.append(key);route.abort()
    c.route('**/*',safe);p.on('pageerror',lambda e:errors.append(str(e)))
    p.add_init_script("""(()=>{
      window.copied=[]; Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{window.copied.push(s)}}});
      const f=window.fetch.bind(window);window.fetch=async (...a)=>{const res=await f(...a);
        if(a[0]===window.pausePath){const json=await res.json();await new Promise(r=>window.releaseOcr=r);return {ok:true,json:async()=>json};}
        return res;};
    })()""")
    p.goto(BASE,wait_until='networkidle')
    el=lambda k:p.locator('#cv-'+k)
    def pane():p.locator('#core-vision-wrap > summary').click()
    def drawer():p.locator('#cv-ocr > summary').click()
    def pick(l='eng'):el('file').set_input_files(image_payload(l));expect(el('image')).to_be_visible()
    def probe():el('ocr-status').click()
    def choose(l='eng'):el('ocr-language').select_option(l);expect(el('ocr-destination')).to_contain_text('('+l+')')
    def ok(label,cond=True):
        if not cond:raise AssertionError(label)
        checks.append(label)
    pane();drawer();expect(el('ocr-status')).to_be_disabled();pick()
    expect(el('ocr-status')).to_be_enabled();expect(el('ocr-read')).to_be_hidden()
    ok('zero OCR or inference before explicit click, including upon file selection',set(posts)=={'api/ai/status'})
    probe();expect(el('ocr-state')).to_contain_text('没有可用');expect(el('ocr-read')).to_be_hidden()
    expect(el('image')).to_be_visible()
    ok('missing engine retains local preview; no fallback',not reads)
    state.update(available=True,lang=['chi_sim','eng','bogus','eng']);probe()
    expect(el('ocr-language').locator('option')).to_have_count(3);expect(el('ocr-language')).to_have_value('')
    expect(el('ocr-read')).to_be_disabled();choose()
    expect(el('ocr-destination')).to_contain_text('750 × 240');expect(el('ocr-source')).to_be_hidden()
    el('ocr-read').evaluate('e=>e.click()')
    ok('only server-confirmed supported language offered, programmatic click cannot submit',not reads)
    displayed=el('image').get_attribute('src').split(',')[1]
    el('ocr-read').click();expect(el('ocr-output')).to_have_text('\n'.join(SENTENCES));expect(el('ocr-source')).to_contain_text('本机 OCR')
    ok('actual English OCR from exact normalized preview via local test transport',
       len(calls)==1 and reads[-1]=={'mime':'image/png','base64':displayed,'language':'eng'})
    expect(el('ocr-copy')).to_be_disabled();expect(el('ocr-draft')).to_be_disabled()
    el('ocr-checked').check();el('ocr-copy').click()
    ok('copy only after manual review, synthetic clipboard',p.evaluate('window.copied')==['\n'.join(SENTENCES)])
    p.locator('#ai-task').fill('existing task');el('ocr-draft').click();expect(el('ocr-state')).to_contain_text('未覆盖')
    p.locator('#ai-task').fill('');p.locator('#ai-source').fill('existing source');el('ocr-draft').click()
    expect(p.locator('#ai-source')).to_have_value('existing source');p.locator('#ai-source').fill('')
    el('ocr-draft').click();expect(p.locator('#ai-source')).to_have_value('\n'.join(SENTENCES))
    ok('handoff to actual text UI does not overwrite either draft field and never sends',not extras and len(reads)==1)
    state['reply']={'text':'<button>DON\'T CLICK</button>'};el('ocr-read').click()
    expect(el('ocr-output')).to_have_text(state['reply']['text']);expect(el('ocr-output').locator('button')).to_have_count(0)
    ok('result treated as inert plain text, new reply needs fresh review',not el('ocr-checked').is_checked())
    state['reply']={'text':''};el('ocr-read').click()
    expect(el('ocr-state')).to_contain_text('没有识别到');expect(el('ocr-result')).to_be_hidden();ok('empty OCR not reported as a finding')
    for bad in [{'text':'x','provider':'mock'},{'text':'x','language':'chi_sim'},{'text':'x\u202e'},
                {'text':'界'*10923}]:
        state['reply']=bad;el('ocr-read').click();expect(el('ocr-state')).to_contain_text('未返回有效文字')
        expect(el('ocr-result')).to_be_hidden()
    ok('wrong provider, wrong language, bidi control and UTF-8 over limit all rejected')
    state['reply']={'text':'a'*32768};el('ocr-read').click();expect(el('ocr-output')).to_have_text('a'*32768)
    el('ocr-checked').check();expect(el('ocr-copy')).to_be_enabled();expect(el('ocr-draft')).to_be_disabled()
    ok('32 KiB result kept complete; too-long handoff never truncates')
    for code,msg in [(413,'超过限制'),(422,'无法识读'),(429,'正忙'),(408,'超时'),(503,'不可用')]:
        state['code']=code;before=len(reads);el('ocr-read').click();expect(el('ocr-state')).to_contain_text(msg)
        expect(el('ocr-result')).to_be_hidden();assert len(reads)==before+1
    ok('size/empty/timeout/busy/unavailable errors are bounded, zero automatic retry')
    state.update(reply={'text':'stale OCR result'},code=200)
    # Hold a resolved transport response in memory. This intentionally ignores abort so the
    # application must discard stale results even when abort alone cannot stop completion.
    def hold(key):
        p.evaluate('path=>{window.pausePath=path;delete window.releaseOcr}',key)
    def release():
        p.evaluate('()=>{window.pausePath=null;window.releaseOcr()}');p.wait_for_timeout(50)
    probe();choose();hold('/api/ocr/read');el('ocr-read').click();p.wait_for_function("typeof releaseOcr==='function'")
    drawer();release();drawer();expect(el('ocr-output')).to_have_text('');expect(el('ocr-read')).to_be_hidden()
    ok('closing OCR while recognizer pending discards late result but leaves image',el('image').is_visible())
    probe();choose();hold('/api/ocr/read');el('ocr-read').click();p.wait_for_function("typeof releaseOcr==='function'")
    p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))");release()
    expect(el('image')).to_be_hidden();expect(el('ocr-result')).to_be_hidden();expect(p.locator('#ai-source')).to_have_value('')
    ok('provider change clears stale image, result, and transferred text source')
    pick();hold('/api/ocr/status');probe();p.wait_for_function("typeof releaseOcr==='function'")
    p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");release();expect(el('ocr-read')).to_be_hidden();expect(el('image')).to_be_hidden()
    ok('stop discards pending capability reply, no implicit read')
    pick();probe();choose();el('ocr-read').click();expect(el('ocr-result')).to_be_visible()
    pick();expect(el('ocr-result')).to_be_hidden();expect(el('ocr-read')).to_be_hidden()
    pane();pane();expect(el('image')).to_be_hidden()
    ok('new image invalidates OCR results/review; closing main image panel clears image')
    # A capability list may contain no English. Unknown and unavailable language IDs
    # never become options. A true status with unknown-only identifiers cannot unlock read.
    state.update(available=True,lang=['osd','../../bad']);pick();probe()
    expect(el('ocr-read')).to_be_hidden();expect(el('ocr-state')).to_contain_text('没有可用')
    ok('unknown-only capability yields no language and no OCR action')
    for lang_id,other in [('chi_sim','chi_tra'),('chi_tra','chi_sim')]:
        pick(lang_id);state.update(available=True,lang=[lang_id,'future',lang_id],reply=None,code=200)
        probe();expect(el('ocr-language')).to_have_value('');expect(el('ocr-read')).to_be_disabled()
        # Blank selection/disabled read are already true during a capability
        # probe. Wait for the actual asynchronous language list, not old UI.
        expect(el('ocr-language').locator('option[value="'+lang_id+'"]')).to_have_count(1)
        expect(el('ocr-language').locator('option')).to_have_count(2)
        assert el('ocr-language').locator('option').evaluate_all('oo=>oo.map(o=>o.value)')==['',lang_id]
        choose(lang_id);before=len(reads);el('ocr-read').click()
        expect(el('ocr-source')).to_contain_text(lang_id);out=el('ocr-output').text_content()
        assert out==cjk_outputs[lang_id]['text'] and len(reads)==before+1
        assert reads[-1]=={'mime':'image/png','language':lang_id,'base64':el('image').get_attribute('src').split(',')[1]}
        assert sum(w in out.replace(' ','') for w in CHINESE[lang_id])>=1,out
        ok(lang_id+' works without eng, exact chosen language/pixels; text is shown without silent correction')
    # Genuine user may choose B while a read of A is pending. The late A result
    # cannot be attributed to B. No implicit read (or fallback) is allowed.
    state.update(lang=['chi_tra','eng','chi_sim'],reply={'text':'STALE LANGUAGE'})
    probe();choose('chi_sim');hold('/api/ocr/read');el('ocr-read').click()
    p.wait_for_function("typeof releaseOcr==='function'");before=len(reads)
    choose('chi_tra');release()
    expect(el('ocr-result')).to_be_hidden();expect(el('ocr-destination')).to_contain_text('繁体中文 (chi_tra)')
    assert len(reads)==before
    # A value changed without a matching review event must not silently submit a different language.
    el('ocr-language').evaluate("e=>e.value='eng'");el('ocr-read').click();assert len(reads)==before
    choose('chi_tra');state['reply']={'text':'覆核稿','language':'chi_sim'};el('ocr-read').click()
    expect(el('ocr-state')).to_contain_text('未返回有效文字');expect(el('ocr-output')).to_have_text('')
    ok('changed-language late reply, silent unreviewed change, and mismatched response fail closed')
    state.update(code=503,reply=None);el('ocr-read').click()
    expect(el('ocr-review')).to_be_hidden();expect(el('ocr-state')).to_contain_text('不会更换语言')
    ok('vanished language engine clears stale options and does not automatically recheck/switch')
    ok('zero page errors, other action requests, external requests',not errors and not extras and not outside)
    c.close();return {'mode':'intercepted synthetic transport','realEngineRuns':len(calls),'realEngineLanguages':calls,'englishEngineResult':SENTENCES,'chineseEvidence':cjk_outputs,
        'checks':checks,'count':len(checks),'externalRequests':len(outside),'unexpectedPosts':len(extras),'pageErrors':len(errors)}

def release_test(b,cmd):
    from ai_acceptance import running
    with running(cmd,{}) as service:
        c=b.new_context(service_workers='block',locale='zh-CN');p=c.new_page();calls=[];foreign=[];errors=[]
        def safe(route):
            url=route.request.url
            if not url.startswith(service.url+'/'):foreign.append(url);route.abort();return
            if route.request.method=='POST':calls.append(urlsplit(url).path)
            route.continue_()
        c.route('**/*',safe);p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(service.url,wait_until='networkidle');p.locator('#core-vision-wrap > summary').click()
        p.locator('#cv-file').set_input_files(image_payload());expect(p.locator('#cv-image')).to_be_visible()
        p.locator('#cv-ocr > summary').click()
        assert not any(i.startswith('/api/ocr/') for i in calls)
        with p.expect_response(lambda r:r.url.endswith('/api/ocr/status')) as pending:p.locator('#cv-ocr-status').click()
        s=pending.value.json();assert s.get('ok') is True and isinstance(s.get('available'),bool)
        tested_language=None
        if s['available']:
            ls=s['languages'];assert ls and all(i in ('eng','chi_sim','chi_tra') for i in ls)
            tested_language=ls[0];expect(p.locator('#cv-ocr-read')).to_be_disabled()
            if tested_language!='eng':
                p.locator('#cv-file').set_input_files(image_payload(tested_language));p.locator('#cv-ocr-status').click()
            p.locator('#cv-ocr-language').select_option(tested_language)
            with p.expect_response(lambda r:r.url.endswith('/api/ocr/read')) as read:p.locator('#cv-ocr-read').click()
            assert read.value.status==200
            j=read.value.json();assert j['provider']=='local-ocr' and j['language']==tested_language and j['text'].strip()
            if tested_language=='eng':assert j['text']=='\n'.join(SENTENCES)
            else:assert any(x in j['text'].replace(' ','') for x in CHINESE[tested_language])
            expect(p.locator('#cv-ocr-output')).to_have_text(j['text'])
            p.locator('#cv-ocr-checked').check();p.locator('#cv-ocr-draft').click()
            expect(p.locator('#ai-source')).to_have_value(j['text'])
        else:
            expect(p.locator('#cv-ocr-state')).to_contain_text('没有可用');expect(p.locator('#cv-ocr-read')).to_be_hidden()
            assert '/api/ocr/read' not in calls
        p.locator('#stop').click();expect(p.locator('#cv-image')).to_be_hidden()
        assert not errors and not foreign and not any(i in calls for i in ('/api/ai/vision','/api/ai/suggest','/api/ai/transcribe'))
        c.close();return {'mode':'actual application HTTP endpoints','productionAvailable':s['available'],
            'actualProductionRecognition':s['available'],'testedLanguage':tested_language,'statusRequests':calls.count('/api/ocr/status'),
            'explicitReadRequests':calls.count('/api/ocr/read'),'noRemoteFallback':True,'externalRequests':0,'pageErrors':0}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service',nargs='+',help='Release executable, or dotnet and path to published DLL')
    parser.add_argument('--fixture-cjk-data',help='test only: directory with pinned official chi_sim and chi_tra fixtures; never passed to release')
    args=parser.parse_args();assert not(args.service and args.fixture_cjk_data)
    with sync_playwright() as pw:
        b=browser(pw);report=release_test(b,args.service) if args.service else synthetic_route_test(b,args.fixture_cjk_data)
        print(json.dumps({'chromium':b.version,**report},indent=2,ensure_ascii=False));b.close()
