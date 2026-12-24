"""Offline Chromium tests for selected-slide-text workflow. Service mode: real
loopback compiled program, ordinary python-pptx synthetic file, no external AI.
The fixture transport used in normal mode does not test a real PPTX parser."""
import argparse,base64,io,json,re
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from core_document_ui_verified import WEB,BASE,STATUS,base_reply,fixture as word_fixture,options
PPT='/api/pptx/read';DOC='/api/docx/read'
MIME='application/vnd.openxmlformats-officedocument.presentationml.presentation'
FIRST='合成：准备下周内容';SECOND='周五回看预告片 🌿';HIDDEN='临时撤下的草案';NOTE='演讲者私下备注';NEAR='核对片头，不要带入这行'
BODY=FIRST+'\n\n'+SECOND+'\n'+NEAR
def presentation():
    from pptx import Presentation
    from pptx.util import Inches
    r=Presentation()
    for lines,hidden in [([SECOND,NEAR],False),([HIDDEN],True),([FIRST],False)]:
        s=r.slides.add_slide(r.slide_layouts[6])
        if hidden:s._element.set('show','0')
        frame=s.shapes.add_textbox(Inches(1),Inches(1),Inches(6),Inches(2)).text_frame
        frame.text='\n'.join(lines);s.notes_slide.notes_text_frame.text=NOTE
    slides=r.slides._sldIdLst
    slides.insert(0,slides[-1])
    out=io.BytesIO();r.save(out);return out.getvalue()
def file(data,name='会前介绍.pptx',mime=MIME):return dict(name=name,mimeType=mime,buffer=data)
def response():return dict(ok=True,text=BODY,slides=2,hiddenSlides=1,paragraphs=3,provider='local-pptx',limitations=['只读可见页支持的正文，不渲染，不读取备注。'])
def select_line(p,el):
    el('line-panel').locator('summary').click()
    # Real keyboard into the two numeric controls; do not programmatically set the textarea range.
    for box in (el('line-start'),el('line-end')):
        box.focus();p.keyboard.type('3')
    el('stage-lines').click();expect(el('excerpt')).to_have_text(SECOND)
