"""Actual first-run app under explicitly unavailable browser media/speech APIs;
local fallback verification and long, ordinary names. No real mic, app launch
or external network. The unavailable interfaces are capability simulations."""
import io,json,os,sys
from PIL import Image
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,os.environ['SKYPILOT_TEST_HELPERS'])
from ai_acceptance import running
EXE=os.environ['SKYPILOT_TEST_BIN'];CHROME=os.environ['SKYPILOT_CHROMIUM'];BASELINE='--baseline' in sys.argv
r=io.BytesIO();Image.new('RGB',(140,100),(30,80,150)).save(r,'PNG');PNG=r.getvalue()
NAME='A'*100+'-notes-20261224.json'
ALT='A'*100+'-notes-20261225.json'
AI=json.dumps({'format':'skypilot-ai-draft','version':1,'task':'合成任务','source':'合成源文本'},indent=2,ensure_ascii=False).encode()+b'\n'
CHECK=json.dumps({'format':'skypilot-checklist','version':1,'items':[{'text':'合成事项','checked':False}]},indent=2,ensure_ascii=False).encode()+b'\n'
def report(**kw):print(json.dumps(kw,ensure_ascii=False),flush=True)
with sync_playwright() as pw:
 with running([EXE],{}) as server:
  b=pw.chromium.launch(headless=True,executable_path=CHROME,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
  for width,height in [(320,640),(465,765),(1280,800)]:
   c=b.new_context(locale='zh-CN',viewport={'width':width,'height':height},service_workers='block')
   p=c.new_page();p.set_default_timeout(5000);calls=[];foreign=[];errors=[]
   def guard(rt):
    q=rt.request
    if not q.url.startswith(server.url+'/'):foreign.append(q.url);return rt.abort()
    if q.method=='POST':
     path=urlsplit(q.url).path;calls.append(path)
     if path not in ['/api/ai/status','/api/ocr/status','/api/desktop/status']:return rt.abort()
    rt.continue_()
   c.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
   p.add_init_script("""(()=>{
    if(navigator.mediaDevices){for(const k of ['getUserMedia','getDisplayMedia'])Object.defineProperty(navigator.mediaDevices,k,{value:undefined,configurable:true})}
    for(const k of ['speechSynthesis','SpeechSynthesisUtterance','SpeechRecognition','webkitSpeechRecognition'])Object.defineProperty(window,k,{value:undefined,configurable:true})
   })()""")
   p.goto(server.url,wait_until='networkidle');expect(p.locator('#ai-setup')).to_be_visible()
   expect(p.locator('#ai-status')).to_contain_text('未配置在线模型')
   p.locator('#core-voice-wrap > summary').press('Enter')
   f=lambda k:p.locator('#voice-'+k)
   expect(f('record')).to_be_disabled();expect(f('status')).to_contain_text('未提供麦克风录音')
   expect(p.locator('#dict-check')).to_be_disabled();expect(p.locator('#dict-start')).to_be_disabled()
   expect(p.locator('#dict-status')).to_contain_text('仍可直接打字')
   f('transcript').fill('虚构日常便笺，不需要录音')
   speak=p.locator('[data-speak-for=voice-transcript]')
   speak.get_by_role('button',name='朗读这段：语音文字草稿').press('Enter')
   expect(speak.get_by_role('status')).to_contain_text('不支持可核验的本机朗读')
   expect(f('transcript')).to_have_value('虚构日常便笺，不需要录音')
   f('handoff').press('Enter');expect(p.locator('#ai-source')).to_have_value('虚构日常便笺，不需要录音')
   p.locator('#ai-clear').press('Enter');expect(p.locator('#ai-source')).to_have_value('')
   p.locator('#core-vision-wrap > summary').press('Enter');v=lambda k:p.locator('#cv-'+k)
   expect(v('shot')).to_be_disabled()
   expect(p.locator('#core-vision')).to_contain_text('仍可选择 PNG 或 JPEG 图片')
   with p.expect_file_chooser() as choose:v('file').press('Enter')
   choose.value.set_files({'name':'selected-preview.png','mimeType':'image/png','buffer':PNG})
   expect(v('image')).to_be_visible();expect(v('review')).to_be_disabled()
   v('ocr').locator('summary').press('Enter')
   v('ocr-status').press('Enter');expect(v('ocr-state')).to_contain_text('不会切换到在线识图')
   expect(v('image')).to_be_visible();expect(v('ocr-read')).to_be_hidden()
   p.locator('#desktop-apps > summary').press('Enter')
   p.locator('#desktop-apps-check').press('Enter')
   expect(p.locator('#desktop-apps-status')).to_contain_text('未启用图形桌面启动')
   assert p.locator('#desktop-apps-list button:enabled').count()==0
   report(case='first-start offline hardware fallback with working manual text and selected image',width=width,readOnlyCalls=calls.copy(),status='PASS',actualOCRUnavailable=True)
   # A realistic, valid ASCII filename near local filesystem limits can
   # be a long unbroken word at narrow window. No file data has to be read
   # to reproduce the status label's geometry.
   p.locator('#adb-panel > summary').press('Enter')
   with p.expect_file_chooser() as choose:p.locator('#adb-file').press('Enter')
   choose.value.set_files({'name':NAME,'mimeType':'application/json','buffer':AI})
   expect(p.locator('#adb-file-info')).to_contain_text('尚未读取内容')
   def bounds(el):
      return el.evaluate("""e=>{const r=e.getBoundingClientRect();return {page:document.documentElement.scrollWidth,viewport:innerWidth,
        local:e.scrollWidth,client:e.clientWidth,right:r.right,statusText:e.textContent}}""")
   geo=bounds(p.locator('#adb-file-info'));report(case='valid long AI draft backup filename',width=width,**geo)
   if not BASELINE:assert geo['page']<=width and geo['local']<=geo['client']+1,geo
   if not BASELINE:
    expect(p.locator('#adb-file-info')).to_contain_text('-notes-20261224.json');expect(p.locator('#adb-file-info')).to_contain_text('名称已缩短')
   first=geo['statusText']
   with p.expect_file_chooser() as choose:p.locator('#adb-file').press('Enter')
   choose.value.set_files({'name':ALT,'mimeType':'application/json','buffer':AI})
   alt=bounds(p.locator('#adb-file-info'));report(case='same-prefix different-tail AI backup labels',width=width,distinct=first!=alt['statusText'],**alt)
   if not BASELINE:assert first!=alt['statusText'] and '-notes-20261225.json' in alt['statusText'] and '名称已缩短' in alt['statusText'] and alt['page']<=width
   p.locator('#adb-read').press('Enter');expect(p.locator('#adb-restore-review-title')).to_be_focused()
   expect(p.locator('#adb-restore-task')).to_have_text('合成任务');expect(p.locator('#adb-restore-source')).to_have_text('合成源文本')
   expect(p.locator('#ai-task')).to_have_value('');expect(p.locator('#ai-source')).to_have_value('')
   geo=bounds(p.locator('#adb-file-info'));report(case='long AI backup actually read-then-previewed, source unchanged, keyboard at title',width=width,**geo)
   if not BASELINE:assert geo['page']<=width and geo['local']<=geo['client']+1,geo
   p.locator('#adb-restore-cancel').press('Enter');expect(p.locator('#adb-file')).to_be_focused()
   with p.expect_file_chooser() as choose:p.locator('#dc-restore-file').press('Enter')
   choose.value.set_files({'name':NAME,'mimeType':'application/json','buffer':CHECK})
   geo=bounds(p.locator('#dc-restore-meta'));report(case='valid long checklist backup filename',width=width,**geo)
   if not BASELINE:assert geo['page']<=width and geo['local']<=geo['client']+1,geo
   if not BASELINE:
    expect(p.locator('#dc-restore-meta')).to_contain_text('-notes-20261224.json');expect(p.locator('#dc-restore-meta')).to_contain_text('名称已缩短')
   first=geo['statusText']
   with p.expect_file_chooser() as choose:p.locator('#dc-restore-file').press('Enter')
   choose.value.set_files({'name':ALT,'mimeType':'application/json','buffer':CHECK})
   alt=bounds(p.locator('#dc-restore-meta'));report(case='same-prefix different-tail checklist backup labels',width=width,distinct=first!=alt['statusText'],**alt)
   if not BASELINE:assert first!=alt['statusText'] and '-notes-20261225.json' in alt['statusText'] and '名称已缩短' in alt['statusText'] and alt['page']<=width
   p.locator('#dc-restore-read').press('Enter');expect(p.locator('#dc-restore-title')).to_be_focused()
   expect(p.locator('#dc-restore-items')).to_contain_text('合成事项');expect(p.locator('#dc-items li')).to_have_count(0)
   geo=bounds(p.locator('#dc-restore-meta'));report(case='long checklist backup read and preview exact; old list unaffected, keyboard at title',width=width,**geo)
   if not BASELINE:assert geo['page']<=width and geo['local']<=geo['client']+1,geo
   p.locator('#dc-restore-cancel').press('Enter');expect(p.locator('#dc-restore-file')).to_be_focused()
   assert not foreign and not errors and all(k in ['/api/ai/status','/api/ocr/status','/api/desktop/status'] for k in calls)
   c.close()
  b.close()
 with running([EXE],{'SKYPILOT_AI_MODE':'mock'}) as server:
  b=pw.chromium.launch(headless=True,executable_path=CHROME,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  ctx=b.new_context(locale='zh-CN',viewport={'width':320,'height':640},service_workers='block',accept_downloads=True)
  p=ctx.new_page();p.set_default_timeout(5000);calls=[];foreign=[];errors=[]
  def guard(rt):
   q=rt.request
   if not q.url.startswith(server.url+'/'):foreign.append(q.url);return rt.abort()
   if q.method=='POST':
    path=urlsplit(q.url).path;calls.append(path)
    if path not in ['/api/ai/status','/api/ai/suggest','/api/desktop/draft/status']:return rt.abort()
   rt.continue_()
  ctx.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.goto(server.url,wait_until='networkidle')
  task='虚构工作便签：周五十点交回样本。'
  p.locator('#ai-task').fill('rewrite');p.locator('#ai-source').fill(task)
  p.locator('#ai-preview').press('Enter');expect(p.locator('#ai-review-title')).to_be_focused();p.keyboard.press('Tab');expect(p.locator('#ai-confirm')).to_be_focused();p.locator('#ai-confirm').press('Enter')
  expect(p.locator('#ai-output')).to_have_text(task)
  p.locator('#native-draft-panel > summary').press('Enter')
  expect(p.locator('#native-draft-mode')).to_contain_text('仍可下载新的 TXT')
  expect(p.locator('#native-draft-start')).to_be_disabled()
  with p.expect_download() as downloaded:p.locator('#ai-download').press('Enter')
  assert downloaded.value.path().read_bytes()==task.encode('utf-8')
  assert not foreign and not errors and calls.count('/api/ai/suggest')==1
  report(case='native editor unavailable, existing manual TXT download still yields exact UTF-8',width=320,actualNativeUnavailable=True,readOnlyCalls=calls,external=0,errors=0,localMock=1)
  ctx.close();b.close()

