"""Synthetic DOCX -> explicit local read -> user-reviewed excerpt -> empty AI draft.
Default routes are intercepted offline so malformed replies and late responses are
testable. --service runs the real compiled application without intercepting its replies.
No actual Word/AI service, external connection, personal files or clipboard.
"""
import argparse,base64,io,json,os,re,zipfile
from pathlib import Path
from xml.sax.saxutils import escape
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
WEB=Path(__file__).resolve().parents[1]/'web'
BASE='http://127.0.0.1:39687/'
END='/api/docx/read'
MIME='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
FRAG='周五前确认封面 🌿';PRIVATE='合成上下文，不应跟随选段';BODY=f'{PRIVATE}\n{FRAG}\n只读演示 <b>原样显示</b>'
NOTES=['只显示主文档的正文文字，不显示图片、页眉或批注。','不保留原 Word 排版。']
STATUS=dict(ok=True,protocol='',inferenceUrl='',audioUrl='',configurationRevision=1,configured=True,provider='mock',model='synthetic',destination='',visionSupported=False)
def package(lines):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+''.join('<w:p><w:r><w:t>'+escape(t)+'</w:t></w:r></w:p>' for t in lines)+'<w:sectPr/></w:body></w:document>')
    return out.getvalue()
def fixture(name='synthetic-personal-notes.docx',data=None):
    return dict(name=name,mimeType=MIME,buffer=package(BODY.splitlines()) if data is None else data)
def base_reply():
    return dict(ok=True,provider='local-docx',text=BODY,paragraphs=3,tableRows=0,limitations=NOTES)
