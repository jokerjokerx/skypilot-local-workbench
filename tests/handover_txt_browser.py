"""Actual Chromium + compiled loopback assistant, user-selected synthetic notes.
Review/save/reopen exact UTF-8 handover with and without existing AI work.
"""
import argparse,json,os,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running

def run(cmd):
    checks=[];posts=[];external=[];errors=[];downloads=[]
    def check(label,cond=True):
      assert cond,label;checks.append(label)
    with tempfile.TemporaryDirectory(prefix='sky-handover-txt-') as tmp,running(cmd,{}) as svc,sync_playwright() as pw:
      b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
      ctx=b.new_context(accept_downloads=True,service_workers='block',locale='zh-CN',viewport={'width':1024,'height':760})
      p=ctx.new_page();p.set_default_timeout(5000);base=svc.url.rstrip('/')+'/'
      p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(d.suggested_filename))
      def gate(r):
        if not r.request.url.startswith(base) and not r.request.url.startswith('blob:'+base.rstrip('/')):
          external.append(r.request.url);r.abort();return
        if r.request.method=='POST':posts.append(urlsplit(r.request.url).path)
        r.continue_()
      ctx.route('**/*',gate);p.add_init_script("""
       window.savedFixture={created:0,revoked:0,storage:0};
       const c=URL.createObjectURL,r=URL.revokeObjectURL;
       URL.createObjectURL=function(...args){savedFixture.created++;return c.apply(this,args)};
       URL.revokeObjectURL=function(...args){savedFixture.revoked++;return r.apply(this,args)};
       const st=Storage.prototype.setItem;Storage.prototype.setItem=function(...args){savedFixture.storage++;return st.apply(this,args)};
      """)
      p.goto(base,wait_until='networkidle');cd=lambda k:p.locator('#cd-'+k)
      p.locator('#core-document-wrap > summary').click()
      def load(name,content):
        cd('file').set_input_files(dict(name=name,mimeType='text/plain',buffer=content.encode()))
        cd('extract').click();expect(cd('body')).to_have_value(content)
      def keep(a):
        if not cd('line-panel').evaluate('e=>e.open'):cd('line-panel').locator('summary').click()
        cd('line-start').fill(str(a));cd('line-end').fill(str(a));cd('stage-lines').click();cd('clip-add').click()
      n1='  把蓝色🌿笔记本放回架子  ';n2='<a href="https://example.invalid/never">字面引文</a>'
      expect(cd('clips-download')).to_be_hidden();load('PRIVATE-NAME.txt','never include A\n'+n1);keep(2)
      load('private-note.md',n2+'\nnever include B');keep(1)
      expected='【摘录 1】\n'+n1+'\n\n【摘录 2】\n'+n2
      expect(cd('clips-download')).to_be_hidden()
      cd('clips-preview').click();expect(cd('clips-exact')).to_have_text(expected)
      cd('clips-download').evaluate('e=>e.click()');assert not downloads
      cd('clips-cancel-review').click();expect(cd('clips-review')).to_be_hidden();assert p.evaluate('savedFixture.created')==0
      check('only trusted confirm downloads; cancellation keeps the basket',cd('clip-list').locator('li').count()==2)
      cd('clips-preview').click();cd('clip-remove-2').click();expect(cd('clips-review')).to_be_hidden()
      cd('clips-download').evaluate('e=>e.click()');assert not downloads
      keep(1);cd('clips-preview').click();expect(cd('clips-exact')).to_have_text(expected)
      check('changed basket invalidates earlier review; no hidden or stale download')
      p.locator('#ai-task').fill('已有正在编辑的 AI 任务');p.locator('#ai-source').fill('已有原文，不要替换')
      cd('clips-handoff').click();expect(cd('clips-state')).to_contain_text('未写入')
      with p.expect_download() as busy:cd('clips-download').click()
      busyFile=Path(tmp)/'busy.txt';busy.value.save_as(busyFile)
      check('busy AI draft untouched; download equals exact reviewed text including whitespace',busyFile.read_bytes()==expected.encode() and p.locator('#ai-source').input_value()=='已有原文，不要替换' and p.locator('#ai-task').input_value()=='已有正在编辑的 AI 任务')
      expect(cd('clip-list').locator('li')).to_have_count(2);expect(cd('clips-exact')).to_have_text(expected)
      p.locator('#ai-clear').click()
      with p.expect_download() as free:cd('clips-download').click()
      emptyFile=Path(tmp)/'free.txt';free.value.save_as(emptyFile)
      check('empty AI draft also stays empty; separate explicit save produces identical bytes',emptyFile.read_bytes()==busyFile.read_bytes() and p.locator('#ai-source').input_value()=='')
      expect(cd('body')).to_have_value(n2+'\nnever include B');assert not set(posts)&{'/api/docx/read','/api/pptx/read','/api/ai/suggest'}
      cd('clips-clear').click();expect(cd('clips-review')).to_be_hidden()
      cd('file').set_input_files(str(emptyFile));cd('extract').click();expect(cd('body')).to_have_value(expected)
      check('actual downloaded file reopens exactly through local text tool; metadata, unselected content absent',not any(x in expected for x in ['PRIVATE-NAME','never include A','never include B']) and cd('result').locator('a,img').count()==0)
      keep(2);cd('clips-preview').click();p.locator('#core-document-wrap > summary').click()
      expect(cd('clips-review')).to_be_hidden();expect(cd('body')).to_have_value('')
      p.locator('#core-document-wrap > summary').click();expect(cd('clips')).to_be_hidden()
      check('panel close clears all volatile preview and basket, saved file remains',emptyFile.read_bytes()==expected.encode())
      load('stop.txt','另一天待办');keep(1);cd('clips-preview').click();p.locator('#stop').click()
      expect(cd('clips-review')).to_be_hidden()
      # Do not weaken the actual app CSP for test-only polling.
      for _ in range(100):
        if p.evaluate('savedFixture.created===savedFixture.revoked'):break
        p.wait_for_timeout(30)
      else:raise AssertionError('download object URLs were not revoked')
      check('Stop revokes object URLs and prevents stale download',len(downloads)==2 and p.evaluate('savedFixture.created===2'))
      check('no storage writes, external request, model inference, or page errors',
        not external and not errors and not(set(posts)&{'/api/ai/suggest','/api/ai/vision','/api/ai/transcribe','/api/ai/configure'}) and p.evaluate('!savedFixture.storage&&!localStorage.length&&!sessionStorage.length'))
      out=dict(browser=b.version,passed=len(checks),checks=checks,downloads=downloads,modelRequests=0,externalRequests=0,actualReopenExact=True)
      ctx.close();b.close();return out
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',nargs='+');print(json.dumps(run(p.parse_args().command),ensure_ascii=False,indent=2))
