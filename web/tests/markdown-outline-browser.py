#!/usr/bin/env python3
"""Real browser acceptance of read-only Markdown navigation; use owned Linux launcher/Chromium."""
import argparse, re, select, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

args=argparse.ArgumentParser(description=__doc__)
args.add_argument('launcher',type=Path); args.add_argument('chromium',type=Path)
a=args.parse_args(); launcher=a.launcher.resolve(strict=True); chromium=a.chromium.resolve(strict=True)
assert launcher.name=='run-skypilot'
note='\r\n'.join(['# 采购清单', '普通正文 <img src=x>', '~~~', '# 代码中伪标题', '~~~',
                  *('文档合成行 '+str(i) for i in range(110)), '## 验收 ###',
                  '![图片](https://example.invalid/图片)', '### 验收',
                  *('合成尾行 '+str(i) for i in range(110))])
cap=b'# TOP\n'+b'X'*(65536-20)+b'\n## unfinished beyond limit\n# hidden'
notes={'合成.md':note.encode(), '短.markdown':b'# A\n# B',
       '切断.md':cap, '普通.txt':b'# no markdown', '无标题.md':b'hello',
       'many.md':('\n'.join('# Heading '+str(n) for n in range(110))).encode()}
with tempfile.TemporaryDirectory(prefix='skypilot-md-') as tmp:
 tmp=Path(tmp); home=tmp/'home'; home.mkdir()
 for name,b in notes.items():(tmp/name).write_bytes(b)
 p=subprocess.Popen([str(launcher),'--open-task','files'],cwd=launcher.parent,
    env={'HOME':str(home),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}, stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  assert select.select([p.stdout],[],[],12)[0]
  url=p.stdout.readline().strip()
  assert re.fullmatch(r'http://127\.0\.0\.1:[1-9]\d{3,4}/#local-files',url),url
  with sync_playwright() as pw:
   b=pw.chromium.launch(executable_path=str(chromium),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
   page=b.new_page(viewport={'width':390,'height':840},locale='zh-CN')
   off=[]; posts=[]; errors=[]; base=url.split('#')[0]
   def intercept(r):
    if not r.request.url.startswith(base):off.append(r.request.url);r.abort();return
    if r.request.method!='GET':posts.append(r.request.url[len(base):])
    r.continue_()
   page.route('**/*',intercept);page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(url); root=page.locator('#local-files')
   q=lambda k:root.locator('[data-local-'+k+']')
   with page.expect_file_chooser() as fc:q('pick-list').click()
   fc.value.set_files([tmp/n for n in notes])
   expect(q('results').locator('button')).to_have_count(len(notes))
   view=q('view'); nav=view.locator('.local-outline'); pre=view.locator('pre')
   menu=nav.get_by_role('combobox',name='选择要定位的标题行'); jump=nav.get_by_role('button',name='跳到标题')
   def choose(n):
    q('results').get_by_role('button',name=re.compile(re.escape(n))).click()
    expect(q('title')).to_have_text(n)
   choose('合成.md'); expect(menu.locator('option')).to_have_count(3)
   expect(nav).to_contain_text('全文找到 3 个'); assert pre.text_content()==note
   expect(view.locator('a,img,script')).to_have_count(0)
   assert menu.locator('option').all_text_contents()==['第 1 行 · # 采购清单','第 116 行 · ## 验收', '第 118 行 · ### 验收']
   menu.select_option(index=1);jump.click()
   expect(nav.get_by_role('status')).to_have_text('已定位到原文第 116 行。')
   expect(pre.locator('[data-outline-current]')).to_have_text('## 验收 ###')
   y=pre.evaluate('e=>e.scrollTop')
   assert y>100 and pre.evaluate('e=>e.querySelector("[data-outline-current]").getBoundingClientRect().top - e.getBoundingClientRect().top') < 20
   menu.select_option(index=2);jump.click()
   expect(nav.get_by_role('status')).to_have_text('已定位到原文第 118 行。')
   expect(pre.locator('[data-outline-current]')).to_have_count(1)
   assert pre.text_content()==note
   menu.select_option(index=0);jump.click()
   assert pre.evaluate('e=>e.scrollTop')==0
   assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
   choose('many.md');expect(nav).to_contain_text('110 个 # 标题行，列出前 80 个')
   expect(menu.locator('option')).to_have_count(80)
   choose('切断.md');expect(nav).to_contain_text('预览片段内找到 1 个')
   expect(q('send')).to_be_hidden()
   choose('短.markdown');expect(menu.locator('option')).to_have_count(2)
   choose('普通.txt');expect(pre).to_have_text('# no markdown');expect(nav).to_have_count(0)
   choose('无标题.md');expect(pre).to_have_text('hello');expect(nav).to_have_count(0)
   choose('合成.md');expect(menu.locator('option')).to_have_count(3)
   q('send').click()
   expect(page.locator('#local-text-a')).to_have_value(note.replace('\r\n','\n'))
   assert posts==[] and off==[] and errors==[], (posts, off, errors)
   page.locator('#stop').click()
   expect(nav).to_have_count(0);expect(q('results').locator('button')).to_have_count(0)
   expect(page.locator('#local-text-a')).to_have_value('')
   assert posts==['api/stop'] and off==[] and errors==[]
   page.close();b.close()
 finally:
  p.terminate();p.communicate(timeout=12);assert p.returncode==143
 assert all((tmp/n).read_bytes()==content for n,content in notes.items())
print('PASS six synthetic Markdown/plain-text files via real Linux launcher plus Chromium: actual scroll, duplicate names and line numbers, literal raw CRLF, truncated prefix/80 heading bounds, no active embeds, Stop reset and unchanged fixtures.')
