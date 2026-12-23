"""Reset file filters, not files. Actual SkyPilot/Chromium, synthetic inputs only."""
import sys,json,re
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.query and not u.fragment and u.path=='/'
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 p=browser.new_page(viewport={'width':320,'height':640},locale='zh-CN')
 calls=[];denied=[];errs=[];choosers=[]
 def guard(r):
  if not r.request.url.startswith(base):denied.append(r.request.url);r.abort();return
  if r.request.method!='GET':calls.append(r.request.url)
  r.continue_()
 p.route('**/*',guard);p.on('pageerror',lambda e:errs.append(str(e)));p.on('filechooser',lambda e:choosers.append(True))
 p.add_init_script("""window.reads=0;for(const m of ['readAsArrayBuffer','readAsDataURL']){const old=FileReader.prototype[m];FileReader.prototype[m]=function(...args){++reads;return old.apply(this,args);};}""")
 p.goto(base+'#local-files');f=p.locator('#local-files')
 q=lambda n:f.locator('[data-local-'+n+']')
 reset=q('reset-filters')
 expect(reset).to_be_hidden()
 with p.expect_file_chooser() as ev:q('pick-list').click()
 ev.value.set_files([{'name':f'合成{i:02}.txt','mimeType':'text/plain','buffer':(f'合成{i}'*(i+1)).encode()} for i in range(52)])
 expect(q('status')).to_contain_text('52 / 52')
 expect(reset).to_be_hidden();assert p.evaluate('window.reads')==0
 initial=q('results').get_by_role('button').first.inner_text()
 p.locator('#local-text > summary').click();a=p.locator('#local-text-a');a.fill('独立草稿')
 q('search').fill('合成');q('kind').select_option('text');q('size-band').select_option('small')
 q('from').fill('2000-01-01');q('to').fill('2200-01-01');q('order').select_option('size')
 q('overview-toggle').click();expect(q('overview-toggle')).to_have_attribute('aria-expanded','true')
 q('next').click();expect(q('page')).to_contain_text('2 / 2')
 q('results').get_by_role('button').first.click();expect(q('view').locator('pre')).to_be_visible()
 before=p.evaluate('window.reads');assert before==1
 receipt=p.locator('[data-receipt-rows]').text_content()
 expect(reset).to_be_enabled();reset.press('Enter')
 expect(reset).to_be_hidden();expect(q('search')).to_be_focused()
 for k in ('search','kind','size-band','from','to','order'):expect(q(k)).to_have_value('')
 expect(q('status')).to_contain_text('52 / 52');expect(q('page')).to_contain_text('1 / 2')
 expect(q('results').get_by_role('button').first).to_have_text(initial,use_inner_text=True)
 expect(q('overview-toggle')).to_have_attribute('aria-expanded','true')
 expect(q('output')).to_be_hidden();expect(q('send')).to_be_hidden()
 expect(q('results').locator('[aria-current]')).to_have_count(0)
 expect(a).to_have_value('独立草稿');assert p.locator('[data-receipt-rows]').text_content()==receipt
 assert p.evaluate('window.reads')==before
 # Empty results and invalid date range can be recovered without re-selecting files.
 q('search').fill('永不匹配');expect(q('status')).to_contain_text('0 / 52')
 reset.press('Enter');expect(q('status')).to_contain_text('52 / 52')
 q('from').fill('2200-01-01');q('to').fill('2000-01-01');expect(q('status')).to_contain_text('开始日期晚于')
 expect(q('overview')).to_be_hidden();reset.press('Enter');expect(q('overview')).to_be_visible()
 q('order').select_option('recent');q('clear').click();expect(reset).to_be_hidden()
 expect(q('status')).to_contain_text('未选择')
 assert p.evaluate('window.reads')==before and len(choosers)==1 and not calls and not denied and not errs
 print(json.dumps({'scopeCount':52,'filtersAndOrderRestored':6,'page2ToPage1':True,'zeroAndInvalidDatesRecovered':True,'oldPreviewCleared':True,'textDraftAndReceiptsPreserved':True,'resetFileReads':0,'resetChoosers':0,'posts':0}))
 browser.close()
