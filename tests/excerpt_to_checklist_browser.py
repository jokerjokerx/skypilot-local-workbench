"""Actual Chromium + real compiled loopback service, synthetic notes only.
No provider, external request, storage, inferred tasks or automatic additions.
"""
import argparse,json,os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running

def run(cmd):
 checks=[];external=[];posts=[];errors=[]
 def check(name,cond=True):assert cond,name;checks.append(name)
 with running(cmd,{}) as app,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--no-proxy-server','--disable-background-networking','--disable-dev-shm-usage'])
  c=b.new_context(service_workers='block',locale='zh-CN',viewport={'width':1024,'height':768});p=c.new_page();base=app.url.rstrip('/')+'/'
  def gate(r):
   if not r.request.url.startswith(base):external.append(r.request.url);r.abort();return
   if r.request.method=='POST':posts.append(urlsplit(r.request.url).path)
   r.continue_()
  c.route('**/*',gate);p.on('pageerror',lambda e:errors.append(str(e)))
  p.add_init_script("""window.todoEvents=[];document.addEventListener('skypilot:checklist-input',e=>todoEvents.push(e.detail));""")
  p.goto(base,wait_until='networkidle');cd=lambda k:p.locator('#cd-'+k);dc=lambda k:p.locator('#dc-'+k)
  p.locator('#core-document-wrap > summary').click()
  def load(name,text):
   cd('file').set_input_files(dict(name=name,mimeType='text/plain',buffer=text.encode()));cd('extract').click();expect(cd('body')).to_have_value(text)
  def keep(lo,hi):
   if not cd('line-panel').evaluate('e=>e.open'):cd('line-panel').locator('summary').click()
   cd('line-start').fill(str(lo));cd('line-end').fill(str(hi));cd('stage-lines').click();cd('clip-add').click()
  a='  周五前确认封面 🌿 ';bText='周四归还投影机。';unselected='私人参考，不列待办'
  load('never-include.md',unselected+'\n'+a+'\n'+bText)
  keep(2,2);keep(1,1);keep(3,3)
  count=dc('items').locator('li')
  expect(cd('tasks-preview')).to_be_disabled();expect(cd('task-check-1')).not_to_be_checked();expect(cd('task-check-2')).not_to_be_checked();expect(cd('task-check-3')).not_to_be_checked()
  check('all three source excerpts default unchecked; no automatic transfer or tasks',count.count()==0 and dc('input').input_value()=='')
  cd('task-check-1').check();cd('task-check-3').check();cd('tasks-preview').click()
  expected=a+'\n'+bText;assert cd('tasks-exact').text_content()==expected
  assert cd('tasks-exact').bounding_box()['height']>0
  cd('tasks-handoff').evaluate('e=>e.click()');expect(dc('input')).to_have_value('')
  cd('task-check-3').uncheck();expect(cd('tasks-review')).to_be_hidden()
  cd('task-check-3').check();cd('tasks-preview').click();cd('tasks-cancel').click();expect(cd('tasks-review')).to_be_hidden()
  check('changed selection and cancelled review invalidate old confirmation; trusted click required',p.evaluate('todoEvents')==[])
  dc('input').fill('正在编辑另一份清单')
  cd('tasks-preview').click();cd('tasks-handoff').click();expect(dc('input')).to_have_value('正在编辑另一份清单')
  assert count.count()==0
  check('occupied pending input preserved, no task addition')
  dc('input').fill('');dc('input').fill('已经确认的事项');dc('preview').click();dc('add').click();expect(count).to_have_count(1)
  oldid=count.first.get_attribute('data-id');dc('edit-'+oldid).click();dc('edit-input').fill('尚未提交的编辑')
  cd('tasks-handoff').click();expect(dc('edit-input')).to_have_value('尚未提交的编辑');expect(dc('input')).to_have_value('')
  dc('edit-cancel').click()
  # Busy AI draft is unrelated; this is an independent local workflow.
  p.locator('#ai-task').fill('保留另一项 AI 任务');p.locator('#ai-source').fill('原文保留')
  cd('tasks-handoff').click();expect(dc('input')).to_have_value(expected)
  expect(count).to_have_count(1)
  check('existing edit prevented handoff; after cancel only exact selected text into INPUT (not board), AI draft untouched',
    p.locator('#ai-source').input_value()=='原文保留' and p.evaluate('todoEvents.at(-1)')==dict(origin='localDocument',text=expected))
  dc('preview').click();expect(dc('add-rows').locator('li')).to_have_count(2);expect(count).to_have_count(1)
  dc('add').click();expect(count).to_have_count(3)
  assert count.locator('label span').all_text_contents()==['已经确认的事项',a,bText]
  assert count.locator('input[type=checkbox]').evaluate_all('xs=>xs.every(e=>!e.checked)')
  check('prior explicit add confirmation is still required; preserved order/whitespace, excluded numbering/name/unselected text, all new unchecked')
  # Pending explicit restore selection is independent old work; do not discard it.
  snapshot=json.dumps(dict(format='skypilot-checklist',version=1,items=[dict(text='旧备份',checked=False)]),ensure_ascii=False,indent=2)+'\n'
  dc('restore-file').set_input_files(dict(name='pending.json',mimeType='application/json',buffer=snapshot.encode()))
  cd('tasks-preview').click();cd('tasks-handoff').click()
  expect(dc('input')).to_have_value('');expect(dc('restore-meta')).to_contain_text('pending.json');expect(count).to_have_count(3)
  dc('restore-cancel').click()
  # Fill to a 49-item board; two chosen excerpts would exceed capacity.
  dc('input').fill('\n'.join(['现有事项']*46));dc('preview').click();dc('add').click();expect(count).to_have_count(49)
  cd('tasks-handoff').click();expect(dc('input')).to_have_value('');expect(count).to_have_count(49)
  check('pending JSON restore and 50-item capacity protected in the actual checklist receiver')
  dc('clear').click();dc('clear-confirm').click()
  dc('input').fill('\n'.join(['手工事项']*3));dc('preview').click();dc('add').click();expect(count).to_have_count(3)
  cd('task-check-1').check() if not cd('task-check-1').is_checked() else None
  cd('tasks-preview').click();cd('clip-remove-2').click();expect(cd('tasks-review')).to_be_hidden();expect(cd('tasks-preview')).to_be_disabled()
  check('any change to basket resets manual choices and review')
  cd('clips-clear').click();load('limits.txt','A\nB\n'+'x'*241+'\n可选单句')
  keep(1,2);keep(3,3);keep(4,4)
  expect(cd('task-check-1')).to_be_disabled();expect(cd('task-check-2')).to_be_disabled();expect(cd('task-check-3')).to_be_enabled()
  check('multi-line and 241-unit excerpts cannot become one task; no automatic splitting/truncation')
  cd('task-check-3').check();cd('tasks-preview').click()
  p.locator('#core-document-wrap > summary').click();expect(cd('tasks-review')).to_be_hidden()
  expect(count).to_have_count(3)
  p.locator('#stop').click();expect(count).to_have_count(0)
  check('panel close and global Stop clear temporary selection; no external requests/AI inference/error',
        not external and not errors and not(set(posts)&{'/api/ai/suggest','/api/docx/read','/api/pptx/read','/api/ai/configure'}))
  out=dict(browser=b.version,passed=len(checks),checks=checks,externalRequests=0,modelRequests=0,pageErrors=0)
  c.close();b.close();return out
if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('command',nargs='+')
 print(json.dumps(run(ap.parse_args().command),ensure_ascii=False,indent=2))
