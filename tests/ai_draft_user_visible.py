"""Real local workbench QA: input-label links, named review region, long
selected file names, no hidden truncation, exact max-length draft restore.
No provider or actual user data.
"""
import argparse,json,sys
from pathlib import Path
from playwright.sync_api import expect,sync_playwright
def canonical(t,s):return (json.dumps({'format':'skypilot-ai-draft','version':1,'task':t,'source':s},ensure_ascii=False,indent=2)+'\n').encode()
def run(a):
 sys.path.insert(0,str(Path(a.tests).resolve()));from ai_acceptance import running
 cases=[];outside=[];errors=[];posts=[]
 def ck(t,b=True,**meta):cases.append({'check':t,'pass':bool(b),**meta})
 with running([str(Path(a.exe).resolve())],{}) as svc,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=a.browser,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  c=b.new_context(locale='zh-CN',service_workers='block',viewport={'width':465,'height':765});p=c.new_page();p.set_default_timeout(5000);p.on('pageerror',lambda e:errors.append(str(e)))
  def gate(r):
   if not r.request.url.startswith(svc.url+'/'):outside.append(1);r.abort();return
   if a.project_label and r.request.url==svc.url+'/local-file-label.mjs':
    # Preliminary old-service projection only; final release must serve the
    # new helper from its own static allowlist without this test interception.
    r.fulfill(content_type='application/javascript',body=Path(a.project_label).read_bytes());return
   if r.request.method=='POST':posts.append(r.request.url)
   r.continue_()
  c.route('**/*',gate);p.goto(svc.url,wait_until='networkidle');ab=lambda k:p.locator('#adb-'+k);ai=lambda k:p.locator('#ai-'+k)
  expect(ai('status')).to_contain_text('未配置');p.locator('#adb-panel > summary').press('Enter')
  ck('File input has real label control linkage and unique ID.',p.locator('label[for="adb-file"]').evaluate("e=>e.control?.id==='adb-file'") and p.locator('#adb-file').count()==1)
  ck('Backup disclosure toggles by keyboard and retains named summary.',ab('panel').evaluate('e=>e.open') and '草稿备份' in p.locator('#adb-panel > summary').text_content())
  # Two plausible long file basenames differ at meaningful suffix. Content and size are deliberately equal.
  prefix='handoff-weekly-'+('x'*82)+'e\u0301'+'🌿'
  data=canonical('检查交接','虚构笔记')
  def choose(name,d=data):
   with p.expect_file_chooser() as ch:ab('file').press('Enter')
   ch.value.set_files(dict(name=name,mimeType='application/json',buffer=d))
   expect(ab('read')).to_be_enabled();return ab('file-info').text_content()
  labels=[];after=[]
  for suffix in ('OLD.json','NEW.json'):
   name=prefix+suffix;labels.append(choose(name));ab('read').press('Enter');expect(ab('restore-review')).to_be_visible();after.append(ab('file-info').text_content())
   if suffix=='NEW.json':
    loc=p.get_by_role('region',name='核对将填入空白草稿的完整文字')
    ck('Restore review is a named accessibility region discoverable by role and title.',loc.count()==1)
    p.set_viewport_size({'width':320,'height':640})
    size=ab('file-info').evaluate('e=>({client:e.clientWidth,scroll:e.scrollWidth,viewport:innerWidth,document:document.documentElement.scrollWidth})')
    ck('Long displayed name wraps within compact 320px viewport.',size['scroll']<=size['client']+1 and size['document']<=size['viewport']+1,measured=size)
    p.set_viewport_size({'width':465,'height':765})
   ab('restore-cancel').press('Enter')
  ck('Old/new filename suffixes remain distinguishable before explicit read and after read.',labels[0]!=labels[1] and after[0]!=after[1] and 'OLD.json' in labels[0] and 'NEW.json' in labels[1] and 'OLD.json' in after[0] and 'NEW.json' in after[1],before=labels,after=after)
  # Max UTF-16 source incl emoji, tabs, combining text and explicit LF.
  t='核'*238+'🌿';fixed='  首行\n\t组合 e\u0301，末尾空格  \n'
  units=len(fixed.encode('utf-16-le'))//2;source=fixed+'长'*(8000-units-2)+'🌿'
  choose('合成长草稿.json',canonical(t,source));ab('read').press('Enter');expect(ab('restore-review')).to_be_visible();check_preview=ab('restore-task').text_content()==t and ab('restore-source').text_content()==source
  ab('restore-confirm').press('Enter');expect(ai('task')).to_have_value(t);expect(ai('source')).to_have_value(source)
  exact=ai('source').evaluate('e=>e.value.length')==8000 and ai('task').evaluate('e=>e.value.length')==240
  ck('Restored maximum 240/8000 UTF-16 units, line breaks, combining text and emoji retained exactly.',check_preview and exact)
  ab('save').press('Enter');expect(ab('save-review')).to_be_visible()
  ck('Save review is a named accessibility region discoverable by role and title.',p.get_by_role('region',name='确认下载当前草稿备份').count()==1)
  ck('Long confirmed backup preview has exact task/source without clipping or alteration.',ab('save-task').text_content()==t and ab('save-source').text_content()==source and ab('save-json').text_content().encode()==canonical(t,source))
  result={'mode':'0.9.12 service projection with exact patched JS + local helper fixture' if a.project_label else 'real sealed package + Chromium','chromium':b.version,'pass':sum(x['pass'] for x in cases),'fail':sum(not x['pass'] for x in cases),'cases':cases,'externalRequests':len(outside),'modelCalls':sum(x.endswith('/api/ai/suggest') for x in posts),'pageErrors':len(errors)};assert not outside and not errors and not result['modelCalls']
  c.close();b.close();return result
if __name__=='__main__':
 p=argparse.ArgumentParser();[p.add_argument('--'+k,required=True) for k in ['tests','exe','browser']];p.add_argument('--project-label');print(json.dumps(run(p.parse_args()),ensure_ascii=False,indent=2))
