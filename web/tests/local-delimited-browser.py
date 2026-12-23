#!/usr/bin/env python3
"""Run only against an owned Linux SkyPilot binary, owned Chromium and synthetic file choices."""
import argparse, csv, io, re, select, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

args = argparse.ArgumentParser(description=__doc__)
args.add_argument('launcher', type=Path)
args.add_argument('chromium', type=Path)
args = args.parse_args()
launcher, chromium = args.launcher.resolve(strict=True), args.chromium.resolve(strict=True)
assert launcher.name=='run-skypilot'
raw='名称,备注,值,图片\r\n"茶,叶","中文\r\n""引号""",001,<img src=x>\r\n小表,=SUM(1),,\r\n行内,\r\n'
cap='\r\n'.join(','.join([str(i), '🌿'*161 if i==1 else 'x', *[str(n) for n in range(13)]]) for i in range(45))
fixtures={'cross.csv':raw.encode('utf-8-sig'), 'tab.tsv':'编号\t备注\n007\t"a\tb"'.encode(),
          'too-big.csv':('编号,备注\n'+'a,b\n'*18_000).encode(), 'malformed.csv':b'foo,bar\r\n0,"oops',
          'trailing.csv':b'a,b,\r\n', 'wide.csv':cap.encode(), 'latin.csv':b'caf\xe9,1\n',
          'empty.csv':b'', 'semi.csv':b'a;b\n1;2\n'}
with tempfile.TemporaryDirectory(prefix='skypilot-csv-') as tmp:
 tmp=Path(tmp); home=tmp/'home'; home.mkdir(); folder=tmp/'synthetic'; folder.mkdir()
 for n,c in fixtures.items(): (folder/n).write_bytes(c)
 env={'LANG':'C.UTF-8','HOME':str(home),'PATH':'/usr/bin:/bin','TMPDIR':str(tmp)}
 p=subprocess.Popen([str(launcher),'--open-task','files'],env=env,cwd=launcher.parent,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  assert select.select([p.stdout],[],[],12)[0],'no readiness message'
  url=p.stdout.readline().strip()
  assert re.fullmatch(r'http://127\.0\.0\.1:[1-9]\d{3,4}/#local-files',url),url
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=str(chromium),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
   page=browser.new_page(viewport={'width':430,'height':900},locale='zh-CN')
   foreign=[]; posts=[]; errors=[]
   base=url.split('#')[0]
   def intercept(r):
    if not r.request.url.startswith(base):
     foreign.append(r.request.url); r.abort(); return
    if r.request.method!='GET':posts.append(r.request.url[len(base):])
    r.continue_()
   page.route('**/*',intercept)
   page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(url)
   panel=page.locator('#local-files')
   q=lambda key:panel.locator('[data-local-'+key+']')
   def pick_files():
    with page.expect_file_chooser() as evt:q('pick-list').click()
    evt.value.set_files([folder/n for n in fixtures])
    expect(q('results').locator('button')).to_have_count(len(fixtures))
   def choose(name):
    q('results').get_by_role('button',name=re.compile(re.escape(name))).click()
    expect(q('title')).to_have_text(name)
   pick_files()
   choose('cross.csv')
   view=q('view'); table=view.get_by_role('table'); grid=table.locator('tbody tr')
   expect(q('info')).to_contain_text('共 4 条记录，最宽 4 列')
   expect(q('info')).to_contain_text('有 1 条记录的列数与首条不同')
   expect(grid).to_have_count(4)
   get=lambda r,c:grid.nth(r).locator('td').nth(c)
   oracle=list(csv.reader(io.StringIO(raw,newline=''),strict=True))
   for i,row in enumerate(oracle):
    for j in range(4):
     value=get(i,j)
     if j>=len(row): expect(value.locator('em')).to_have_text('缺列')
     elif row[j]=='': expect(value.locator('em')).to_have_text('空值')
     else: assert value.text_content()==row[j], (i,j,row[j],value.text_content())
   expect(table.locator('img,script,a,input')).to_have_count(0)
   assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'horizontal overflow on narrow viewport'
   view.get_by_text('查看原文',exact=True).click()
   assert view.locator('pre').text_content()==raw
   q('send').click()
   inp=page.locator('#local-text-a')
   # HTML textarea normalises line endings, not field text or quoting.
   expect(inp).to_have_value(raw.replace('\r\n','\n'))
   expect(page.locator('#local-text')).to_have_attribute('open','')
   panel.locator(':scope > summary').click() if panel.get_attribute('open') is None else None
   if not q('results').locator('button').count(): pick_files()
   choose('tab.tsv'); expect(q('info')).to_contain_text('TSV · 共 2 条记录')
   assert get(1,1).text_content()=='a\tb'
   choose('trailing.csv'); expect(q('info')).to_contain_text('共 1 条记录，最宽 3 列')
   expect(get(0,2).locator('em')).to_have_text('空值')
   choose('semi.csv'); expect(q('info')).to_contain_text('共 2 条记录，最宽 1 列')
   choose('wide.csv'); expect(q('info')).to_contain_text('共 45 条记录，最宽 15 列')
   expect(q('info')).to_contain_text('前 40 条、前 12 列')
   expect(q('info')).to_contain_text('1 个可见字段仅显示前 160')
   expect(grid).to_have_count(40); expect(grid.last.locator('td')).to_have_count(12)
   assert get(1,1).text_content()=='🌿'*160+'…（截断）'
   choose('malformed.csv'); expect(q('info')).to_contain_text('第 2 条记录第 2 列的引号')
   expect(table).to_have_count(0); expect(view.locator('pre')).to_have_text('foo,bar\r\n0,"oops',use_inner_text=False)
   choose('empty.csv'); expect(q('info')).to_contain_text('没有记录')
   expect(table).to_have_count(0)
   choose('latin.csv'); expect(q('info')).to_contain_text('不是有效的 UTF-8')
   expect(table).to_have_count(0)
   choose('too-big.csv'); expect(q('info')).to_contain_text('不解析不完整的 CSV')
   expect(table).to_have_count(0); expect(q('send')).to_be_hidden()
   assert not posts and not foreign and not errors,(posts,foreign,errors)
   choose('cross.csv'); expect(table).to_have_count(1)
   page.locator('#stop').click()
   expect(table).to_have_count(0); expect(inp).to_have_value('')
   expect(q('results').get_by_role('button')).to_have_count(0)
   assert page.evaluate('localStorage.length===0 && sessionStorage.length===0')
   assert posts==['api/stop'] and not foreign and not errors,(posts,foreign,errors)
   page.close(); browser.close()
 finally:
  p.terminate();p.communicate(timeout=12)
  assert p.returncode==143, p.returncode
 for n,c in fixtures.items(): assert (folder/n).read_bytes()==c
 assert not list(home.iterdir())
print('PASS actual file task launcher, 9 synthetic CSV/TSV cases, independently re-read 4x4 display, raw handoff, field limits, invalid input fallback, narrow viewport, Stop; no file writes or off-device calls.')
