"""Synthetic Chromium contract; exact released UI, local HTTP intercepted, no live service, credentials or model purchase."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

WEB = Path(__file__).resolve().parents[1] / 'web'
HOST = 'http://127.0.0.1:38211'
TOKEN = 'synthetic-settings-session'
KEY = 'fictional-fixture-value'
BASE = 'https://provider.example/compatible/v1'
MODEL = 'synthetic/model-v1'
AUDIO = 'synthetic-audio'
state = {'rev': 1, 'provider': 'none', 'model': '', 'audio': ''}
writes, external, other, pending, checks, errors = [], [], [], [], [], []
hold = False
fail = False

def checked(name, condition):
    if not condition:
        raise AssertionError(name)
    checks.append(name)

def status():
    return dict(ok=True, protocol='chat-completions' if state['provider']=='remote' else '',
                inferenceUrl=BASE+'/chat/completions' if state['provider']=='remote' else '',
                audioUrl=BASE+'/audio/transcriptions' if state['provider']=='remote' and state['audio'] else '',configured=state['provider']!='none',provider=state['provider'],model=state['model'],
                audioModel=state['audio'],audioSupported=bool(state['audio']),visionSupported=state['provider']!='none',
                destination='provider.example' if state['provider']=='remote' else '',configurationRevision=state['rev'])

def route(r):
    req=r.request
    if not req.url.startswith(HOST+'/'):
        external.append('foreign');r.abort();return
    path=urlsplit(req.url).path
    if path=='/':
        r.fulfill(content_type='text/html; charset=utf-8',body=(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__',TOKEN));return
    if path in ('/api/ai/configure','/api/ai/disconnect','/api/ai/status'):
        assert req.method=='POST' and req.headers.get('x-skypilot-session')==TOKEN
        if path.endswith('/status'):
            assert req.post_data_json=={};r.fulfill(json=status());return
        writes.append(path);body=req.post_data_json
        if req.headers.get('x-skypilot-ai-revision')!=str(state['rev']):
            r.fulfill(status=409,json={'ok':False});return
        if path.endswith('/configure'):
            assert body==dict(baseUrl=BASE,model=MODEL,audioModel=AUDIO,key=KEY,protocol="chat-completions")
            if fail:
                # A malicious response payload must never become visible text.
                r.fulfill(status=400,json={'ok':False,'message':KEY});return
            state.update(provider='remote',model=MODEL,audio=AUDIO)
        else:
            assert body=={};state.update(provider='none',model='',audio='')
        state['rev']+=1
        if hold:pending.append(r)
        else:r.fulfill(json=status())
        return
    if path.startswith('/api/'):
        other.append(path);r.fulfill(json={'ok':True});return
    dest=(WEB/path.lstrip('/')).resolve()
    if WEB.resolve() not in dest.parents or not dest.is_file():
        r.fulfill(status=404);return
    r.fulfill(content_type='text/css' if dest.suffix=='.css' else 'text/javascript',body=dest.read_bytes())

script="""() => {
  window.settingsFixture={events:0,detailLeak:false,saves:0,clips:0};
  document.addEventListener('skypilot:provider-changed',e=>{settingsFixture.events++;if(e.detail!=null)settingsFixture.detailLeak=true;});
  const orig=Storage.prototype.setItem;
  Storage.prototype.setItem=function(...args){settingsFixture.saves++;return orig.apply(this,args);};
  if(navigator.clipboard)for(const m of ['write','writeText','read','readText'])
      Object.defineProperty(navigator.clipboard,m,{value:()=>{settingsFixture.clips++;throw new Error('unused clipboard');}});
}"""

def fill(p):
    for i,v in [('base',BASE),('model',MODEL),('audio',AUDIO),('key',KEY)]:
        p.locator('#ms-'+i).fill(v)

if __name__ == '__main__':
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True,executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
                             args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
        c=b.new_context(service_workers='block',locale='zh-CN');c.add_init_script('('+script+')()');c.route('**/*',route)
        p=c.new_page();q=c.new_page()
        for page in (p,q):
            page.on('pageerror',lambda _:errors.append('pageerror'))
            page.goto(HOST);page.locator('[data-open-model-settings]').first.focus();page.keyboard.press('Enter')
            expect(page.locator('#ms-review')).to_be_enabled()
            expect(page.locator('#ms-base')).to_be_focused()
        checked('keyboard shortcut opens settings with input focus',p.locator('#model-settings').get_attribute('open') is not None)
        key=p.locator('#ms-key')
        checked('key always masked; never embedded in URL/form',key.get_attribute('type')=='password' and key.get_attribute('autocomplete')=='off' and key.locator('xpath=ancestor::form').count()==0)
        for invalid in ['http://provider.example','https://127.0.0.1','https://localhost.','https://sub.localhost.','https://example.org?access=a','https://n:p@example.org/v1','https://example.org/chat/completions']:
            p.locator('#ms-base').fill(invalid);p.locator('#ms-review').click();expect(p.locator('#ms-preview')).to_be_hidden()
        checked('seven unsafe or ambiguous base addresses blocked without writes',not writes)
        fill(p);key.fill('');p.locator('#ms-review').click();expect(p.locator('#ms-preview')).to_be_hidden()
        expect(key).to_be_focused()
        checked('empty key requires correction with no write',not writes)
        key.fill(KEY);p.locator('#ms-review').click();expect(p.locator('#ms-chat-destination')).to_have_text(BASE+'/chat/completions')
        expect(p.locator('#ms-audio-destination')).to_have_text(BASE+'/audio/transcriptions · '+AUDIO)
        checked('exact text/image and audio targets, preview never echoes key',KEY not in p.locator('body').inner_text() and not writes)
        p.locator('#ms-model').fill('changed');expect(p.locator('#ms-preview')).to_be_hidden()
        checked('editing after preview clears approval',not writes)
        # The native disclosure can be closed with the keyboard or a pointer.
        fill(p);p.locator('#ms-review').click();p.locator('#model-settings > summary').focus();p.keyboard.press('Enter')
        expect(key).to_have_value('');expect(p.locator('#ms-preview')).to_be_hidden()
        assert not p.locator('#ms-chat-destination').text_content()
        p.locator('#model-settings > summary').click();expect(p.locator('#ms-review')).to_be_enabled()
        checked('collapse and reopen forget draft and review without writing or disconnecting',not writes and key.input_value()=='' and p.locator('#ms-base').input_value()=='')
        fill(q);q.locator('#ms-review').click();expect(q.locator('#ms-preview')).to_be_visible()
        fill(p);p.locator('#ms-review').click()
        hold=True;p.locator('#ms-confirm').click();p.wait_for_timeout(40)
        expect(key).to_have_value('');expect(p.locator('#ms-confirm')).to_be_disabled()
        checked('masked input cleared and duplicate confirmation blocked before reply',len(pending)==1 and len(writes)==1)
        hold=False;pending.pop().fulfill(json=status())
        expect(p.locator('#ms-note')).to_contain_text('尚未调用在线模型')
        expect(q.locator('#ms-note')).to_contain_text('另一页');expect(q.locator('#ms-preview')).to_be_hidden();expect(q.locator('#ms-key')).to_have_value('')
        checked('peer tab clears unsent secrets and old review',q.evaluate('settingsFixture.events')==1)
        expect(p.locator('#ms-disconnect')).to_be_enabled();p.reload();p.locator('[data-open-model-settings]').first.click();expect(p.locator('#ms-disconnect')).to_be_enabled()
        checked('page reload retains only server configuration, input is blank',p.locator('#ms-key').input_value()=='' and p.locator('#ms-base').input_value()=='')
        p.locator('#ms-disconnect').click();expect(p.locator('#ms-note')).to_contain_text('取消正在进行');expect(q.locator('#ms-disconnect')).to_be_disabled()
        checked('disconnect always revision-bound, invalidates peers',writes.count('/api/ai/disconnect')==1 and state['provider']=='none')
        fill(p);p.locator('#ms-review').click();state['rev']+=1;p.locator('#ms-confirm').click()
        expect(p.locator('#ms-note')).to_contain_text('本次未保存');expect(key).to_have_value('')
        checked('stale revision rejects; no automatic retry',len(writes)==3 and state['provider']=='none')
        fill(p);p.locator('#ms-review').click();fail=True;p.locator('#ms-confirm').click();expect(p.locator('#ms-note')).to_contain_text('未取得')
        checked('bad local reply cannot display secret, no automatic retry',KEY not in p.locator('body').inner_text() and len(writes)==4 and p.locator('#ms-key').input_value()=='')
        fill(p);p.locator('#ms-review').click();p.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
        expect(p.locator('#ms-preview')).to_be_hidden();expect(key).to_have_value('')
        fill(q);q.evaluate("window.dispatchEvent(new Event('pagehide'))")
        checked('Stop and pagehide wipe secrets and previews',q.locator('#ms-key').input_value()=='' and len(writes)==4)
        for page in [p,q]:
            flags=page.evaluate('settingsFixture')
            assert not flags['saves'] and not flags['clips'] and not flags['detailLeak']
        checked('no storage clipboard external requests or model invocation',not external and not any(x in ('/api/ai/suggest','/api/ai/vision','/api/ai/transcribe') for x in other) and not errors)
        print(json.dumps({'checks':len(checks),'passed':checks,'localWriteAttempts':len(writes),'externalRequests':len(external),'liveModelCalls':0},ensure_ascii=False))
        b.close()