def choose_range(el,a,b):el.evaluate("(e,[a,b])=>{e.focus();e.setSelectionRange(a,b);e.dispatchEvent(new Event('select'))}",[a,b])
def choose_text(el,text):el.evaluate("(e,t)=>{const a=e.value.indexOf(t);if(a<0)throw Error('fixture selection');e.focus();e.setSelectionRange(a,a+t.length);e.dispatchEvent(new Event('select'))}",text)
def options(pw):
    return pw.chromium.launch(headless=True,executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
      args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
def run_fake(b):
    html=(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','fixture-only')
    html=re.sub(r'<script[^>]*src="/(?!(?:ai-assistant|core-document)\.mjs")[^"]+"[^>]*></script>','',html)
    c=b.new_context(service_workers='block',locale='zh-CN');p=c.new_page();p.set_default_timeout(4000)
    checks=[];external=[];extra=[];errors=[];sent=[];calls=[];ai=[];downloads=[]
    state={'status':200,'reply':base_reply(),'raw':None}
    def route(rt):
        req=rt.request
        if not req.url.startswith(BASE):external.append(req.url);rt.abort();return
        key=req.url[len(BASE):]
        if not key:rt.fulfill(body=html,content_type='text/html;charset=utf-8');return
        if req.method=='GET' and (key in ['core-document.mjs','local-file-label.mjs','core-checklist-state.mjs','ai-assistant.mjs','provider-route.mjs','quote-locator.mjs'] or key in ['ai-assistant.css','styles.css','local-text.css','task-palette.css','core-hub.css']):
            rt.fulfill(body=(WEB/key).read_bytes(),content_type='text/css' if key.endswith('.css') else 'text/javascript');return
        assert req.method=='POST' and req.header_value('x-skypilot-session')=='fixture-only'
        calls.append('/'+key)
        if key=='api/ai/status':rt.fulfill(json=STATUS);return
        if key=='api/ai/suggest':
            ai.append(req.post_data_json);rt.fulfill(json={'ok':True,'provider':'mock','suggestion':{'kind':'summary','text':'Synthetic original reply'}});return
        if '/'+key==END:
            body=req.post_data_json;assert set(body)=={'base64'} and req.header_value('x-skypilot-ai-revision') is None
            sent.append(base64.b64decode(body['base64'],validate=True));raw=state['raw']
            if raw:rt.fulfill(status=state['status'],body=raw,content_type='application/json')
            else:rt.fulfill(status=state['status'],json=state['reply'])
            return
        extra.append(key);rt.abort()
    c.route('**/*',route);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(True))
    p.add_init_script("""(()=>{
      window.docReads=0;const original=FileReader.prototype.readAsDataURL;
      FileReader.prototype.readAsDataURL=function(f){window.docReads++;return original.call(this,f)};
      window.docEvents=[];document.addEventListener('skypilot:ai-draft',e=>window.docEvents.push(e.detail));
      const f=fetch.bind(window);window.fetch=async (url,opts)=>{const r=await f(url,opts);
        if(url==='/api/docx/read'&&window.pauseDoc){const plain=await r.text();await new Promise(ok=>window.releaseDoc=ok);
          return new Response(plain,{status:r.status,headers:{'content-type':'application/json'}});}
        return r;};
    })()""")
    el=lambda k:p.locator('#cd-'+k);a=lambda k:p.locator('#ai-'+k)
    def note(name,ok=True):
        if not ok:raise AssertionError(name)
        checks.append(name)
    def pick(name='synthetic-personal-notes.docx',data=None):
        f=fixture(name,data);el('file').set_input_files(f);return f['buffer']
    def extract():el('extract').click();expect(el('body')).to_be_visible()
    def stage(text=FRAG):choose_text(el('body'),text);el('stage').click();expect(el('excerpt')).to_have_text(text)
    def pause():p.evaluate('window.pauseDoc=true;delete window.releaseDoc')
    def release():p.wait_for_function("typeof releaseDoc==='function'");p.evaluate('window.pauseDoc=false;window.releaseDoc()');p.wait_for_timeout(50)
    p.goto(BASE,wait_until='networkidle');p.locator('#core-document-wrap > summary').click()
    expect(el('extract')).to_be_disabled();data=pick();expect(el('extract')).to_be_enabled()
    el('extract').evaluate('e=>e.click()')
    note('start/select/synthetic click has zero DOCX bytes read, zero upload',p.evaluate('docReads')==len(sent)==0)
    expect(el('file-meta')).to_contain_text('synthetic-personal-notes.docx')
    pick('会前纪要.docx',data);expect(el('file-meta')).to_contain_text('会前纪要.docx')
    pick('会后纪要.docx',data);expect(el('file-meta')).to_contain_text('会后纪要.docx')
    assert '会前纪要' not in el('file-meta').inner_text()
    pick('草\u202e<button>.docx',data);expect(el('file-meta')).to_contain_text('草�<button>.docx')
    assert not el('file-meta').locator('button').count() and not p.evaluate('docReads')
    el('clear').click();expect(el('file-meta')).to_have_text('尚未选择文档。')
    pick(data=data);note('two equal-size files distinguishable; bounded basename is local plain text only and clears immediately')
    extract();expect(el('body')).to_have_value(BODY);expect(el('body')).to_have_attribute('readonly','')
    expect(el('limitations').locator('li')).to_have_count(2);expect(el('stats')).to_contain_text('正文段落 3')
    note('only exact selected package transmitted to local DOCX route, no filename/path',len(sent)==1 and sent[0]==data and
         p.evaluate('docReads')==1 and '已释放' in el('file-meta').inner_text() and
         not p.evaluate("document.body.innerText.includes('synthetic-personal-notes')") and
         b'synthetic-personal-notes' not in sent[0])
    expect(el('stage')).to_be_disabled();expect(el('review')).to_be_hidden()
    stage();el('handoff').evaluate('e=>e.click()')
    note('read-only body and explicit valid excerpt only, scripted handoff ignored',not p.evaluate('docEvents') and not ai)
    choose_range(el('body'),0,3);expect(el('review')).to_be_hidden();note('selection edits invalidate staged text')
    stage();a('task').fill('existing task');el('handoff').click();expect(el('state')).to_contain_text('未覆盖')
    a('task').fill('');a('source').fill('existing source');el('handoff').click();expect(a('source')).to_have_value('existing source')
    a('source').fill('');el('handoff').click();expect(a('source')).to_have_value(FRAG);expect(el('review')).to_be_hidden()
    note('no task/source overwrite; only hand-picked exact Unicode excerpt into actual AI draft',p.evaluate('docEvents')==[dict(origin='localDocument',text=FRAG)] and not ai)
    # Real text module, explicit mock inference solely to populate an old result and follow-up.
    a('task').fill('summarize');a('preview').click();a('confirm').click();expect(a('output')).to_have_text('Synthetic original reply')
    a('follow-stage').click();a('follow-task').fill('pending follow-up')
    p.evaluate("document.querySelector('#ai-task').value='';document.querySelector('#ai-source').value=''")
    stage();el('handoff').click();expect(el('state')).to_contain_text('未覆盖');expect(a('output')).to_have_text('Synthetic original reply')
    expect(a('follow-task')).to_have_value('pending follow-up')
    # Receiver must still reject if its HTML controls have stale visibility.
    accepted=p.evaluate("""()=>!document.dispatchEvent(new CustomEvent('skypilot:ai-draft',{cancelable:true,
        detail:{origin:'localDocument',text:'not permitted'}}))""")
    note('old result/follow-up preserved even with empty visible source and task; receiver checks own state',not accepted and len(ai)==1)
    p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))");expect(el('body')).to_have_value('')
    for name,data in [('wrong.docm',b'x'),('empty.docx',b''),('large.docx',b'a'*(4*1024*1024+1))]:
        n=p.evaluate('docReads');pick(name,data);expect(el('extract')).to_be_disabled();expect(el('state')).to_contain_text('文件内容未读取');assert p.evaluate('docReads')==n
    note('wrong extension, empty and oversized rejected before reading')
    pick('limit.docx',b'a'*(4*1024*1024));expect(el('extract')).to_be_enabled();el('clear').click()
    expect(el('extract')).to_be_disabled();note('4 MiB accepted but can cancel without reading')
    state['reply']={**base_reply(),'text':'a'*7999+'🌿x'+'\r\n'}
    pick();extract();choose_range(el('body'),0,8000);expect(el('stage')).to_be_disabled()
    choose_range(el('body'),0,8001);expect(el('stage')).to_be_disabled()
    choose_range(el('body'),1,8001);el('stage').click();expect(el('excerpt')).to_have_text('a'*7998+'🌿')
    note('8000 UTF-16 exact boundary accepted; split surrogate and over-limit selection refused')
    state['reply']={**base_reply(),'text':'a\r\nb\r<literal>&literal','limitations':['<button>plain</button>']}
    pick();extract();expect(el('body')).to_have_value('a\nb\n<literal>&literal')
    choose_text(el('body'),'b\n<literal>');el('stage').click();expect(el('excerpt')).to_have_text('b\n<literal>')
    note('excerpt corresponds to displayed LF offsets; limitations and markup never create elements',el('limitations').locator('button').count()==0)
    for change in [{'ok':False},{'provider':'mock'},{'text':'x'*30001},{'text':'x\u202e'}, {'paragraphs':-1},
                   {'tableRows':1.5},{'limitations':[]},{'limitations':'not-list'},{'limitations':['']},
                   {'limitations':['x']*17},{'limitations':['x'*241]},{'limitations':['a\nb']}]:
        state['reply']={**base_reply(),**change};pick();el('extract').click()
        expect(el('state')).to_contain_text('未得到可验证');expect(el('result')).to_be_hidden()
    state['reply']=base_reply();state['raw']='{'+(' '*262150)+'}';pick();el('extract').click()
    expect(el('state')).to_contain_text('未得到可验证');state['raw']=None
    note('strict provider/schema/count/text/limitation/response-size checks, no partial preview')
    for code,word in [(400,'无法解析'),(408,'超时'),(413,'超过限制'),(429,'正在处理另一份')]:
        state['status']=code;n=len(sent);pick();el('extract').click();expect(el('state')).to_contain_text(word)
        expect(el('result')).to_be_hidden();assert len(sent)==n+1
    state['status']=200;note('four backend failure paths distinct; no auto-retry')
    for action in ('clear','replace','closed','stop','provider','pagehide'):
        pause();pick();el('extract').click();p.wait_for_function("typeof releaseDoc==='function'")
        if action=='clear':el('clear').click()
        elif action=='replace':pick('other.docx',package(['another synthetic note']))
        elif action=='closed':p.locator('#core-document-wrap > summary').click()
        elif action=='pagehide':p.evaluate("window.dispatchEvent(new Event('pagehide'))")
        else:p.evaluate("s=>document.dispatchEvent(new Event(s))",'skypilot:stop' if action=='stop' else 'skypilot:provider-changed')
        release()
        if action=='closed':p.locator('#core-document-wrap > summary').click()
        expect(el('result')).to_be_hidden();expect(el('excerpt')).to_have_text('');expect(el('body')).to_have_value('')
        if action=='replace':expect(el('extract')).to_be_enabled()
    note('late responses discarded after clear, replacement, panel close, Stop, settings change and pagehide')
    pick();extract();stage();el('file').dispatch_event('cancel');expect(el('body')).to_have_value('');expect(el('review')).to_be_hidden()
    note('picker cancel clears preview + selected excerpt')
    note('no external request, native/upload action, download or uncaught exception',not external and not extra and not downloads and not errors)
    c.close();return dict(mode='offline UI contract fixtures',checks=checks,count=len(checks),
        localDocRequests=len(sent),explicitMockTextTasks=len(ai),externalRequests=len(external),pageErrors=errors)

