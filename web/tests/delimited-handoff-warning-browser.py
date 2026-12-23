"""CSV/TSV handoff is plain text, not record editing. No real data or remote requests."""
import csv,io,json,re,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect,sync_playwright
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and u.path=='/' and not(u.username or u.password or u.query or u.fragment)
rule='按原文行去重，不是按表格记录去重'; consequence='可能破坏 CSV / TSV 结构'
def table(d):return '编号'+d+'备注\r\n1'+d+'"上午回访\r\n待确认"\r\n2'+d+'"下午回访\r\n待确认"\r\n'
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=str(Path(sys.argv[2]).resolve()),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 ctx=b.new_context(service_workers='block');p=ctx.new_page();off=[];writes=[];errors=[];dl=[]
 def guard(r):
  if not r.request.url.startswith(base):off.append(r.request.url);r.abort();return
  if r.request.method!='GET':writes.append(r.request.url)
  r.continue_()
 ctx.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda e:dl.append(1))
 p.goto(base+'#local-files');f=lambda k:p.locator('[data-local-'+k+']');t=lambda k:p.locator('#local-text-'+k);caption=f('view').locator('caption')
 texts={'甲草案.csv':table(','),'乙草案.tsv':table('\t'),'普通便笺.txt':'普通便笺\n普通便笺\n'}
 with p.expect_file_chooser() as ev:f('pick-list').click()
 ev.value.set_files([{'name':n,'mimeType':'text/plain','buffer':s.encode()} for n,s in texts.items()])
 def pick(n):f('results').get_by_role('button',name=re.compile(re.escape(n))).click()
 norm=lambda key:texts[key].replace('\r\n','\n')
 try:
  # A prior authored result must not be overwritten, nor acquire an unsolicited CSV notice.
  panel=p.locator('#local-text')
  if not panel.evaluate('e=>e.open'):panel.locator(':scope > summary').click()
  t('a').fill('已有草稿');t('run').click();pick('甲草案.csv')
  expect(caption).to_contain_text(rule,timeout=1800);expect(caption).to_contain_text(consequence);expect(f('info')).to_contain_text('共 3 条记录')
  f('send').click();expect(f('handoff-status')).to_contain_text('未覆盖');expect(t('output')).to_have_value('已有草稿')
  expect(t('status')).not_to_contain_text(rule)
  t('clear').press('Enter');f('send').click();expect(t('a')).to_be_focused();expect(t('a')).to_have_value(norm('甲草案.csv'));expect(t('result')).to_be_hidden()
  expect(t('status')).to_contain_text(rule);expect(t('status')).to_contain_text(consequence);expect(t('status')).to_contain_text('CRLF')
  # Actual rule is intentionally unchanged. Closing-quote lines from different rows
  # are identical; ordinary line dedup cannot be relied on for a record-valid CSV.
  t('run').click();dedup=t('output').input_value();assert len(list(csv.reader(io.StringIO(texts['甲草案.csv'],newline=''),strict=True)))==3
  try:list(csv.reader(io.StringIO(dedup,newline=''),strict=True))
  except csv.Error:pass
  else:raise AssertionError('expected unmatched quoted field after line-only dedup')
  expect(t('a')).to_have_value(norm('甲草案.csv'));expect(t('mode')).to_have_value('unique')
  t('mode').select_option('ordered');pick('乙草案.tsv')
  expect(caption).to_contain_text(rule);expect(caption).to_contain_text(consequence);f('send-b').click()
  expect(t('b')).to_be_focused();expect(t('b')).to_have_value(norm('乙草案.tsv'));expect(t('a')).to_have_value(norm('甲草案.csv'))
  expect(t('status')).to_contain_text(rule);expect(t('mode')).to_have_value('ordered');expect(t('result')).to_be_hidden()
  # Identical-text handling for normal notes has no transient CSV message, and no stale metadata is kept.
  t('clear').click();pick('普通便笺.txt');expect(caption).to_have_count(0);f('send').click()
  expect(t('a')).to_have_value(norm('普通便笺.txt'));expect(t('status')).not_to_contain_text(rule);expect(f('handoff-status')).not_to_contain_text(rule)
  t('clear').click();t('a').fill(norm('甲草案.csv'));expect(t('status')).not_to_contain_text(rule)
  assert not(off or writes or errors or dl)
  print(json.dumps({'chromium':b.version,'validated':['CSV and TSV caption','accepted A/B handoff notice plus CRLF disclosure','no notice on generic paste/text/failed handoff','existing drafts/mode/result untouched','independent parser: 3 valid records, unconditional line dedup can invalidate quoting'],'networkWrites':0,'downloads':0},ensure_ascii=False))
 finally:ctx.close();b.close()