def fake(b,data):
    html=(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','fixture-only')
    html=re.sub(r'<script[^>]*src="/(?!(?:ai-assistant|core-document)\.mjs")[^"]+"[^>]*></script>','',html)
    c=b.new_context(locale='zh-CN',service_workers='block');p=c.new_page();p.set_default_timeout(4500)
    errors=[];foreign=[];other=[];posts=[];sent=[];download=[];checks=[]
    state={'response':response(),'status':200}
    def route(rt):
        q=rt.request
        if not q.url.startswith(BASE):foreign.append(q.url);rt.abort();return
        k='/'+q.url[len(BASE):]
        if k=='/':rt.fulfill(body=html,content_type='text/html;charset=utf-8');return
        if q.method=='GET' and k in ['/core-document.mjs','/local-file-label.mjs','/core-checklist-state.mjs','/ai-assistant.mjs','/provider-route.mjs','/quote-locator.mjs','/ai-assistant.css','/core-hub.css','/styles.css','/local-text.css','/task-palette.css']:
            rt.fulfill(body=(WEB/k[1:]).read_bytes(),content_type='text/css' if k.endswith('css') else 'text/javascript');return
        if q.method=='POST' and q.header_value('x-skypilot-session')=='fixture-only':
            posts.append(k)
            if k=='/api/ai/status':rt.fulfill(json=STATUS);return
            if k in [PPT,DOC]:
                j=q.post_data_json;assert set(j)=={'base64'}
                assert q.header_value('x-skypilot-ai-revision') is None
                sent.append((k,base64.b64decode(j['base64'],validate=True)))
                rt.fulfill(status=state['status'],json=state['response']);return
        other.append(k);rt.abort()
    c.route('**/*',route);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:download.append(True))
    p.add_init_script("""(()=>{
      const o=FileReader.prototype.readAsDataURL;window.reads=0;
      FileReader.prototype.readAsDataURL=function(f){window.reads++;return o.call(this,f)};
      window.events=[];document.addEventListener('skypilot:ai-draft',e=>events.push(e.detail));
      const f=fetch.bind(window);window.fetch=async(u,opts)=>{const r=await f(u,opts);
        if(window.hold===u){const body=await r.text();await new Promise(go=>window.release=go);
          return new Response(body,{status:r.status,headers:{'Content-Type':'application/json'}})}return r}
    })()""")
    p.goto(BASE,wait_until='networkidle');p.locator('#core-document-wrap > summary').click();el=lambda k:p.locator('#cd-'+k)
    def pick(name='会前介绍.pptx'):el('file').set_input_files(file(data,name))
    def extract():el('extract').click();expect(el('body')).to_be_visible()
    def fail():el('extract').click();expect(el('state')).to_contain_text('未得到可验证');expect(el('result')).to_be_hidden();expect(el('body')).to_have_value('')
    def check(s,ok=True):assert ok,s;checks.append(s)
    pick('个人复核.PPTX');expect(el('file-meta')).to_contain_text('个人复核.PPTX');expect(el('file-meta')).to_contain_text('PowerPoint')
    el('extract').evaluate('e=>e.click()');check('choosing + untrusted click reads/uploads nothing',not sent and p.evaluate('reads')==0)
    extract();expect(el('body')).to_have_value(BODY);expect(el('body')).to_have_attribute('readonly','')
    expect(el('stats')).to_contain_text('可见幻灯片 2');expect(el('stats')).to_contain_text('已跳过隐藏幻灯片 1')
    expect(el('stats')).to_contain_text('正文段落 3')
    check('fixed local PPTX endpoint, exact selected file only, no filename or model input',
        sent==[(PPT,data)] and p.evaluate('reads')==1 and '个人复核' not in p.locator('body').inner_text())
    select_line(p,el);expect(p.locator('#ai-source')).to_have_value('')
    p.locator('#ai-task').fill('已有任务');el('handoff').click();expect(el('state')).to_contain_text('未覆盖')
    p.locator('#ai-task').fill('');el('handoff').click();expect(p.locator('#ai-source')).to_have_value(SECOND)
    check('manual keyboard line selection, review first; occupied AI rejected; only one excerpt handed over',
       p.evaluate('events')==[{'origin':'localDocument','text':SECOND}] and '/api/ai/suggest' not in posts)
    p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
    for edit in [{'provider':'local-docx'},{'slides':-1},{'hiddenSlides':0.3},{'slides':63,'hiddenSlides':2},
                 {'slides':0},{'paragraphs':0},{'text':''},{'extra':'non-schema'},{'limitations':['x\u202ex']},
                 {'limitations':['']},{'text':'x'*30001},{'tableRows':1}]:
        state['response']={**response(),**edit};pick();fail()
    state['response']=base_reply();pick();fail()
    state['response']=response();el('file').set_input_files(word_fixture());fail()
    check('wrong responses rejected in both directions; no cross-format retry; bounds and limitations fail closed', [k for k,_ in sent].count(DOC)==1)
    state['response']={**response(),'slides':0,'hiddenSlides':3,'text':'','paragraphs':0}
    pick();extract();expect(el('stats')).to_contain_text('已跳过隐藏幻灯片 3');expect(el('state')).to_contain_text('未提取到非空正文')
    expect(el('stage')).to_be_disabled();check('all-hidden result is empty, not an extraction failure or slide content')
    for wrong in ['deck.ppt','deck.pptm','deck.pptx.zip','deck.doc','deck.pdf']:
        n=p.evaluate('reads');pick(wrong);expect(el('extract')).to_be_disabled();assert p.evaluate('reads')==n
    check('unsupported formats rejected before reading, without falling back to the other reader')
    state['response']=response()
    for action in ['replace','stop','close','provider','cancel']:
        p.evaluate("window.hold='/api/pptx/read';delete window.release")
        pick();el('extract').click();p.wait_for_function("typeof release==='function'")
        if action=='replace':el('file').set_input_files(word_fixture())
        elif action=='close':p.locator('#core-document-wrap > summary').click()
        elif action=='cancel':el('file').dispatch_event('cancel')
        else:p.evaluate("(s)=>document.dispatchEvent(new Event(s))",'skypilot:stop' if action=='stop' else 'skypilot:provider-changed')
        p.evaluate('window.hold=null;window.release()');p.wait_for_timeout(50)
        if action=='close':p.locator('#core-document-wrap > summary').click()
        expect(el('result')).to_be_hidden();expect(el('body')).to_have_value('');expect(el('excerpt')).to_have_text('')
        if action=='replace':expect(el('file-meta')).to_contain_text('Word')
    check('stale PPTX replies lost on cross-format replacement, Stop, close, settings change, and cancel')
    state['status']=400;n=len(sent);pick();el('extract').click();expect(el('state')).to_contain_text('PPTX')
    check('format-specific failure advice with zero fallback or retry',len(sent)==n+1 and sent[-1][0]==PPT)
    check('zero unintended file/network/model actions',not (download or other or foreign or errors) and '/api/ai/suggest' not in posts)
    c.close();return dict(mode='intercepted contract fixtures, not a parser test',checks=checks,count=len(checks),externalRequests=0,modelRequests=0,pageErrors=0)
