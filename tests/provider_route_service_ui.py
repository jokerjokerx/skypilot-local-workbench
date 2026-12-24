"""Real Kestrel two-protocol previews, never sends inputs to an inference route.
All provider data is fictional. Only real /status, /configure and /disconnect may reach
the service; all other POSTs and any off-origin connections are denied before dispatch.
"""
import argparse,json,os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running
from provider_route_ui import image,audio,LABS,PREFIX,HOST
def run(cmd):
 allcases=[];forbidden=[];writes=[];foreign=[];errors=[];fake='ephemeral-synthetic-only'
 with running(cmd,{}) as svc,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--no-proxy-server','--disable-dev-shm-usage'])
  for i,proto in enumerate(LABS):
   before=len(writes);c=b.new_context(viewport={'width':850,'height':750},locale='zh-CN',service_workers='block');p=c.new_page();p.set_default_timeout(6000)
   def guard(r):
    q=r.request
    if not q.url.startswith(svc.url+'/'):foreign.append('off-origin');r.abort();return
    path=urlsplit(q.url).path
    if q.method!='GET' and path!='/api/ai/status':
     if path not in ['/api/ai/configure','/api/ai/disconnect']:forbidden.append(path);r.abort();return
     writes.append(path)
    r.continue_()
   c.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
   p.goto(svc.url,wait_until='networkidle');p.locator('[data-open-model-settings]').first.click()
   ms=lambda n:p.locator('#ms-'+n);a=lambda n:p.locator('#ai-'+n);v=lambda n:p.locator('#cv-'+n);voice=lambda n:p.locator('#voice-'+n)
   expect(ms('current')).to_contain_text('尚未配置');assert svc.api('/api/ai/status',{})['protocol']==''
   for id,val in [('base',PREFIX),('model','synthetic-text'),('audio','synthetic-audio'),('key',fake)]:ms(id).fill(val)
   ms('protocol').select_option(proto)
   inf=PREFIX+('/responses' if proto=='responses' else '/chat/completions');snd=PREFIX+'/audio/transcriptions'
   ms('review').click();expect(ms('protocol-preview')).to_have_text(LABS[proto]);expect(ms('chat-destination')).to_have_text(inf);expect(ms('audio-destination')).to_contain_text(snd)
   assert svc.api('/api/ai/status',{})['provider']=='none' and len(writes)==before;allcases.append(proto+': complete setup preview, no write or send')
   with p.expect_response(lambda r:r.url.endswith('/api/ai/configure')) as written:ms('confirm').click()
   assert written.value.status==200;expect(ms('key')).to_have_value('');expect(ms('note')).to_contain_text('尚未调用');expect(ms('current')).to_contain_text(inf)
   st=svc.api('/api/ai/status',{});assert st['protocol']==proto and st['inferenceUrl']==inf and st['audioUrl']==snd and st['destination']==HOST and fake not in str(st);allcases.append(proto+': real saved endpoint+port+path+models distinct from key')
   expect(ms('prepare-sample')).to_be_enabled();ms('prepare-sample').click();expect(a('source')).not_to_have_value('')
   a('preview').click();expect(a('destination')).to_contain_text(LABS[proto]);expect(a('destination')).to_contain_text(inf);expect(a('destination')).to_contain_text('synthetic-text')
   a('cancel').click();allcases.append(proto+': actual text review and cancel')
   p.locator('#core-vision-wrap > summary').click();v('file').set_input_files(image());expect(v('image')).to_be_visible();v('task').fill('Describe synthetic swatch')
   v('review').click();expect(v('destination')).to_contain_text(LABS[proto]);expect(v('destination')).to_contain_text(inf);expect(v('destination')).to_contain_text('synthetic-text');v('back').click()
   allcases.append(proto+': actual image review and cancel')
   p.locator('#core-voice-wrap > summary').click();voice('file').set_input_files(audio());voice('preview').click();expect(voice('destination')).to_contain_text(snd);expect(voice('destination')).to_contain_text('synthetic-audio')
   assert inf not in voice('destination').inner_text();voice('cancel').click();allcases.append(proto+': independent actual audio target and cancel')
   ms('disconnect').click();expect(ms('current')).to_contain_text('尚未配置');expect(ms('key')).to_have_value('')
   end=svc.api('/api/ai/status',{});assert end['protocol']==end['inferenceUrl']==end['audioUrl']=='' and end['configurationRevision']>st['configurationRevision']
   assert writes[before:]==['/api/ai/configure','/api/ai/disconnect'] and fake not in p.locator('body').inner_text() and p.evaluate('localStorage.length+sessionStorage.length===0')
   allcases.append(proto+': disconnect invalidates metadata, no persisted key')
   c.close()
  version=b.version;b.close()
 assert not (errors or foreign or forbidden),(errors,foreign,forbidden)
 print(json.dumps({'checks':len(allcases),'groups':allcases,'chromium':version,'settingsWrites':len(writes),'browserInferenceAttempts':len(forbidden),'offOriginAttempts':len(foreign),'actualOnlineTests':0,'scope':'actual Kestrel+Chromium setup and local-only review; inference is explicitly blocked, not tested'},ensure_ascii=False,indent=2))
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('command',nargs='+');run(ap.parse_args().command)
