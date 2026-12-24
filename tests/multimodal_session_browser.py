"""Real Chromium UI; all responses synthetic/intercepted. No remote API, key, files, microphone or desktop.
Run SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/multimodal_session_browser.py
"""
import json, os, re
from pathlib import Path
from playwright.sync_api import expect,sync_playwright

BASE='http://127.0.0.1:37242'
WEB=Path(__file__).resolve().parents[1]/'web'
HTML=(WEB/'index.html').read_text('utf8').replace('__SKYPILOT_SESSION__','fixture-session')
# Run real text UI in a focused harness; no unrelated tooling/fixtures may change the case.
HTML=re.sub(r'<script\b[^>]*\bsrc="/(?!ai-assistant\.mjs")[^"]+"[^>]*></script>','',HTML)
TEXT='<b>合成</b>：周五前提交海报。\n无截止日的事项另行列出。'
SEC='不属于任务的合成标记'
REV=2
STATE={'revision':REV,'model':'fixture-one','host':'fixture-one.invalid:8443','mode':'mock','race':False}
RECV=[]; STATUS=[]; EXTRA=[]; FOREIGN=[]; ERRORS=[]
def safe(route):
    req=route.request
    if not req.url.startswith(BASE+'/'):FOREIGN.append(req.url);route.abort();return
    key=req.url[len(BASE)+1:]
    if key=='api/ai/status':
        assert req.method=='POST' and req.post_data_json=={}
        s=STATE.copy();STATUS.append(s['revision']);route.fulfill(json=dict(ok=True,provider=s['mode'],configured=True,
            protocol='chat-completions' if s['mode']=='remote' else '',audioUrl='',
            inferenceUrl='https://'+s['host']+'/v1/chat/completions' if s['mode']=='remote' else '',
            destination=s['host'] if s['mode']=='remote' else '',model=s['model'],configurationRevision=s['revision']));return
    if key=='api/ai/suggest':
        assert req.method=='POST' and req.header_value('x-skypilot-session')=='fixture-session'
        rev=req.header_value('x-skypilot-ai-revision')
        RECV.append((rev,req.post_data_json))
        if STATE['race']:
            STATE['race']=False;STATE['revision']+=1;route.fulfill(status=409,json={'ok':False});return
        assert rev==str(STATE['revision']);route.fulfill(json={'ok':True,'provider':STATE['mode'],'suggestion':{'kind':'summary','text':TEXT}});return
    if key=='':route.fulfill(body=HTML,content_type='text/html;charset=utf-8');return
    p=WEB/key
    if p.is_file() and p.parent==WEB and p.suffix in {'.css','.mjs'} and req.method=='GET':
        route.fulfill(body=p.read_bytes(),content_type='text/css' if p.suffix=='.css' else 'text/javascript');return
    EXTRA.append((req.method,key));route.abort()
