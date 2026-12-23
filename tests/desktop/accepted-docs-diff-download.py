"""Accept a real browser TXT download from an independently known synthetic CSV-vs-Markdown revision."""
import argparse,re,select,subprocess,tempfile
from pathlib import Path
from playwright.sync_api import expect,sync_playwright
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('launcher',type=Path);ap.add_argument('chromium',type=Path);ap.add_argument('--expected-version')
a=ap.parse_args();launcher=a.launcher.resolve(strict=True); chrome=a.chromium.resolve(strict=True)
assert launcher.name=='run-skypilot'
h='# 合成计划,修订稿'
old='0007,备注,'+'甲'*175;new='0007,备注,'+'乙'*175
shared=[f'# 进度 {i},保持' for i in range(1,111)]
final='定稿,已核对'
A='\r\n'.join([h,old,*shared])+'\r\n'; B='\r\n'.join([h,new,*shared,final])
expected='按顺序比较：B 较 A 新增 2 行、减少 1 行。末尾换行：A 有，B 无。\n− A2 "'+old+'"\n+ B2 "'+new+'"\n+ B113 "'+final+'"'
docs={'合成原稿.csv':A.encode('utf-8-sig'),'修订说明.md':B.encode(),'卡边.csv':b'x'*50001,'超长.md':b'# A\n'+b'y'*66600}
with tempfile.TemporaryDirectory(prefix='sky-docdiff-') as td:
 tmp=Path(td);home=tmp/'home';home.mkdir();folder=tmp/'in';folder.mkdir();save=tmp/'verified-result.txt'
 for n,content in docs.items():(folder/n).write_bytes(content)
 p=subprocess.Popen([str(launcher),'--open-task','files'],cwd=launcher.parent,env={'HOME':str(home),'LANG':'C.UTF-8','PATH':'/usr/bin:/bin'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  assert select.select([p.stdout],[],[],12)[0];url=p.stdout.readline().strip();base=url.split('#')[0]
  assert re.fullmatch(r'http://127\.0\.0\.1:[1-9]\d{3,4}/#local-files',url)
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=str(chrome),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
   page=browser.new_page(viewport={'width':390,'height':820},locale='zh-CN',accept_downloads=True)
   downloads=[];posts=[];off=[];errors=[]
   page.on('download',lambda d:downloads.append(d.suggested_filename))
   def route(r):
    if not r.request.url.startswith(base):off.append(r.request.url);r.abort();return
    if r.request.method!='GET':posts.append(r.request.url[len(base):])
    r.continue_()
   page.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
   page.add_init_script("""window.docReads=[];const read=FileReader.prototype.readAsArrayBuffer;
   FileReader.prototype.readAsArrayBuffer=function(f){window.docReads.push(f.size); return read.call(this,f);};""")
   page.goto(url)
   if a.expected_version:assert f'id="running-version">{a.expected_version}</dd>' in page.context.request.get(base+'guide/status').text()
   fp=page.locator('#local-files');tx=page.locator('#local-text');f=lambda k:fp.locator('[data-local-'+k+']');t=lambda k:tx.locator('#local-text-'+k)
   def select(n):f('results').get_by_role('button',name=re.compile(re.escape(n))).click();expect(f('info')).not_to_contain_text('正在本地读取')
   with page.expect_file_chooser() as fc:f('pick-dir').click()
   fc.value.set_files(folder);expect(f('results').locator('button')).to_have_count(4)
   select('合成原稿.csv');expect(f('view').get_by_role('rowheader')).to_have_count(40);expect(f('info')).to_contain_text('仅显示前 160')
   f('send').click();expect(t('a')).to_have_value(A.replace('\r\n','\n'));t('mode').select_option('ordered')
   select('修订说明.md');expect(f('view').locator('.local-outline option')).to_have_count(80)
   f('send-b').click();expect(t('b')).to_have_value(B.replace('\r\n','\n'))
   expect(t('export')).to_be_hidden();assert downloads==[]
   t('run').click();expect(t('output')).to_have_value(expected)
   t('export').click();expect(t('export-review')).to_be_visible();t('export-cancel').click()
   expect(t('export-review')).to_be_hidden();assert downloads==[]
   t('export').click();t('mode').select_option('compare')
   expect(t('export-review')).to_be_hidden();expect(t('export')).to_be_hidden();expect(t('output')).to_have_value('')
   assert downloads==[];t('mode').select_option('ordered');t('run').click();expect(t('output')).to_have_value(expected)
   t('export').focus();t('export').press('Enter');expect(t('export-confirm')).to_be_focused()
   with page.expect_download() as saved:t('export-confirm').press('Enter')
   d=saved.value;assert d.suggested_filename=='skypilot-text-result.txt';d.save_as(save);assert d.failure() is None
   assert save.read_bytes()==expected.encode('utf-8') and not save.read_bytes().startswith(b'\xef\xbb\xbf')
   expect(t('export-status')).to_contain_text('交给浏览器');expect(t('export-review')).to_be_hidden()
   assert downloads==['skypilot-text-result.txt']
   prior=(t('a').input_value(),t('b').input_value(),t('output').input_value())
   select('卡边.csv');expect(f('send')).to_be_hidden();expect(f('send-b')).to_be_hidden();expect(f('handoff-status')).to_contain_text('50,000')
   select('超长.md');expect(f('info')).to_contain_text('64 KiB');expect(f('send')).to_be_hidden();expect(f('send-b')).to_be_hidden()
   assert (t('a').input_value(),t('b').input_value(),t('output').input_value())==prior
   # The saved result is a normal, independent UTF-8 text file; reopen through the real picker.
   with page.expect_file_chooser() as fc:f('pick-list').click()
   fc.value.set_files(save)
   select('verified-result.txt');expect(f('view').locator('pre')).to_have_count(1)
   assert f('view').locator('pre').text_content()==expected
   t('export').click();expect(t('export-review')).to_be_visible();page.locator('#stop').click()
   expect(t('export-review')).to_be_hidden();expect(t('export')).to_be_hidden();expect(t('output')).to_have_value('')
   expect(t('a')).to_have_value('');expect(t('b')).to_have_value('');expect(f('results').locator('button')).to_have_count(0)
   assert page.evaluate('window.docReads')==[len(docs['合成原稿.csv']),len(docs['修订说明.md']),50001,65536,len(save.read_bytes())]
   assert posts==['api/stop'] and not off and not errors and downloads==['skypilot-text-result.txt'],(posts,off,errors,downloads)
   print(f'PASS one exact confirmed browser TXT download and picker reopen ({save.stat().st_size} UTF-8 bytes): full A=112 logical CSV rows, full B=113 Markdown rows, handoffs disregard visual 40/80 caps; independent difference is +2/-1 and trailing EOL. No download on cancel/mode-change/Stop; >50000/truncated refused on both slots; saved file retained, originals unchanged, only Stop POST.')
   page.close(); browser.close()
 finally:
  p.terminate();p.communicate(timeout=12);assert p.returncode==143
 assert all((folder/n).read_bytes()==b for n,b in docs.items()) and save.read_bytes()==expected.encode()
