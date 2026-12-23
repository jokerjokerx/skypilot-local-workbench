"""Feature routing must focus existing controls without creating a preview or reading a file."""
import base64, os, sys, re, json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.query and not u.fragment and u.path=='/'
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 page=browser.new_page(viewport={'width':320,'height':640},locale='zh-CN')
 posts=[];outside=[];choosers=[];errors=[]
 def guard(r):
  if not r.request.url.startswith(base):outside.append(r.request.url);r.abort();return
  if r.request.method!='GET':posts.append(r.request.url)
  r.continue_()
 page.route('**/*',guard);page.on('pageerror',lambda e:errors.append(str(e)));page.on('filechooser',lambda e:choosers.append(True))
 page.add_init_script("""window.reads=0;for(const k of ['readAsArrayBuffer','readAsDataURL']){const f=FileReader.prototype[k];FileReader.prototype[k]=function(...args){++reads;return f.apply(this,args);};}""")
 page.goto(base+'#local-files')
 f=page.locator('#local-files');q=lambda n:f.locator('[data-local-'+n+']')
 def go(query,control):
  before=(page.evaluate('window.reads'),len(choosers))
  page.keyboard.press('Control+k');page.locator('#task-palette-query').fill(query);page.keyboard.press('Enter')
  expect(control).to_be_focused()
  assert before==(page.evaluate('window.reads'),len(choosers))
 navigate=[
   ('说明.md','Markdown 标题',f.locator('.local-outline select'),'# 提纲\n## 原文\n'.encode()),
   ('图.png','图片构图',f.locator('[data-photo-crop]'),base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')),
   ('表.csv','CSV 预览',f.locator('.local-delimited-scroll'),'标题,值\n样本,1'.encode()),
 ]
 with page.expect_file_chooser() as ev:q('pick-list').click()
 ev.value.set_files([{'name':name,'mimeType':'application/octet-stream','buffer':data} for name,_,__,data in navigate])
 for name,query,control,_ in navigate:
  q('results').get_by_role('button',name=re.compile(re.escape(name))).click()
  expect(control).to_be_visible()
  go(query,control)
  # No auto-expanding raw text, selecting headings or a crop ratio.
  assert f.locator('[data-outline-current]').count()==0 and f.locator('.local-delimited-source[open]').count()==0
  if name.endswith('.png'):expect(control).to_have_value('')
 go('容量概览',q('overview-toggle'))
 expect(q('overview-toggle')).to_have_attribute('aria-expanded','false')
 go('找大文件',q('order'));expect(q('order')).to_have_value('')
 # After clearing file scope the previous CSV control has gone; no implicit read/chooser.
 q('clear').click();go('CSV 预览',q('pick-list'))
 assert q('results').locator('li').count()==0 and len(choosers)==1
 assert not posts and not outside and not errors
 print(json.dumps({'actualPreviewControls':3,'capacityOpened':False,'sortChanged':False,'routeFileReads':0,'routeChoosers':0,'posts':0}))
 browser.close()
