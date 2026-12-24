"""Synthetic intercepted local service, exact shipped HTML and four provider UI modules.
No actual keys, model, microphone or external provider. Optionally SKYPILOT_WEB_ROOT=extracted/app/web.
"""
import io,json,os,re,wave
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image
from playwright.sync_api import sync_playwright,expect
WEB=Path(os.getenv('SKYPILOT_WEB_ROOT') or Path(__file__).resolve().parents[1]/'web')
BASE='http://127.0.0.1:38942/';HOST='synthetic-provider.invalid:8443';PREFIX='https://'+HOST+'/team/alpha'
LABS={'chat-completions':'Chat Completions','responses':'Responses'}
HTML=re.sub(r'<script\b[^>]*\bsrc="/(?!(?:ai-assistant|core-settings|core-vision|core-voice)\.mjs")[^"]+"[^>]*></script>','',(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','synthetic-review'))
def state(mode,rev,audio=True):
 if mode is None:return dict(ok=True,configurationRevision=rev,provider='none',configured=False,model='',destination='',visionSupported=False,audioSupported=False,audioModel='',protocol='',inferenceUrl='',audioUrl='')
 return dict(ok=True,configurationRevision=rev,provider='remote',configured=True,model='synthetic-text',destination=HOST,visionSupported=True,audioSupported=audio,audioModel='synthetic-audio' if audio else '',protocol=mode,
             inferenceUrl=PREFIX+('/responses' if mode=='responses' else '/chat/completions'),audioUrl=PREFIX+'/audio/transcriptions' if audio else '')
def image():
 b=io.BytesIO();Image.new('RGB',(7,6),'blue').save(b,format='PNG');return {'name':'synthetic.png','mimeType':'image/png','buffer':b.getvalue()}
def audio():
 b=io.BytesIO()
 with wave.open(b,'wb') as wav:
  wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b'\x00\x00'*4800)
 return {'name':'synthetic.wav','mimeType':'audio/wav','buffer':b.getvalue()}
def run():
 passed=[];outside=[];errors=[];counts={};unexpected=[];contents=[];configs=[];holds=[];browserver=''
 with sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.environ.get('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--no-proxy-server','--disable-dev-shm-usage']);browserver=b.version
  for proto in LABS:
   c=b.new_context(viewport={'width':900,'height':760},locale='zh-CN',service_workers='block');p=c.new_page();p.set_default_timeout(5000);p.on('pageerror',lambda e:errors.append(str(e)))
   st={'value':state(None,1),'hold':False,'error':False,'wrongConfigure':False};old=len(contents);initial_configs=len(configs)
   def route(r):
    q=r.request
    if not q.url.startswith(BASE):outside.append('foreign');r.abort();return
    key=urlsplit(q.url).path.lstrip('/')
    if not key:r.fulfill(body=HTML,content_type='text/html;charset=utf-8');return
    if q.method=='GET':
     f=WEB/key
     assert f.parent==WEB and f.is_file() and f.suffix in ['.js','.mjs','.css'];r.fulfill(body=f.read_bytes(),content_type='text/css' if f.suffix=='.css' else 'text/javascript');return
    assert q.method=='POST' and q.header_value('x-skypilot-session')=='synthetic-review'
    counts[key]=counts.get(key,0)+1
    if key=='api/ai/status':assert q.post_data_json=={};r.fulfill(json=st['value']);return
    if key=='api/ai/configure':
     v=q.post_data_json; rev=st['value']['configurationRevision'];assert q.header_value('x-skypilot-ai-revision')==str(rev)
     assert v=={'protocol':proto,'baseUrl':PREFIX,'model':'synthetic-text','audioModel':'synthetic-audio','key':'madeup-for-this-test'}
     configs.append(v['protocol']);st['value']=state(proto,rev+1)
     fake=dict(st['value'])
     if st['wrongConfigure']:fake['model']='not-reviewed'
     r.fulfill(json=fake);return
    if key in ['api/ai/suggest','api/ai/vision','api/ai/transcribe']:
     assert q.header_value('x-skypilot-ai-revision')==str(st['value']['configurationRevision'])
     body=q.post_data_json;assert set(body)=={'api/ai/suggest':{'task','text'},'api/ai/vision':{'task','mime','base64'},'api/ai/transcribe':{'mime','base64'}}[key];contents.append((proto,key))
     if st['hold']:holds.append(r);return
     if st['error']:r.fulfill(status=503,json={'ok':False,'error':'fixture unavailable'});return
     r.fulfill(json=({'ok':True,'provider':'remote','text':'Synthetic audio receipt'} if key.endswith('transcribe') else {'ok':True,'provider':'remote','suggestion':{'kind':'summary','text':'Synthetic text receipt'}}));return
    unexpected.append(key);r.abort()
   c.route('**/*',route);p.goto(BASE,wait_until='networkidle')
   ms=lambda n:p.locator('#ms-'+n);a=lambda n:p.locator('#ai-'+n);v=lambda n:p.locator('#cv-'+n);voice=lambda n:p.locator('#voice-'+n)
   def ok(label,yes=True):assert yes,label;passed.append(proto+': '+label)
   p.locator('[data-open-model-settings]').first.click();expect(ms('protocol')).to_have_value('chat-completions')
   for key,val in [('base',PREFIX),('model','synthetic-text'),('audio','synthetic-audio'),('key','madeup-for-this-test')]:ms(key).fill(val)
   ms('protocol').select_option(proto)
   # Fixed public identifiers are not private credentials. Retain backend's exact >=8 threshold.
   for clash in [proto.upper(),'TRANSCRIPTIONS']:
    ms('key').fill(clash);ms('review').press('Enter');expect(ms('preview')).to_be_hidden();expect(ms('note')).to_contain_text('凭据与公开配置冲突')
    assert clash not in ms('note').inner_text() and len(contents)==old and len(configs)==initial_configs
   ok('credential/visible route collisions refused locally without echo or requests')
   ms('key').fill('madeup-for-this-test');ms('review').press('Enter');target=state(proto,2)
   expect(ms('protocol-preview')).to_have_text(LABS[proto]);expect(ms('chat-destination')).to_have_text(target['inferenceUrl']);expect(ms('audio-destination')).to_contain_text(target['audioUrl'])
   other='responses' if proto=='chat-completions' else 'chat-completions'
   ms('protocol').select_option(other);expect(ms('preview')).to_be_hidden();expect(ms('confirm')).to_be_disabled()
   ok('switch invalidates setup review without writing or inference',len(configs)==initial_configs and len(contents)==old)
   ms('protocol').select_option(proto);ms('review').press('Enter');ms('confirm').press('Enter')
   expect(ms('note')).to_contain_text('尚未调用');expect(ms('current')).to_contain_text(LABS[proto]);expect(ms('current')).to_contain_text(target['inferenceUrl']);expect(ms('key')).to_have_value('')
   expect(ms('prepare-sample')).to_be_enabled();ms('prepare-sample').press('Enter');expect(a('source')).not_to_have_value('');ok('setup + synthetic draft: zero content requests',len(contents)==old)
   a('clear').press('Enter');a('task').fill('summary');a('source').fill('Synthetic note.');a('preview').press('Enter');expect(a('destination')).to_contain_text(target['inferenceUrl']);expect(a('destination')).to_contain_text(LABS[proto]);expect(a('destination')).to_contain_text('synthetic-text')
   expect(a('confirm')).to_be_enabled();expect(a('confirm')).to_be_visible();a('confirm').press('Enter');expect(a('output')).to_have_text('Synthetic text receipt');ok('text reviewed destination, exactly one request',contents[old:]==[(proto,'api/ai/suggest')]);n=len(contents)
   p.locator('#core-vision-wrap > summary').click();v('file').set_input_files(image());expect(v('image')).to_be_visible();v('task').fill('Synthetic image question');v('review').press('Enter')
   for value in [LABS[proto],target['inferenceUrl'],'synthetic-text']:expect(v('destination')).to_contain_text(value)
   v('confirm').press('Enter');expect(v('output')).to_have_text('Synthetic text receipt');ok('vision uses same displayed inference URL, exactly one request',contents[n:]==[(proto,'api/ai/vision')]);n=len(contents)
   p.locator('#core-voice-wrap > summary').click();voice('file').set_input_files(audio());expect(voice('preview')).to_be_enabled();voice('preview').press('Enter')
   for value in [LABS[proto],target['audioUrl'],'synthetic-audio']:expect(voice('destination')).to_contain_text(value)
   assert target['inferenceUrl'] not in voice('destination').inner_text();voice('confirm').press('Enter');expect(voice('transcript')).to_have_value('Synthetic audio receipt')
   ok('audio consent names independent transcription route and audio model; one transcription, zero text requests',contents[n:]==[(proto,'api/ai/transcribe')]);n=len(contents)
   a('task').fill('rewrite');a('preview').press('Enter');expect(a('confirm')).to_be_visible()
   st['value']=state(other,2);expect(a('confirm')).to_be_enabled();expect(a('confirm')).to_be_visible();a('confirm').press('Enter');expect(a('source')).to_have_value('');expect(a('output')).to_have_text('')
   ok('same host/model/revision switched protocol before confirm: no send; old output discarded',len(contents)==n)
   # Missing metadata is not treated as the default Chat protocol.
   bad=state(proto,3);bad.pop('inferenceUrl');st['value']=bad;a('refresh').press('Enter');expect(a('status')).to_contain_text('无法确认')
   a('task').fill('summary');a('source').fill('Synthetic only');expect(a('preview')).to_be_disabled();ok('incomplete remote status fails closed',len(contents)==n)
   st['value']=state(proto,4);a('refresh').press('Enter');expect(a('preview')).to_be_enabled()
   a('preview').press('Enter');st['error']=True;expect(a('confirm')).to_be_enabled();expect(a('confirm')).to_be_visible();a('confirm').press('Enter');expect(a('state')).to_contain_text('不会自动重发');p.wait_for_timeout(80)
   ok('failed provider yields one local submit, no switch/retry',contents[n:]==[(proto,'api/ai/suggest')]);st['error']=False;n=len(contents)
   a('preview').press('Enter');st['hold']=True;expect(a('confirm')).to_be_enabled();expect(a('confirm')).to_be_visible();a('confirm').press('Enter');p.wait_for_timeout(70);assert len(holds)==1
   st['value']=state(other,5);holds.pop().fulfill(json={'ok':True,'provider':'remote','suggestion':{'kind':'summary','text':'stale synthetic'}})
   expect(a('source')).to_have_value('');expect(a('output')).to_have_text('');expect(a('evidence')).to_be_hidden()
   ok('post-send config change suppresses late answer/evidence and does not repeat request',contents[n:]==[(proto,'api/ai/suggest')]);st['hold']=False
   # A second same-host prefix is NOT interchangeable, even with unchanged model/protocol/revision.
   n=len(contents);v('file').set_input_files(image());expect(v('image')).to_be_visible();v('task').fill('Second image?');v('review').press('Enter')
   expect(v('destination')).to_contain_text(PREFIX)
   st['value']={**st['value'],'inferenceUrl':st['value']['inferenceUrl'].replace('/team/alpha/','/team/beta/'),'audioUrl':st['value']['audioUrl'].replace('/team/alpha/','/team/beta/')}
   v('confirm').press('Enter');expect(v('image')).to_be_hidden()
   ok('same host with changed tenant prefix invalidates approved image before send',len(contents)==n)
   voice('file').set_input_files(audio());expect(voice('preview')).to_be_enabled();voice('preview').press('Enter');expect(voice('destination')).to_contain_text('/team/beta/audio/transcriptions')
   st['value']={**st['value'],'audioUrl':st['value']['inferenceUrl']};voice('confirm').press('Enter');expect(voice('confirm')).to_be_hidden()
   ok('audio cannot be handed to the text endpoint from a malformed post-review status',len(contents)==n)
   st['value']=state(other,6);st['wrongConfigure']=True
   ms('refresh').press('Enter');expect(ms('current')).to_contain_text(LABS[other])
   for key,val in [('base',PREFIX),('model','synthetic-text'),('audio','synthetic-audio'),('key','madeup-for-this-test')]:ms(key).fill(val)
   ms('protocol').select_option(proto);ms('review').press('Enter');ms('confirm').press('Enter')
   expect(ms('note')).to_contain_text('未取得本机服务的成功回执');expect(ms('key')).to_have_value('')
   ok('unexpected configure receipt is not success and cannot retry or leak key',len(configs)==initial_configs+2 and len(contents)==n and 'madeup-for-this-test' not in p.locator('body').inner_text())
   assert p.evaluate('localStorage.length+sessionStorage.length===0')
   c.close()
  b.close()
 assert not unexpected and not outside and not errors,(unexpected,outside,errors)
 print(json.dumps({'checks':len(passed),'cases':passed,'counts':counts,'explicitSyntheticSetupWrites':len(configs),'contentPosts':len(contents),'chromium':browserver,'offOriginAttempts':0,'liveProviderCalls':0,'scope':'loopback-intercepted HTML/JSON fixture, not a live provider'},ensure_ascii=False,indent=2))
if __name__=='__main__':run()
