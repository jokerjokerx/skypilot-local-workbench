"""System theme is live CSS, including previews and keyboard focus; real local Chromium, synthetic files."""
import json,re,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
base=sys.argv[1].rstrip('/')+'/'
u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and u.path=='/' and not(u.query or u.fragment)
out=Path(sys.argv[3]) if len(sys.argv)>3 else None
if out:out.mkdir(parents=True,exist_ok=True)
# Read the cascade and actual ancestor surfaces, not palette declarations. Test samples are
# opaque text and transparent or opaque fills; don't silently ignore opacity/gradients.
contrast_js="""(e, what) => {
 const parse=s=>{const n=s.match(/[\\d.]+/g).map(Number); if(n.length===4&&n[3]!==1)throw Error(s); return n.slice(0,3);};
 const light=c=>{const t=c.map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*t[0]+.7152*t[1]+.0722*t[2];};
 let b=null;for(let x=e;x;x=x.parentElement){const st=getComputedStyle(x);
   if(st.opacity!=='1'||st.backgroundImage!=='none')throw Error('nonflat element');
   const value=st.backgroundColor;if(b===null && value!=='rgba(0, 0, 0, 0)' && value!=='transparent')b=parse(value);
 }
 if(!b)throw Error('no background');
 const style=getComputedStyle(e);const f=parse(what==='outline'?style.outlineColor:what==='border'?style.borderLeftColor:what==='placeholder'?getComputedStyle(e,'::placeholder').color:style.color);
 const a=light(b),z=light(f);return (Math.max(a,z)+.05)/(Math.min(a,z)+.05);
}"""
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 report={};posts=[];outside=[];err=[];docs=[];requests=[]
 for theme in ('light','dark'):
  ctx=b.new_context(locale='zh-CN',color_scheme=theme,reduced_motion='reduce',viewport={'width':1100,'height':820})
  def guard(r):
   if not r.request.url.startswith(base):outside.append(1);r.abort();return
   if r.request.method!='GET':posts.append(r.request.method)
   requests.append(r.request.url)
   if r.request.is_navigation_request():docs.append(r.request.url)
   r.continue_()
  ctx.route('**/*',guard);p=ctx.new_page();p.on('pageerror',lambda e:err.append(str(e)))
  p.add_init_script("""window.fileReads=0;for(const n of ['readAsArrayBuffer','readAsDataURL']){const f=FileReader.prototype[n];FileReader.prototype[n]=function(...a){window.fileReads++;return f.apply(this,a);};}""")
  p.goto(base);expect(p.locator('#task-palette-button')).to_be_visible()
  def snap(name):
   if out:p.screenshot(path=str(out/(theme+'-'+name+'.png')),animations='disabled',caret='hide')
  def actual_scheme():return p.locator('html').evaluate('e=>getComputedStyle(e).colorScheme')
  assert actual_scheme()==theme,(theme,actual_scheme())
  def readable(name,loc,checks,minimum=4.5,what='text'):
   l=p.locator(loc).first;expect(l).to_be_visible()
   ratio=l.evaluate(contrast_js,what);assert ratio>=minimum,(theme,name,round(ratio,2))
   checks[name]=round(ratio,2)
  checks={};snap('home')
  for key,sel in [('title','#intro-title'),('lede','.intro .lede'),('cards','.task-hub strong'),('cardHints','.task-hub small'),('brand','.brand'),('stop','#stop'),('openPalette','#task-palette-button')]:
   readable(key,sel,checks)
  p.locator('#task-palette-button').focus();p.keyboard.press('Control+k')
  expect(p.locator('#task-palette-query')).to_be_focused();p.keyboard.press('ArrowDown')
  readable('selectedOption','#task-palette [aria-selected=true]',checks)
  readable('optionHint','#task-palette [aria-selected=true] small',checks);snap('palette')
  p.keyboard.press('Escape')
  expect(p.locator('#task-palette-button')).to_be_focused()
  readable('keyboardFocus','#task-palette-button',checks,3,'outline')
  p.locator('.task-hub a[href="#local-text"]').click()
  a=p.locator('#local-text-a')
  if theme=='dark':readable('placeholder','#local-text-a',checks,4.5,'placeholder')
  a.fill('合成会议简报\n校对表格\n合成会议简报')
  for key,sel in [('editor','#local-text-a'),('mode','#local-text-mode'),('run','#local-text-run')]:readable(key,sel,checks)
  p.locator('#local-text-run').press('Enter')
  expect(p.locator('#local-text-output')).to_have_value('合成会议简报\n校对表格')
  p.locator('.brand').click();p.locator('.task-hub a[href="#local-files"]').click()
  readable('disabledAction','[data-local-clear]',checks)
  with p.expect_file_chooser() as ev:p.locator('[data-local-pick-list]').click()
  ev.value.set_files([{'name':'日程.csv','mimeType':'text/csv','buffer':'事项,负责人\n校对简报,甲\n确认附件,乙\n撰写纪要,丙'.encode()}])
  p.locator('[data-local-results] button').first.press('Enter')
  grid=p.locator('.local-delimited-scroll');expect(grid).to_be_visible();grid.scroll_into_view_if_needed()
  for key,sel in [('fileSelected','[data-local-results] [aria-current=true]'),('date','[data-local-from]'),('tableHead','.local-delimited-scroll thead th'),('tableOdd','.local-delimited-scroll tbody tr:nth-child(1) td'),('tableEven','.local-delimited-scroll tbody tr:nth-child(2) td'),('tableCaption','.local-delimited-scroll caption'),('fileStatus','[data-local-status]')]:
   readable(key,sel,checks)
  if theme=='dark':
   readable('dateBoundary','[data-local-from]',checks,3,'border')
   readable('inputBoundary','#local-text-mode',checks,3,'border')
  snap('table')
  p.set_viewport_size({'width':320,'height':700});p.locator('.brand').click()
  assert p.evaluate('document.documentElement.scrollWidth===innerWidth')
  snap('narrow')
  # Changing OS/browser preference in-place while editing must not reinitialize the
  # page, issue network requests, clear a file, or edit text/keyboard focus.
  a.focus();a.press('End');docs0=len(docs);req0=len(requests);reads0=p.evaluate('window.fileReads');status=p.locator('[data-local-status]').inner_text()
  p.emulate_media(color_scheme='light' if theme=='dark' else 'dark')
  assert actual_scheme()!=theme
  expect(a).to_be_focused();expect(a).to_have_value('合成会议简报\n校对表格\n合成会议简报')
  expect(p.locator('#local-text-output')).to_have_value('合成会议简报\n校对表格')
  expect(grid).to_be_visible();assert status==p.locator('[data-local-status]').inner_text()
  assert req0==len(requests) and docs0==len(docs) and reads0==p.evaluate('window.fileReads')==1
  assert not p.evaluate('localStorage.length || sessionStorage.length')
  p.emulate_media(color_scheme=theme)
  p.goto(base+'guide');readable('guide','#learn',checks);readable('guideLink','a[download]',checks)
  p.goto(base+'guide/status');readable('statusPage','#native-mode',checks)
  assert not p.evaluate('document.documentElement.scrollWidth>innerWidth')
  # Print and OS forced colors retain their own palette rather than the screen-only one.
  if theme=='dark':
   p.emulate_media(media='print',color_scheme='dark');assert actual_scheme()=='light'
   p.emulate_media(media='screen',forced_colors='active',color_scheme='dark')
   assert actual_scheme()!='dark'
  ctx.close()
  ctx=b.new_context(java_script_enabled=False,color_scheme=theme,locale='zh-CN')
  ctx.route('**/*',guard);p=ctx.new_page();p.goto(base)
  readable('noScriptWarning','noscript .notice',checks)
  ctx.close();report[theme]=checks
 assert not(posts or outside or err),(posts,outside,err)
 print(json.dumps({'chromium':b.version,'contrast':report,'noReloadOnThemeChange':True,'inProgressTextAndFilePreserved':True,'screenWidths':[320,1100],'external':len(outside),'posts':len(posts)},ensure_ascii=False))
 b.close()
