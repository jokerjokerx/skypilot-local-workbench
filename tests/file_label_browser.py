"""Actual package + Chromium. Verify local picker labels, source-specific preview,
long filenames in narrow UI, same real basename semantics and non-destructive
cancel/restore. All input generated here, local-only.
"""
import argparse,json,os
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running
def canonical(fmt,**body):return (json.dumps(dict(format=fmt,version=1,**body),ensure_ascii=False,indent=2)+'\n').encode()
def run(cmd):
 passed=[];external=[];errors=[];posts=[]
 def check(tag,cond=True):assert cond,tag;passed.append(tag)
 with running(cmd,{}) as app,sync_playwright() as pw:
  b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
  c=b.new_context(service_workers='block',locale='zh-CN',viewport={'width':360,'height':765})
  p=c.new_page();base=app.url.rstrip('/')+'/'
  def gate(r):
   if not r.request.url.startswith(base):external.append(r.request.url);r.abort();return
   if r.request.method=='POST':posts.append(r.request.url[len(base):])
   r.continue_()
  c.route('**/*',gate);p.on('pageerror',lambda err:errors.append(str(err)))
  p.goto(base,wait_until='networkidle')
  dc=lambda k:p.locator('#dc-'+k);ab=lambda k:p.locator('#adb-'+k);cd=lambda k:p.locator('#cd-'+k);ai=lambda k:p.locator('#ai-'+k)
  mark='（名称已缩短）'
  names=['backup-'+'x'*95+'-OLD.json','backup-'+'x'*95+'-NEW.json']
  vals=['旧备份','新备份']
  def pick(el,name,data):el.set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
  # Existing committed list remains until explicit replacement confirmation.
  dc('input').fill('保留清单');dc('preview').click();dc('add').click()
  cklabels=[]
  for n,t in zip(names,vals):
   pick(dc('restore-file'),n,canonical('skypilot-checklist',items=[dict(text=t,checked=False)]))
   expect(dc('restore-meta')).to_contain_text(n[-9:]+mark);cklabels.append(dc('restore-meta').text_content())
   dc('restore-read').click();expect(dc('restore-meta')).to_contain_text(n[-9:]+mark)
   expect(dc('restore-items').locator('li')).to_have_text('[ ] '+t);expect(dc('text-1')).to_have_text('保留清单')
  dc('restore-cancel').click()
  check('different long suffixes distinctly shown in chosen AND reviewed checklist backup; replacement never automatic',cklabels[0]!=cklabels[1])
  # Same basename cannot establish file identity; new choice replaces preview
  # based on that actual File; no paths or hidden source metadata.
  for t in vals:
   pick(dc('restore-file'),'same.json',canonical('skypilot-checklist',items=[dict(text=t,checked=False)]))
   dc('restore-read').click();expect(dc('restore-items').locator('li')).to_have_text('[ ] '+t)
  dc('restore-cancel').click();expect(dc('text-1')).to_have_text('保留清单')
  check('same basename still relies on actual chosen content; stale prior preview replaced correctly')
  ab('panel').locator(':scope > summary').click();labels=[]
  for n,t in zip(names,vals):
   pick(ab('file'),n,canonical('skypilot-ai-draft',task='草稿',source=t))
   expect(ab('file-info')).to_contain_text(n[-9:]+mark);labels.append(ab('file-info').text_content())
   ab('read').click();expect(ab('file-info')).to_contain_text(n[-9:]+mark);expect(ab('restore-source')).to_have_text(t)
   expect(ai('source')).to_have_value('')
  ab('restore-cancel').click()
  check('AI backup long suffix legible before/after actual read, and pending preview cannot overwrite empty draft',labels[0]!=labels[1])
  p.locator('#core-document-wrap > summary').click()
  name=('👩‍💻e\u0301')*18+'-终版.txt';raw='一段合成文字，2026-12-24'
  pick(cd('file'),name,raw.encode());s=cd('file-meta').text_content()
  assert s.endswith('字节。尚未读取正文。') and '-终版.txt'+mark in s
  assert '\uFFFD' not in s
  head=s[s.index('「')+1:s.index('…')]
  assert name.startswith(head)
  # Actual default browser segmentation ensures no partial combining/ZWJ grapheme at shortening boundaries.
  assert p.evaluate("""([name,h])=>{const n=Array.from(new Intl.Segmenter(undefined,{granularity:'grapheme'}).segment(name),x=>x.segment);let end=0;return n.some(t=>{end+=t.length;return end===h.length})}""",[name,head])
  cd('extract').click();expect(cd('body')).to_have_value(raw)
  check('document uses same helper for complete grapheme edges and exact selected contents')
  # Long ASCII combined with CJK does not force horizontal overflow at mobile width.
  pick(dc('restore-file'),names[1],canonical('skypilot-checklist',items=[dict(text='窄屏备份',checked=False)]))
  pick(ab('file'),names[1],canonical('skypilot-ai-draft',task='任务',source='窄屏'))
  dimensions=p.evaluate("({w:innerWidth,scroll:document.documentElement.scrollWidth})")
  check('all long-name notices remain inside narrow viewport without page overflow',dimensions['w']==dimensions['scroll'])
  check('no external/model/storage activity or uncaught errors',not external and not errors and not(set(posts)&{'api/ai/suggest','api/ai/configure','api/docx/read'}))
  out=dict(browser=b.version,passed=len(passed),checks=passed,externalRequests=0,modelRequests=0,viewport=dimensions)
  c.close();b.close();return out
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',nargs='+')
 print(json.dumps(run(p.parse_args().command),ensure_ascii=False,indent=2))
