"""Real packaged loopback service + actual Chromium file chooser/download. Only
manufactured drafts, local mock (one explicit output), and local disconnect.
Status/restore behavior observed via UI; delayed FileReader only controls delivery.
"""
import argparse,hashlib,json,os,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect,sync_playwright
def canonical(t,s):return (json.dumps({'format':'skypilot-ai-draft','version':1,'task':t,'source':s},ensure_ascii=False,indent=2)+'\n').encode()
def sha(d):return hashlib.sha256(d).hexdigest()
def run(a):
 sys.path.insert(0,str(Path(a.tests).resolve()));from ai_acceptance import running
 task='checklist';source='  合成笔记：周五归还蓝色样册 🌿  \n\n周一核对灯具\t备注\n'
 partial='  未完成的周五交接任务  ';checks=[];outs=[];posts=[];errors=[];downloads=[];read_n=[]
 def check(tag,test=True):assert test,tag;checks.append(tag)
 with tempfile.TemporaryDirectory(prefix='sky-draft-backup-') as temp,sync_playwright() as pw:
  root=Path(temp);saved=root/'第一天完整草稿.json';small=root/'第一天未完任务.json';neighbor=root/'不应读取.json';neighbor.write_bytes(b'unselected-private-fixture');near0=neighbor.read_bytes()
  b=pw.chromium.launch(executable_path=a.browser,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server']);version=b.version
  def open(s):
   c=b.new_context(accept_downloads=True,service_workers='block',locale='zh-CN',viewport={'width':1180,'height':820});p=c.new_page();p.set_default_timeout(5000);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(d.suggested_filename))
   def gate(r):
    q=r.request
    if not q.url.startswith(s.url+'/'):outs.append(True);r.abort();return
    if q.method=='POST':posts.append((urlsplit(q.url).path,q.post_data_json))
    r.continue_()
   c.route('**/*',gate)
   p.add_init_script("""(()=>{window.fixture={reads:0,writes:0,delay:false,pending:null};const o=FileReader.prototype.readAsArrayBuffer;
     FileReader.prototype.readAsArrayBuffer=function(...xs){fixture.reads++;if(fixture.delay){const next=this.onload;this.onload=()=>fixture.pending=()=>next.call(this)}return o.apply(this,xs)};
     const z=Storage.prototype.setItem;Storage.prototype.setItem=function(...xs){fixture.writes++;return z.apply(this,xs)}})()""")
   p.goto(s.url,wait_until='networkidle');return c,p
  ai=lambda p,k:p.locator('#ai-'+k);ab=lambda p,k:p.locator('#adb-'+k)
  def show(p):
   if not ab(p,'panel').evaluate('e=>e.open'):p.locator('#adb-panel > summary').click()
  def clear(p):
   if ai(p,'clear').is_enabled():ai(p,'clear').click()
  def fields(p,t,s):ai(p,'task').fill(t);ai(p,'source').fill(s)
  def save(p,d,t,s):
   show(p);ab(p,'save').click();expect(ab(p,'save-review')).to_be_visible()
   assert ab(p,'save-task').text_content()==t and ab(p,'save-source').text_content()==s
   assert ab(p,'save-json').text_content().encode()==canonical(t,s)
   with p.expect_download() as dl:ab(p,'download').click()
   dl.value.save_as(str(d));return d.read_bytes()
  def select(p,item):
   with p.expect_file_chooser() as choice:ab(p,'file').click()
   before=p.evaluate('fixture.reads');choice.value.set_files(str(item));assert p.evaluate('fixture.reads')==before
  def select_bytes(p,data,name='sample.json'):
   before=p.evaluate('fixture.reads');ab(p,'file').set_input_files(dict(name=name,mimeType='application/json',buffer=data));assert p.evaluate('fixture.reads')==before
  def read(p):ab(p,'read').click();expect(ab(p,'restore-review')).to_be_visible()
  def delayed(p,d=saved):
   select(p,d);p.evaluate('fixture.delay=true;fixture.pending=null');ab(p,'read').click()
   for _ in range(120):
    if p.evaluate('typeof fixture.pending==="function"'):break
    p.wait_for_timeout(30)
   else:raise AssertionError('delayed real FileReader callback did not arrive')
  def release(p):p.evaluate('fixture.delay=false;fixture.pending();fixture.pending=null')
  def real_calls():return [v for k,v in posts if k=='/api/ai/suggest']
  def no_storage(p):return p.evaluate('!fixture.writes&&!localStorage.length&&!sessionStorage.length')
  with running([str(Path(a.exe).resolve())],{'SKYPILOT_AI_MODE':'mock'}) as s:
   c,p=open(s);expect(ai(p,'status')).to_contain_text('本机模拟');show(p)
   fields(p,partial,'');check('Partial task-only draft is saveable; restore cannot overwrite current nonempty input.',ab(p,'save').is_enabled() and ab(p,'file').is_disabled())
   ab(p,'save').click();ab(p,'save-cancel').click();check('Cancel export retains partial draft and makes no download.',ai(p,'task').input_value()==partial and not downloads)
   ab(p,'save').click();ai(p,'task').fill(partial+'改');expect(ab(p,'save-review')).to_be_hidden();check('Editing task invalidates previous exact save confirmation, no download.',not downloads and ab(p,'download').is_disabled())
   ai(p,'task').fill(partial);small_bytes=save(p,small,partial,'')
   check('Partial backup reopened exact UTF-8 from real downloaded file.',small_bytes==canonical(partial,''))
   clear(p);fields(p,task,source);ai(p,'preview').click();expect(ai(p,'review')).to_be_visible();check('Pending inference review blocks backup, no model call.',ab(p,'save').is_disabled() and not real_calls())
   ai(p,'cancel').click();ai(p,'preview').click();ai(p,'confirm').click();expect(ai(p,'result')).to_be_visible()
   answer=ai(p,'output').text_content();assert answer!=source
   data=save(p,saved,task,source)
   check('Completed answer is NOT saved; only exact main fields. Original response persists unchanged.',data==canonical(task,source) and set(json.loads(data))=={'format','version','task','source'} and ai(p,'output').text_content()==answer)
   check('No backup read or extra model inference; completed answer blocks restoring over existing data.',p.evaluate('fixture.reads')==0 and ab(p,'file').is_disabled() and real_calls()==[{'task':task,'text':source}] and no_storage(p))
   read_n.append(p.evaluate('fixture.reads'));c.close()
  # Stop first service, start new offline service/context. No automatic restore.
  with running([str(Path(a.exe).resolve())],{}) as s:
   c,p=open(s);expect(ai(p,'status')).to_contain_text('未配置');show(p)
   check('New service/browser process context has neither draft nor automatic restore or provider.',ai(p,'task').input_value()==ai(p,'source').input_value()=='' and not ab(p,'restore-review').is_visible())
   select(p,small);ab(p,'read').evaluate('e=>e.click()');check('Selection and programmatic button cannot read a file.',p.evaluate('fixture.reads')==0)
   read(p);expect(ai(p,'task')).to_have_value('');check('Partial backup preview is exact and does not populate fields before approval.',ab(p,'restore-task').text_content()==partial and ab(p,'restore-source').text_content()=='')
   ab(p,'restore-confirm').evaluate('e=>e.click()');expect(ai(p,'task')).to_have_value('')
   ab(p,'restore-confirm').click();expect(ai(p,'task')).to_have_value(partial);expect(ai(p,'source')).to_have_value('')
   check('Trusted restore fills only partial task; offline mode and no inference remain.',len(real_calls())==1 and ai(p,'preview').is_disabled())
   clear(p);select(p,saved);read(p);ab(p,'restore-cancel').click();check('Cancel full restore leaves empty original draft.',ai(p,'task').input_value()==ai(p,'source').input_value()=='' and not ab(p,'restore-review').is_visible())
   select(p,saved);read(p);fields(p,'正在输入','自己的临时草稿');expect(ab(p,'restore-review')).to_be_hidden()
   check('Real input while a file preview is pending cannot be overwritten; old confirmation invalidated.',ai(p,'source').input_value()=='自己的临时草稿' and ab(p,'restore-confirm').is_disabled() and ab(p,'file').is_disabled())
   clear(p)
   malformed=[(b'\xff\xfe\x00','broken.json','不是有效的 UTF-8'),(data.replace(b'"version": 1',b'"version": 3'),'v3.json','不是本工具的 v1'),(data.replace(b'"version": 1',b'"version": 7,\n  "version": 1'),'dupe.json','不是本工具原样导出'),(data.replace(b'"source":',b'"model": "fake",\n  "source":'),'extra.json','含额外字段'),(b'X'*32769,'large.json','不超过 32 KiB'),(data,'wrong.txt','不超过 32 KiB')]
   for blob,name,why in malformed:
    select_bytes(p,blob,name)
    if ab(p,'read').is_enabled():ab(p,'read').click()
    expect(ab(p,'state')).to_contain_text(why);expect(ab(p,'restore-review')).to_be_hidden()
    assert ai(p,'source').input_value()==ai(p,'task').input_value()==''
   check('Malformed encoding/version/duplicate/extra metadata, size and extension fail closed.')
   select_bytes(p,b'broken JSON','invalid.json');ab(p,'read').focus();ab(p,'read').press('Enter')
   expect(ab(p,'state')).to_contain_text('不是本工具的 v1');expect(ab(p,'file')).to_be_focused()
   check('Keyboard read failure returns to the file picker instead of stranding focus.')
   delayed(p);ai(p,'task').focus();release(p);expect(ab(p,'restore-review')).to_be_visible();expect(ai(p,'task')).to_be_focused();ab(p,'restore-cancel').click()
   check('Slow successful read does not steal focus from another control the user reached meanwhile.')
   delayed(p);ab(p,'restore-cancel').click();release(p);check('Late reader result after cancel cannot re-stage preview.',not ab(p,'restore-review').is_visible())
   delayed(p);fields(p,'另一件工作','禁止覆盖');release(p);check('Late reader after newly typed draft cannot overwrite or restore.',ai(p,'source').input_value()=='禁止覆盖' and not ab(p,'restore-review').is_visible())
   clear(p);delayed(p);p.locator('#stop').click();release(p);check('Delayed reader after global Stop cannot repopulate cleared draft.',ai(p,'source').input_value()==ai(p,'task').input_value()=='' and not ab(p,'restore-review').is_visible())
   # Changing model/session data locally invalidates any old pending file approval; no actual provider can be contacted.
   show(p);select(p,saved);read(p)
   status=s.api('/api/ai/status',{})
   updated=s.api('/api/ai/configure',{'baseUrl':'https://draft-fixture.invalid/v1','model':'fictional-text','protocol':'chat-completions','key':'synthetic-unusable-value','audioModel':''},headers={'X-SkyPilot-AI-Revision':str(status['configurationRevision'])})
   ai(p,'refresh').click();expect(ai(p,'status')).to_contain_text('draft-fixture.invalid');expect(ab(p,'restore-review')).to_be_hidden()
   check('Real local configuration revision changed; next status refresh invalidates pending import approval, no inference.')
   s.api('/api/ai/disconnect',{},headers={'X-SkyPilot-AI-Revision':str(updated['configurationRevision'])});ai(p,'refresh').click()
   # Reopen and explicitly confirm only the selected backup, then use model review guard if ever configured (currently offline).
   expect(ai(p,'status')).to_contain_text('未配置');show(p);select(p,saved);read(p)
   check('Complete import preview renders exact fields.',ab(p,'restore-task').text_content()==task and ab(p,'restore-source').text_content()==source)
   ab(p,'restore-confirm').click();expect(ai(p,'task')).to_have_value(task);expect(ai(p,'source')).to_have_value(source)
   check('Full restore only inserts two reviewed fields and cannot trigger inference; original downloads and unrelated neighbor unchanged.',len(real_calls())==1 and ai(p,'preview').is_disabled() and saved.read_bytes()==data and small.read_bytes()==small_bytes and neighbor.read_bytes()==near0 and no_storage(p))
   if a.screenshot:show(p);p.locator('#adb-panel').scroll_into_view_if_needed();p.screenshot(path=a.screenshot)
   read_n.append(p.evaluate('fixture.reads'));c.close()
  check('No foreign browser requests or uncaught page errors; no settings, document, or media API calls.',not outs and not errors and not {k for k,v in posts}&{'/api/ai/vision','/api/ai/transcribe','/api/docx/read','/api/pptx/read','/api/ai/configure','/api/ai/disconnect'})
  b.close();return {'mode':'actual new service lifetime and actual Chromium downloads/file pickers; one built-in mock, controlled delayed file callbacks','chromium':version,'passed':len(checks),'checks':checks,'partialBackupBytes':len(small_bytes),'partialSHA256':sha(small_bytes),'fullBackupBytes':len(data),'fullSHA256':sha(data),'downloads':downloads,'fileReadsByProcess':read_n,'explicitLocalMockCalls':len(real_calls()),'separateLocalConfigurationChanges':2,'liveProviderCalls':0,'externalRequests':0,'storageWrites':0}
if __name__=='__main__':
 p=argparse.ArgumentParser();[p.add_argument('--'+k,required=True) for k in ['tests','exe','browser']];p.add_argument('--screenshot');print(json.dumps(run(p.parse_args()),ensure_ascii=False,indent=2))