def run():
    checks=[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--no-proxy-server'])
        c=b.new_context(service_workers='block',viewport={'width':475,'height':750});c.route('**/*',safe);p=c.new_page();p.set_default_timeout(4000)
        p.on('pageerror',lambda e:ERRORS.append(str(e)));p.goto(BASE+'/',wait_until='networkidle')
        el=lambda id:p.locator('#ai-'+id)
        expect(el('status')).to_contain_text('本机模拟')
        task='列出后续工作。';src='【虚构输入】'+SEC
        def clickfirst():
            el('task').fill(task);el('source').fill(src);el('preview').click();expect(el('confirm')).to_be_enabled()
        def complete_first():
            clickfirst();el('confirm').click();expect(el('output')).to_have_text(TEXT)
        complete_first();assert len(RECV)==1 and RECV[-1]==(str(REV),{'task':task,'text':src});checks.append('first review exact headers/body')
        selection='周五前提交海报。'
        el('output').evaluate("""(e,t)=>{const s=getSelection(),r=document.createRange(),n=e.firstChild,b=e.textContent.indexOf(t);r.setStart(n,b);r.setEnd(n,b+t.length);s.removeAllRanges();s.addRange(r)}""",selection)
        el('follow-stage').click();expect(el('follow-panel')).to_be_visible();expect(el('follow-origin')).to_contain_text('第 1 轮本机模拟回复（非在线模型）选段')
        expect(el('follow-source')).to_have_text(selection);expect(el('follow-task')).to_have_value('');expect(el('follow-task')).to_be_focused();expect(el('follow-preview')).to_be_disabled()
        expect(el('source')).to_have_value(src);expect(el('task')).to_have_value(task);assert len(RECV)==1
        checks.append('selected answer becomes separate empty-question draft; parent input intact; no implicit send')
        follow='给上段写个标题';el('follow-task').fill(follow);expect(el('follow-stage')).to_be_disabled()
        el('follow-stage').evaluate('e=>e.click()');expect(el('follow-task')).to_have_value(follow)
        el('follow-preview').click();expect(el('review-source')).to_have_text(selection);expect(el('review-task')).to_have_text(follow)
        expect(el('destination')).to_contain_text('不附带其他历史');expect(el('destination')).to_contain_text('本机模拟回复')
        el('confirm').evaluate('e=>e.click()');assert len(RECV)==1
        el('cancel').click();expect(el('follow-task')).to_be_focused();expect(el('follow-task')).to_have_value(follow);assert len(RECV)==1
        el('follow-preview').click();el('confirm').click();expect(el('attribution')).to_contain_text('第 2 轮');expect(el('attribution')).to_contain_text('原文来源：第 1 轮本机模拟回复（非在线模型）选段')
        assert RECV[-1]==(str(REV),{'task':follow,'text':selection}) and len(RECV)==2
        expect(el('follow-panel')).to_be_hidden();expect(el('source')).to_have_value(src)
        checks.append('one explicit follow-up, exact selected passage, no previous input/history, cancel and synthetic click inert')
        p.evaluate('getSelection().removeAllRanges()');el('follow-stage').click();expect(el('follow-source')).to_have_text(TEXT);el('follow-task').fill('合成未发送任务')
        el('follow-preview').click();expect(el('review')).to_be_visible()
        STATE['revision']+=1;p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
        expect(el('review')).to_be_hidden();expect(el('follow-panel')).to_be_hidden();expect(el('source')).to_have_value('');expect(el('output')).to_have_text('');assert len(RECV)==2
        checks.append('settings event clears both drafts, output and pending review without issuing inference')
        STATE['mode']='remote';STATE['revision']+=1;p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))");expect(el('status')).to_contain_text('fixture-one.invalid')
        clickfirst();STATE['revision']+=1;el('confirm').click();expect(el('source')).to_have_value('');assert len(RECV)==2
        checks.append('same host/model rotated revision rejected before upload')
        clickfirst();STATE['race']=True;el('confirm').click();expect(el('source')).to_have_value('');expect(el('review')).to_be_hidden()
        assert len(RECV)==3 and RECV[-1][0]==str(STATE['revision']-1);checks.append('server-side 409 after preflight never retried')
        complete_first();el('follow-stage').click();el('follow-task').fill('只在本页');p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
        expect(el('task')).to_have_value('');expect(el('follow-panel')).to_be_hidden();expect(el('follow-source')).to_have_text('');expect(el('output')).to_have_text('')
        assert len(RECV)==4 and not EXTRA and not ERRORS and not FOREIGN,(EXTRA,ERRORS,FOREIGN)
        checks.append('global stop cleared text + follow-up source/preview; zero foreign requests or page errors')
        print(json.dumps({'pass':len(checks),'checks':checks,'chromium':b.version,'mockedInferenceSubmissions':len(RECV),'staleRejections':1,'actualProviderCalls':0,'externalRequests':len(FOREIGN),'pageErrors':len(ERRORS)},ensure_ascii=False,indent=2))
        c.close();b.close()
if __name__=='__main__':run()
