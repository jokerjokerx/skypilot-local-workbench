"""Two real Chromium tabs over one actual SkyPilot loopback service.
Synthetic local JSON only; delayed reader callbacks expose stale restoration risk.
"""
import argparse,json,sys
from pathlib import Path
from playwright.sync_api import expect,sync_playwright
def run(a):
 sys.path.insert(0,str(Path(a.tests).resolve()));from ai_acceptance import running
 def data(v):return (json.dumps({'format':'skypilot-ai-draft','version':1,'task':'合成任务 '+v,'source':'合成原文 '+v},ensure_ascii=False,indent=2)+'\n').encode()
 with running([str(Path(a.exe).resolve())],{}) as svc,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=a.browser,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  c=b.new_context(locale='zh-CN',service_workers='block');outside=[];errors=[];posts=[];checks=[]
  def ck(s,v=True):assert v,s;checks.append(s)
  def guard(r):
   if not r.request.url.startswith(svc.url+'/'):outside.append(1);r.abort();return
   if r.request.method=='POST':posts.append(r.request.url)
   r.continue_()
  c.route('**/*',guard)
  c.add_init_script("""(()=>{window.delayRead=false;window.late=null;const old=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(...xs){if(delayRead){const cb=this.onload;this.onload=()=>late=()=>cb.call(this)}return old.apply(this,xs)}})()""")
  x,y=c.new_page(),c.new_page();ab=lambda p,i:p.locator('#adb-'+i);ai=lambda p,i:p.locator('#ai-'+i)
  for p in (x,y):
   p.set_default_timeout(5000);p.on('pageerror',lambda e:errors.append(str(e)));p.goto(svc.url);expect(ai(p,'status')).to_contain_text('未配置');p.locator('#adb-panel > summary').click()
  def choose(p,label):ab(p,'file').set_input_files(dict(name=label+'.json',mimeType='application/json',buffer=data(label)));expect(ab(p,'read')).to_be_enabled()
  choose(x,'TAB A');x.evaluate('delayRead=true;late=null');ab(x,'read').click()
  for _ in range(100):
   if x.evaluate('typeof late==="function"'):break
   x.wait_for_timeout(30)
  else:raise AssertionError('delayed callback not ready')
  choose(y,'TAB B');ab(y,'read').click();expect(ab(y,'restore-review')).to_be_visible();expect(ab(y,'restore-source')).to_have_text('合成原文 TAB B')
  ck('Each tab holds only its selected file; A delayed with no preview, B independently reviewed exact B content.',not ab(x,'restore-review').is_visible() and ai(x,'source').input_value()==ai(y,'source').input_value()=='')
  y.bring_to_front();y.locator('#stop').click()
  expect(ab(y,'restore-review')).to_be_hidden();expect(ab(x,'read')).to_be_disabled();expect(ab(x,'restore-cancel')).to_be_disabled()
  x.evaluate('delayRead=false;late();late=null')
  ck('Real global Stop from B invalidates A in-flight reader and B prepared restore; late callback cannot restore either.',not ab(x,'restore-review').is_visible() and not ab(y,'restore-review').is_visible() and ai(x,'source').input_value()==ai(y,'source').input_value()=='')
  # Each user can explicitly resume from a newly selected file. Restored sources and fields remain isolated until global stop.
  choose(x,'TAB A');ab(x,'read').click();ab(x,'restore-confirm').click();expect(ai(x,'source')).to_have_value('合成原文 TAB A');expect(ai(y,'source')).to_have_value('')
  choose(y,'TAB B');ab(y,'read').click();ab(y,'restore-confirm').click();expect(ai(y,'source')).to_have_value('合成原文 TAB B');expect(ai(x,'source')).to_have_value('合成原文 TAB A')
  ck('Two explicit resumes restore independent exact drafts, never cross-fill.')
  x.bring_to_front();x.locator('#stop').click();expect(ai(x,'task')).to_have_value('');expect(ai(y,'task')).to_have_value('');expect(ai(y,'source')).to_have_value('')
  ck('Global Stop after both explicit resumes clears both transient drafts.')
  ck('No page errors, other origins, online model or document calls.',not outside and not errors and not any(p.endswith(('/api/ai/suggest','/api/ai/configure','/api/docx/read','/api/pptx/read','/api/ai/vision')) for p in posts))
  v=b.version;c.close();b.close();return {'mode':'actual loopback service, two live tabs, controlled delayed local FileReader callback','chromium':v,'passed':len(checks),'checks':checks,'externalRequests':0,'modelCalls':0}
if __name__=='__main__':
 p=argparse.ArgumentParser();[p.add_argument('--'+k,required=True) for k in ['tests','exe','browser']];print(json.dumps(run(p.parse_args()),ensure_ascii=False,indent=2))