def run_service(b,cmd):
    from ai_acceptance import running
    with running(cmd,{}) as s:
        c=b.new_context(locale='zh-CN',service_workers='block');p=c.new_page()
        posts=[];foreign=[];errors=[]
        def guard(r):
            if not r.request.url.startswith(s.url+'/'):foreign.append(r.request.url);r.abort();return
            if r.request.method=='POST':posts.append(urlsplit(r.request.url).path)
            r.continue_()
        c.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(s.url,wait_until='networkidle');p.locator('#core-document-wrap > summary').click()
        el=lambda k:p.locator('#cd-'+k)
        f=fixture();el('file').set_input_files(f);expect(el('extract')).to_be_enabled();assert END not in posts
        with p.expect_response(lambda r:r.url==s.url+END) as result:el('extract').click()
        assert result.value.status==200,(result.value.status,result.value.text())
        expect(el('body')).to_have_value(BODY)
        expect(el('stats')).to_contain_text('正文段落 3')
        expect(el('stats')).to_contain_text('表格行 0')
        notes=el('limitations').locator('li').all_text_contents();assert notes and all(n.strip() for n in notes)
        choose_text(el('body'),FRAG);el('stage').click();expect(el('excerpt')).to_have_text(FRAG)
        el('handoff').click();expect(p.locator('#ai-source')).to_have_value(FRAG)
        assert PRIVATE not in p.locator('#ai-source').input_value() and posts.count(END)==1
        p.locator('#stop').click();expect(el('body')).to_have_value('');expect(p.locator('#ai-source')).to_have_value('')
        assert not errors and not foreign and '/api/ai/suggest' not in posts
        c.close();return dict(mode='real compiled application, no response interception',realDocxRead=1,
            paragraphs=3,tableRows=0,limitations=notes,exactSelectedText=FRAG,
            externalRequests=0,modelRequests=0,pageErrors=[])
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--service',nargs='+')
    cfg=a.parse_args()
    with sync_playwright() as pw:
        b=options(pw);out=run_service(b,cfg.service) if cfg.service else run_fake(b)
        print(json.dumps({'chromium':b.version,**out},ensure_ascii=False,indent=2));b.close()