def service(b,cmd,data):
    from ai_acceptance import running
    with running(cmd,{}) as instance:
        url=instance.url;c=b.new_context(locale='zh-CN',service_workers='block');p=c.new_page()
        foreign=[];posts=[];sent=[];errors=[]
        def guard(rt):
            q=rt.request
            if not q.url.startswith(url+'/'):foreign.append(q.url);rt.abort();return
            if q.method=='POST':
                path=urlsplit(q.url).path;posts.append(path)
                if path==PPT:
                    j=q.post_data_json;assert set(j)=={'base64'}
                    sent.append(base64.b64decode(j['base64'],validate=True))
            rt.continue_()
        c.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(url,wait_until='networkidle');p.locator('#core-document-wrap > summary').click();el=lambda k:p.locator('#cd-'+k)
        el('file').set_input_files(file(data));expect(el('extract')).to_be_enabled();assert not sent
        with p.expect_response(lambda r:r.url==url+PPT) as ret:el('extract').click()
        assert ret.value.status==200,(ret.value.status,ret.value.text());actual=ret.value.json()
        assert [actual[k] for k in ('slides','hiddenSlides','paragraphs','text')]==[2,1,3,BODY],actual
        expect(el('body')).to_have_value(BODY);assert HIDDEN not in BODY and NOTE not in BODY
        select_line(p,el);el('handoff').click();expect(p.locator('#ai-source')).to_have_value(SECOND)
        assert sent==[data] and DOC not in posts and '/api/ai/suggest' not in posts and not foreign and not errors
        p.locator('#stop').click();expect(el('body')).to_have_value('');expect(p.locator('#ai-source')).to_have_value('')
        c.close();return dict(mode='real compiled loopback HTTP; no response interception',generator='python-pptx',
           presentationOrderCorrect=True,visibleSlides=2,hiddenSlidesSkipped=1,notesExcluded=True,paragraphs=3,
           reviewedExcerpt=SECOND,sourceBytes=len(data),externalRequests=0,modelRequests=0,pageErrors=0)
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--service',nargs='+');cfg=ap.parse_args()
    data=presentation()
    with sync_playwright() as pw:
        b=options(pw);out=service(b,cfg.service,data) if cfg.service else fake(b,data)
        print(json.dumps({'chromium':b.version,**out},ensure_ascii=False,indent=2));b.close()
