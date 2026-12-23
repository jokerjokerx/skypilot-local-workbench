"""Paired original CSV + Markdown document handoff on an owned Linux release; no user data."""
from pathlib import Path
import argparse,re,select,subprocess,tempfile
from playwright.sync_api import expect,sync_playwright
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('launcher',type=Path);ap.add_argument('chromium',type=Path);ap.add_argument('--expected-version')
a=ap.parse_args(); launcher=a.launcher.resolve(strict=True);chrome=a.chromium.resolve(strict=True)
assert launcher.name=='run-skypilot'
csv='序号,名称,备注\r\n0007,合成,"多行\r记录：""是"""\r\n0008,长字段,'+'甲'*175+'\r\n尾行,静态,=A1\r\n'
md='# '+'🌿'*100+'\r\n'+'\r\n'.join('# 标题 '+str(i) for i in range(2,111))+'\r\n尾稿\r\n'
cap_ok='x'*49998+'🌿';cap_plus='x'*49999+'🌿'
docs={'假订单.csv':csv,'会议草案.md':md,'边界.md':cap_ok,'超限.csv':cap_plus,'截断.md':'# 甲\n'+'x'*66000}
norm=lambda s:s.replace('\r\n','\n').replace('\r','\n')
with tempfile.TemporaryDirectory(prefix='sky-paired-docs-') as tmp:
 tmp=Path(tmp);folder=tmp/'synthetic';folder.mkdir();home=tmp/'home';home.mkdir()
 for n,s in docs.items():(folder/n).write_bytes(s.encode())
 def bytes_of(n):return len(docs[n].encode())
 p=subprocess.Popen([str(launcher),'--open-task','files'],cwd=launcher.parent,env={'LANG':'C.UTF-8','HOME':str(home),'PATH':'/usr/bin:/bin'},
      stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 try:
  assert select.select([p.stdout],[],[],12)[0];url=p.stdout.readline().strip();base=url.split('#')[0]
  assert re.fullmatch(r'http://127\.0\.0\.1:[1-9]\d{3,4}/#local-files',url)
  with sync_playwright() as pw:
   br=pw.chromium.launch(executable_path=str(chrome),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
   page=br.new_page(viewport={'width':390,'height':820},locale='zh-CN')
   posts=[];off=[];err=[];navigations=[]
   def network(r):
    if not r.request.url.startswith(base):off.append(r.request.url);r.abort();return
    if r.request.method!='GET':posts.append(r.request.url[len(base):])
    if r.request.is_navigation_request():navigations.append(r.request.url)
    r.continue_()
   page.route('**/*',network);page.on('pageerror',lambda e:err.append(str(e)))
   page.add_init_script("""window.counted=[];
    const orig=FileReader.prototype.readAsArrayBuffer;
    FileReader.prototype.readAsArrayBuffer=function(b){window.counted.push(b.size);return orig.call(this,b)};""")
   page.goto(url);read=lambda:page.evaluate('window.counted')
   if a.expected_version:assert f'id="running-version">{a.expected_version}</dd>' in page.context.request.get(base+'guide/status').text()
   fp=page.locator('#local-files');tx=page.locator('#local-text');cards=page.locator('#desk-tools')
   f=lambda k:fp.locator('[data-local-'+k+']');t=lambda k:tx.locator('#local-text-'+k)
   def preview(n):
    match=f('results').get_by_role('button',name=re.compile(re.escape(n)))
    match.focus();match.press('Enter');expect(f('title')).to_contain_text(n);expect(f('info')).not_to_contain_text('正在本地读取')
   def home(expected):
    page.locator('.brand').focus();page.locator('.brand').press('Enter')
    expect(cards.locator('a[href="#'+expected+'"]')).to_be_focused()
   def card(code):
    cards.locator('a[href="#'+code+'"]').focus();cards.locator('a[href="#'+code+'"]').press('Enter')
    expect(page.locator('#'+code+' > summary')).to_be_focused()
   with page.expect_file_chooser() as choose:f('pick-dir').click()
   choose.value.set_files(folder);expect(f('results').locator('button')).to_have_count(5);assert read()==[]
   f('search').fill('假订单')
   preview('假订单.csv');expect(f('view').get_by_role('table')).to_have_count(1)
   expect(f('info')).to_contain_text('仅显示前 160')
   f('view').locator('.local-delimited-source > summary').press('Enter')
   expect(f('view').locator('pre')).to_be_visible();assert f('view').locator('pre').text_content()==csv
   f('send-b').click();expect(f('handoff-status')).to_contain_text('手动选择比较');expect(t('b')).to_have_value('')
   before=read();home('local-files');card('local-text');t('mode').select_option('ordered')
   home('local-text');card('local-files');expect(f('search')).to_have_value('假订单')
   f('send-b').click();expect(f('handoff-status')).to_contain_text('先填入原文 A')
   f('send').focus();f('send').press('Enter');expect(t('a')).to_be_focused();expect(t('a')).to_have_value(norm(csv));expect(t('b')).to_have_value('')
   # File A occupies A. Pushing that file a second time to A is not an implicit replacement.
   out_before=t('output').input_value();f('send').click();expect(f('handoff-status')).to_contain_text('未覆盖')
   assert t('a').input_value()==norm(csv) and t('output').input_value()==out_before and read()==before
   f('overview-toggle').click();f('reset-filters').focus();f('reset-filters').press('Enter')
   expect(f('search')).to_be_focused();expect(f('overview-toggle')).to_have_attribute('aria-expanded','true')
   expect(f('output')).to_be_hidden();expect(f('results').locator('button')).to_have_count(5)
   expect(f('send-b')).to_be_hidden();expect(t('a')).to_have_value(norm(csv));assert read()==before
   preview('会议草案.md');nav=f('view').locator('.local-outline');expect(nav).to_contain_text('列出前 80')
   menu=nav.get_by_role('combobox');expect(menu.locator('option')).to_have_count(80)
   menu.focus();menu.press('End');menu.press('Tab');nav.get_by_role('button').press('Enter')
   expect(nav.get_by_role('status')).to_contain_text('第 80 行');assert f('view').locator('pre').text_content()==md
   f('send-b').focus();f('send-b').press('Enter');expect(t('b')).to_be_focused();expect(t('b')).to_have_value(norm(md));expect(t('a')).to_have_value(norm(csv))
   expect(t('status')).to_contain_text('对照 B');expect(t('status')).to_contain_text('换行统一为 LF')
   assert read()==before+[bytes_of('会议草案.md')]
   expect(t('result')).to_be_hidden();t('run').click();expect(t('result')).to_be_visible()
   prior=t('output').input_value();assert '尾稿' in prior and '尾行' in prior
   before=read();f('send-b').click();expect(f('handoff-status')).to_contain_text('对照 B 已有内容，未覆盖')
   f('send').click();expect(f('handoff-status')).to_contain_text('未覆盖')
   assert [t(k).input_value() for k in ('a','b','output')]==[norm(csv),norm(md),prior] and read()==before
   # Replace B only when its field is explicitly emptied. A remains byte-for-text except newline normalization.
   t('b').fill('');t('mode').select_option('compare')
   preview('边界.md');expect(f('send')).to_be_visible();expect(f('send-b')).to_be_visible()
   f('send-b').click();expect(t('b')).to_be_focused();assert t('b').input_value()==cap_ok
   assert t('b').evaluate('e=>e.value.length')==50000;expect(t('a')).to_have_value(norm(csv))
   preview('超限.csv');expect(f('info')).to_contain_text('仅显示前 160');expect(f('send')).to_be_hidden();expect(f('send-b')).to_be_hidden()
   preview('截断.md');expect(f('info')).to_contain_text('仅显示前 64 KiB');expect(f('send')).to_be_hidden();expect(f('send-b')).to_be_hidden()
   assert [t(k).input_value() for k in ('a','b')]==[norm(csv),cap_ok]
   # Even if A becomes empty but B is a manually held, hidden draft, A handoff must not overwrite either workspace.
   t('a').fill('');t('mode').select_option('unique');preview('假订单.csv')
   f('send').click();expect(f('handoff-status')).to_contain_text('未覆盖')
   expect(t('a')).to_have_value('');assert t('b').input_value()==cap_ok
   f('send-b').click();expect(f('handoff-status')).to_contain_text('手动选择比较')
   assert t('b').input_value()==cap_ok
   measured=read();assert measured==[bytes_of('假订单.csv'),bytes_of('会议草案.md'),bytes_of('边界.md'),bytes_of('超限.csv'),65536,bytes_of('假订单.csv')],measured
   assert len(navigations)==1 and not posts and not off and not err,(navigations,posts,off,err)
   page.locator('#stop').click();expect(t('a')).to_have_value('');expect(t('b')).to_have_value('');expect(t('output')).to_have_value('')
   expect(f('results').locator('button')).to_have_count(0);assert read()==measured and posts==['api/stop'] and not off and not err
   print(f'PASS actual paired-document handoff; original CSV with clipped cell enters A in full; full 110-heading Markdown enters B from navigable 80-heading outline; default/empty A/occupied and hidden draft refusals; keyboard hub and filter reset no reread, preserved A+B and computed output. 50000 exact vs 50001 and 64 KiB refused, {len(measured)} preview reads {measured}, one top-level navigation, only Stop posts, no source writes.')
   page.close();br.close()
 finally:
  p.terminate();p.communicate(timeout=12);assert p.returncode==143
 assert all((folder/n).read_bytes()==text.encode() for n,text in docs.items())
