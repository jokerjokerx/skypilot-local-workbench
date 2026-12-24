"""User-controlled quote locator projected in real Chromium; only local intercepted fixtures.
SKYPILOT_CHROMIUM=... python3 tests/quote_locator_browser.py (optionally set SKYPILOT_WEB_ROOT to extracted app/web).
No OS clipboard, personal content, provider, commands or external navigation.
"""
from pathlib import Path
from urllib.parse import urlsplit
import os,re,json
from playwright.sync_api import sync_playwright,expect
WEB=Path(os.getenv("SKYPILOT_WEB_ROOT") or Path(__file__).resolve().parents[1] / 'web').resolve()
BASE='http://127.0.0.1:37346'
HTML=re.sub(r'<script\b[^>]*\bsrc="/(?!ai-assistant\.mjs")[^"]+"[^>]*></script>', '',(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','synthetic-quote-check'))
ORIGINAL='周五拟交付。\n周一待确认。\n同意 同意 同意 同意 同意 同意\n🚀<b>非链接</b>。仅原件有的哨兵。'
ANSWER='周五已交付。周一待确认。🚀<b>非链接</b>。'
FOLLOW_ANSWER='回复中有周五已交付。'
submitted=[];requests=[];outside=[];errors=[];holds=[];passed=[];state={'answer':ANSWER,'hold':False,'revision':1}
def route(r):
    u=r.request.url
    if not u.startswith(BASE+'/'):outside.append('unexpected destination');r.abort();return
    key=urlsplit(u).path.lstrip('/')
    if not key:r.fulfill(content_type='text/html;charset=utf-8',body=HTML);return
    if key.startswith('api/'):
        requests.append(key)
        assert r.request.method=='POST' and r.request.header_value('x-skypilot-session')=='synthetic-quote-check'
        if key=='api/ai/status':
            r.fulfill(json={'ok':True,'provider':'mock','configured':True,'protocol':'','inferenceUrl':'','audioUrl':'','configurationRevision':state['revision'],'model':'local-mock','destination':''});return
        assert key=='api/ai/suggest',key
        submitted.append(r.request.post_data_json)
        if state['hold']:holds.append(r);return
        r.fulfill(json={'ok':True,'provider':'mock','suggestion':{'kind':'summary','text':state['answer']}});return
    asset=WEB/key
    assert asset.parent==WEB and asset.suffix in {'.mjs','.js','.css'}
    r.fulfill(content_type=('text/css' if asset.suffix=='.css' else 'text/javascript'),body=asset.read_bytes())
def ok(s,condition=True):
    assert condition,s
    passed.append(s)
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ.get('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
    c=b.new_context(service_workers='block',locale='zh-CN',viewport={'width':900,'height':800})
    c.route('**/*',route);p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.set_default_timeout(4000)
    p.goto(BASE+'/',wait_until='networkidle')
    el=lambda n:p.locator('#ai-'+n)
    ev=lambda n:el('evidence-'+n)
    text=lambda o:o.evaluate('e=>e.textContent')
    def task(q='合成摘要',body=ORIGINAL):
        el('task').fill(q);el('source').fill(body);el('preview').click();el('confirm').click()
    def show():
        el('evidence').locator('summary').click();expect(ev('source')).not_to_have_text('')
    def search(q):
        ev('query').fill(q);ev('check').click()
    def select_in(node,substring):
        node.evaluate("""(e,q)=>{const t=e.firstChild,i=t.textContent.indexOf(q);if(i<0)throw Error('fixture');const r=new Range();r.setStart(t,i);r.setEnd(t,i+q.length);const s=getSelection();s.removeAllRanges();s.addRange(r)}""",substring)
    expect(el('evidence')).to_be_hidden();ok('unconfirmed draft has no evidence projection')
    task();expect(el('output')).to_have_text(ANSWER)
    ok('exact confirmed request, no extra provenance fields',submitted==[{'task':'合成摘要','text':ORIGINAL}])
    start=len(requests);show();ok('reviewed snapshot exact',text(ev('source'))==ORIGINAL)
    expect(ev('origin')).to_contain_text('不证明');ok('explicitly not verification of a conclusion')
    select_in(el('output'),'周一待确认');ev('selection').click();expect(ev('query')).to_have_value('周一待确认')
    ev('check').press('Enter');expect(ev('source').locator('mark')).to_have_text('周一待确认');ok('keyboard one-match action, answer selection explicitly staged')
    search('周五已交付');expect(ev('state')).to_contain_text('未找到');ok('no suggestion accepted from paraphrase',ev('source').locator('mark').count()==0)
    search('同意');expect(ev('state')).to_contain_text('6 处');opts=ev('options').get_by_role('button');expect(opts).to_have_count(5)
    ok('no default highlight for duplicates',ev('source').locator('mark').count()==0)
    opts.nth(2).press('Enter');expect(ev('source').locator('mark')).to_have_text('同意');ok('third duplicate explicitly navigated',ev('source').locator('mark').evaluate("m=>m.previousSibling.textContent.endsWith('同意 同意 ')"))
    search('🚀<b>非链接</b>');expect(ev('source').locator('mark')).to_have_text('🚀<b>非链接</b>');ok('markup remains inert characters',not ev('source').locator('a,b,script,img').count())
    search('X'*401);expect(ev('state')).to_contain_text('不会截断');ok('overlong user input not silently clipped',len(ev('query').input_value())==401)
    # Browser selection outside the answer must neither fill the query nor imply a match.
    select_in(ev('source'),'拟交付');ev('selection').click();expect(ev('state')).to_contain_text('在这份回答中');ok('outside selection rejected',len(ev('query').input_value())==401)
    ok('searches preserve full answer, input, and network request count',text(el('output'))==ANSWER and el('source').input_value()==ORIGINAL and len(requests)==start)
    p.evaluate('getSelection().removeAllRanges()');el('follow-stage').click();expect(el('follow-task')).to_be_focused();el('follow-task').press_sequentially('Follow up');expect(el('follow-task')).to_have_value('Follow up');expect(el('follow-source')).to_have_text(ANSWER);expect(el('follow-preview')).to_be_enabled()
    old_count=len(submitted)
    el('follow-preview').click();expect(el('review')).to_be_visible();expect(el('evidence')).to_be_visible()
    ok('preview preserves previous completed round, no submission and provenance remains strictly old round',
       text(ev('source'))==ORIGINAL and '第 1 轮' in text(ev('origin')) and len(submitted)==old_count)
    el('cancel').click();expect(el('review')).to_be_hidden();expect(el('evidence')).to_be_visible()
    ok('cancel keeps old quote source and query',text(ev('source'))==ORIGINAL and ev('query').input_value()=='X'*401)
    el('follow-preview').click()
    state['answer']=FOLLOW_ANSWER;el('confirm').click();expect(el('output')).to_have_text(FOLLOW_ANSWER)
    show();ok('follow-up provenance limited to submitted answer only',text(ev('source'))==ANSWER and submitted[-1]=={'task':'Follow up','text':ANSWER})
    search('仅原件有的哨兵');expect(ev('state')).to_contain_text('未找到');ok('old material inaccessible to follow-up lookup')
    p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
    ok('Stop wipes DOM and manual query',not ev('query').input_value() and not text(ev('source')) and not text(ev('origin')))
    state['hold']=True;task();p.wait_for_timeout(100)
    assert len(holds)==1;state['revision']+=1
    p.evaluate("document.dispatchEvent(new Event('skypilot:provider-changed'))")
    holds.pop().fulfill(json={'ok':True,'provider':'mock','suggestion':{'kind':'summary','text':'过时回复'}})
    p.wait_for_timeout(100);expect(el('evidence')).to_be_hidden()
    ok('late reply after reconfiguration cannot restore provenance',not text(ev('source')) and not text(el('output')))
    ok('no external request, storage, or page errors',not outside and not errors and p.evaluate('localStorage.length+sessionStorage.length===0'))
    print(json.dumps({'browser':b.version,'passes':len(passed),'cases':passed,'mockSubmissions':len(submitted),'externalRequests':len(outside),'rendererErrors':len(errors)},ensure_ascii=False))
    c.close();b.close()
