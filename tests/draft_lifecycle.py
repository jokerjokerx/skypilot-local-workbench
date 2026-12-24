"""Read-only independent application acceptance. Synthetic local fixtures.
Run with baseline/candidate executable and matching source tests, no network provider."""
import argparse,hashlib,json,os,sys,tempfile,time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect,sync_playwright
def run(args):
 sys.path.insert(0,str(Path(args.tests).resolve()))
 from ai_acceptance import running
 source='桌面交班：周五十点归还蓝色笔记本。\n周一寄出两份样册。';sample='周五十点归还蓝色笔记本'
 cases=[]; calls=[];foreign=[];errors=[]
 def check(name,truth,**details):cases.append({'test':name,'pass':bool(truth),**details})
 with running([str(Path(args.exe).resolve())],{'SKYPILOT_AI_MODE':'mock'}) as svc,sync_playwright() as pw,tempfile.TemporaryDirectory(prefix='sky-sprint2-lifecycle-') as t:
  b=pw.chromium.launch(executable_path=args.browser,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  c=b.new_context(locale='zh-CN',service_workers='block',accept_downloads=True,viewport={'width':1120,'height':820})
  def guard(rt):
   q=rt.request
   if not q.url.startswith(svc.url+'/'):foreign.append('other-origin');rt.abort();return
   if q.method=='POST':calls.append((urlsplit(q.url).path,q.post_data_json))
   rt.continue_()
  c.route('**/*',guard);p=c.new_page();p.set_default_timeout(6000);p.on('pageerror',lambda e:errors.append(str(e)))
  ai=lambda s:p.locator('#ai-'+s);dc=lambda s:p.locator('#dc-'+s)
  def reads():return [j for n,j in calls if n=='/api/ai/suggest']
  def draft():
   ai('clear').click() if ai('clear').is_enabled() else None
   ai('task').fill('rewrite');ai('source').fill(source)
   ai('preview').click();expect(ai('review-source')).to_have_text(source)
   ai('confirm').click();expect(ai('output')).to_have_text(source);expect(ai('evidence')).to_be_visible()
  def open_quote():
   if not ai('evidence').evaluate('e=>e.open'):ai('evidence').locator('summary').click()
   ai('evidence-query').fill(sample);ai('evidence-check').click();expect(ai('evidence-state')).to_contain_text('只找到 1 处')
  p.goto(svc.url,wait_until='networkidle');expect(ai('status')).to_contain_text('本机模拟')
  draft();open_quote()
  # Download a user-approved copy before probing a potentially destructive UI action.
  with p.expect_download() as dl:ai('download').click()
  dest=Path(t)/'结果.txt';dl.value.save_as(str(dest))
  check('Original confirmed mock answer downloaded and reopened exactly',dest.read_bytes()==source.encode())
  before=len(reads());ai('refresh').click();expect(ai('status')).to_contain_text('本机模拟');p.wait_for_timeout(200)
  check('Refresh model status with unchanged configuration preserves existing completed answer',ai('result').is_visible() and ai('output').text_content()==source, actual=ai('output').text_content(), msg=ai('state').text_content())
  check('Refresh same configuration preserves the completed answer original-source lookup',ai('evidence').is_visible(),msg=ai('state').text_content())
  check('Refresh status itself made no inference; main draft unchanged',len(reads())==before and ai('task').input_value()=='rewrite' and ai('source').input_value()==source)
  if not ai('result').is_visible():draft()
  open_quote()
  ai('follow-stage').click();ai('follow-task').fill('checklist');ai('follow-preview').click();expect(ai('review')).to_be_visible()
  before=len(reads());ai('cancel').click();expect(ai('review')).to_be_hidden()
  check('Preview then cancel a follow-up retains old result, independent follow-up and zero further inference',ai('output').text_content()==source and ai('follow-source').text_content()==source and ai('follow-task').input_value()=='checklist' and len(reads())==before)
  check('Preview and cancel a follow-up preserves previous answer source lookup',ai('evidence').is_visible(),msg=ai('state').text_content())
  # Existing current draft and completed checklist should be protected when importing another file.
  dc('input').fill('先核对原有事项');dc('preview').click();dc('add').click();expect(dc('text-1')).to_have_text('先核对原有事项');dc('check-1').click();dc('export').click()
  expect(dc('export-preview')).to_have_text('[x] 先核对原有事项\n',use_inner_text=False)
  # Unsaved text is deliberately excluded but must remain in place.
  dc('input').fill('暂存但未确认的新事项');expect(dc('export-preview')).to_have_text('[x] 先核对原有事项\n',use_inner_text=False)
  with p.expect_download() as dl:dc('download').click()
  out=Path(t)/'清单.txt';dl.value.save_as(str(out));check('Checklist save excludes unconfirmed text without deleting input',out.read_bytes()=='[x] 先核对原有事项\n'.encode() and dc('input').input_value()=='暂存但未确认的新事项')
  dc('edit-1').click();dc('edit-input').fill('保留这份暂存编辑');dc('clear').click();dc('clear-cancel').click();check('Cancel destructive clear preserves unsaved edit, input, and old list',dc('edit-input').input_value()=='保留这份暂存编辑' and dc('input').input_value()=='暂存但未确认的新事项' and dc('text-1').text_content()=='先核对原有事项')
  dc('edit-cancel').click();dc('export').click();dc('check-1').click();check('Completion changed after export preview invalidates stale export',not dc('export-panel').is_visible())
  dc('export').click();dc('export-cancel').click();check('Cancel export retains current list+input',dc('text-1').text_content()=='先核对原有事项' and dc('input').input_value()=='暂存但未确认的新事项')
  p.locator('#stop').click();expect(ai('source')).to_have_value('');expect(dc('items').locator('li')).to_have_count(0)
  check('Stop clears transient content but both saved copies still exact',dc('input').input_value()=='' and out.read_bytes()=='[x] 先核对原有事项\n'.encode() and dest.read_bytes()==source.encode())
  check('No external browser request, no live model call, no page error',not foreign and not errors,external=len(foreign),browserErrors=len(errors))
  info={'mode':'real packaged service + Chromium','browser':b.version,'pass':sum(x['pass'] for x in cases),'fail':sum(not x['pass'] for x in cases),'cases':cases,'localMockCalls':len(reads()),'externalRequests':len(foreign),'liveProviderCalls':0};c.close();b.close();return info
if __name__=='__main__':
 p=argparse.ArgumentParser();[p.add_argument('--'+x,required=True) for x in ['tests','exe','browser']];print(json.dumps(run(p.parse_args()),ensure_ascii=False,indent=2))
