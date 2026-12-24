"""Independent actual service + Chromium tests with controlled delays/transport failures only.
No external provider origin, no paid inference. The endpoint responses of passing
status requests are real; manual disconnect uses the real same-origin API.
"""
import argparse,json,os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect,sync_playwright

def test(a):
 sys.path.insert(0,str(Path(a.tests).resolve()));from ai_acceptance import running
 source='合成旧文：周五交灯具。';cases=[];outside=[];posts=[];errors=[]
 def check(s,ok=True):assert ok,s;cases.append(s)
 with running([str(Path(a.exe).resolve())],{'SKYPILOT_AI_MODE':'mock'}) as svc,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=a.browser,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  c=b.new_context(service_workers='block',locale='zh-CN',accept_downloads=True,viewport={'width':1000,'height':820});p=c.new_page();p.set_default_timeout(5000);p.on('pageerror',lambda e:errors.append(str(e)))
  pending=[];ctl={'hold':False,'fail':False}
  def gate(r):
   q=r.request
   if not q.url.startswith(svc.url+'/'):outside.append(1);r.abort();return
   path=urlsplit(q.url).path
   if q.method=='POST':posts.append(path)
   if q.method=='POST' and path=='/api/ai/status':
    if ctl['hold']:ctl['hold']=False;pending.append(r);return
    if ctl['fail']:ctl['fail']=False;r.abort('failed');return
   r.continue_()
  c.route('**/*',gate);ai=lambda k:p.locator('#ai-'+k)
  def seen():return posts.count('/api/ai/suggest')
  def draft():
   if ai('clear').is_enabled():ai('clear').click()
   ai('task').fill('rewrite');ai('source').fill(source);ai('preview').click();expect(ai('review')).to_be_visible();ai('confirm').click();expect(ai('output')).to_have_text(source)
   expect(ai('evidence')).to_be_visible()
   if not ai('evidence').evaluate('e=>e.open'):ai('evidence').locator('summary').click()
   ai('evidence-query').fill('周五交灯具');ai('evidence-check').click();expect(ai('evidence-source').locator('mark')).to_have_text('周五交灯具')
  def release():
   r=pending.pop()
   try:r.continue_()
   except Exception as err:
    # If browser has cancelled this old request, delivering it is intentionally impossible.
    if not any(x in str(err).lower() for x in ('cancel','abort','closed','invalid interception')):raise
  def wait(fn,desc):
   for _ in range(50):
    if fn():return
    p.wait_for_timeout(50)
   raise AssertionError(desc)
  p.goto(svc.url);expect(ai('status')).to_contain_text('本机模拟');draft()
  n=seen();ai('follow-stage').click();ai('follow-task').fill('rewrite');ai('follow-preview').click();expect(ai('review')).to_be_visible()
  ctl['hold']=True;ai('refresh').click();wait(lambda:len(pending)==1,'held status')
  expect(ai('result')).to_be_hidden();expect(ai('copy')).to_be_disabled();expect(ai('download')).to_be_disabled();expect(ai('review')).to_be_hidden();expect(ai('confirm')).to_be_disabled()
  # Clicking disabled controls/resume path cannot start a send or download.
  ai('confirm').evaluate('e=>e.click()');ai('download').evaluate('e=>e.click()')
  assert seen()==n
  release();expect(ai('status')).to_contain_text('本机模拟');expect(ai('result')).to_be_visible();expect(ai('evidence-source').locator('mark')).to_have_text('周五交灯具')
  check('Same revision refresh temporarily hides answer and disables actions, keeps exact old quote marker once verified, invalidates unsubmitted approval.',seen()==n and ai('follow-task').input_value()=='rewrite' and not ai('review').is_visible())
  ai('follow-preview').click();expect(ai('review')).to_be_visible();ai('cancel').click();expect(ai('evidence-query')).to_have_value('周五交灯具')
  ctl['hold']=True;ai('follow-preview').click();wait(lambda:len(pending)==1,'held follow preview status');expect(ai('abort')).to_be_visible();ai('abort').click();release()
  expect(ai('state')).to_contain_text('本次没有发送');expect(ai('output')).to_have_text(source);expect(ai('evidence-source').locator('mark')).to_have_text('周五交灯具')
  check('Cancelling a pending preview status check retains old confirmed result and marker; no unasked inference.',seen()==n and not ai('review').is_visible())
  # Editing the main source must still clear stale prior answers and provenance.
  ai('source').fill(source+' 新草稿');expect(ai('result')).to_be_hidden();expect(ai('evidence')).to_be_hidden()
  check('Source edit invalidates old result and provenance.',ai('output').text_content()=='' and ai('evidence-origin').text_content()=='' and seen()==n)
  draft();n=seen();ctl['fail']=True;ai('refresh').click();expect(ai('status')).to_contain_text('无法确认模型状态')
  check('Failed status cannot re-expose old answer or citation or allow new approval.',not ai('result').is_visible() and not ai('evidence').is_visible() and ai('output').text_content()=='' and ai('preview').is_disabled() and seen()==n)
  ai('refresh').click();expect(ai('status')).to_contain_text('本机模拟');draft()
  ctl['hold']=True;ai('refresh').click();wait(lambda:len(pending)==1,'held refresh status');p.locator('#stop').click();release();expect(ai('source')).to_have_value('')
  check('Stop while refresh pending clears old answer; delayed local response cannot restore it.',not ai('result').is_visible() and not ai('evidence').is_visible() and ai('output').text_content()=='' and ai('evidence-source').text_content()=='')
  if '本机模拟' not in ai('status').text_content():ai('refresh').click();expect(ai('status')).to_contain_text('本机模拟')
  draft();n=seen();ai('follow-stage').click();ai('follow-task').fill('rewrite');ai('follow-preview').click();expect(ai('review')).to_be_visible()
  if a.failed_before_change:
   ctl['fail']=True;ai('refresh').click();expect(ai('status')).to_contain_text('无法确认模型状态')
   check('Unavailable status disables submit and clears prior displayed answer exactly as specified.',ai('preview').is_disabled() and ai('output').text_content()=='' and seen()==n)
  # A separate real local session configuration write bumps revision; no provider is used.
  st=svc.api('/api/ai/status',{});rev=str(st['configurationRevision']);after=svc.api('/api/ai/disconnect',{},headers={'X-SkyPilot-AI-Revision':rev});assert after['provider']=='none'
  ai('refresh').click();expect(ai('status')).to_contain_text('未配置在线模型');expect(ai('source')).to_have_value('')
  check('Real revision change/disconnect invalidates all stale drafts, old result, quote and review.',not ai('result').is_visible() and ai('output').text_content()=='' and not ai('evidence').is_visible() and not ai('review').is_visible() and ai('follow-task').input_value()=='' and ai('confirm').is_disabled() and seen()==n)
  check('No outside browser request or unhandled page error.',not outside and not errors)
  info={'mode':'Actual Kestrel + Chromium, only selected real status requests delayed and one deliberately aborted; no altered successful response','chromium':b.version,'passed':len(cases),'cases':cases,'localMockCalls':seen(),'liveProviderCalls':0,'externalRequests':len(outside)};c.close();b.close();return info
if __name__=='__main__':
 p=argparse.ArgumentParser();[p.add_argument('--'+k,required=True) for k in ['tests','exe','browser']];p.add_argument('--failed-before-change',action='store_true');print(json.dumps(test(p.parse_args()),ensure_ascii=False,indent=2))
