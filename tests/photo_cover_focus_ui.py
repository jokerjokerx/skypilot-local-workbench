"""Real tab navigation and explicitly confirmed generated outputs in two widths and two schemes."""
import io,json,sys
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
base=sys.argv[1].rstrip('/')+'/'
u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and u.path=='/' and not(u.username or u.password or u.query or u.fragment)
out=Path(sys.argv[3]) if len(sys.argv)>3 else None
if out:out.mkdir(parents=True,exist_ok=True)
im=Image.new('RGB',(810,480),'#86aba9');dr=ImageDraw.Draw(im);dr.rectangle((250,85,550,390),fill='#224e4b');fi=io.BytesIO();im.save(fi,'PNG')
rgb="""(e)=>{let st=getComputedStyle(e);
 const rgb=s=>s.match(/[\\d.]+/g).slice(0,3).map(Number);
 const Y=a=>{a=a.map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return (a[0]*.2126+a[1]*.7152+a[2]*.0722);};
 let surf=e;while(surf && getComputedStyle(surf).backgroundColor==='rgba(0, 0, 0, 0)')surf=surf.parentElement;
 let a=Y(rgb(getComputedStyle(surf).backgroundColor)),b=Y(rgb(st.color));return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
}"""
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 for width,theme in [(320,'dark'),(430,'light'),(430,'dark'),(320,'light')]:
  ctx=b.new_context(viewport={'width':width,'height':760},color_scheme=theme,reduced_motion='reduce',locale='zh-CN',accept_downloads=True)
  p=ctx.new_page();p.set_default_timeout(3500);dls=[];posts=[];bad=[];errs=[];measures={}
  def gate(r):
   if not r.request.url.startswith(base):bad.append(r.request.url);r.abort();return
   if r.request.method!='GET':posts.append(r.request.url.removeprefix(base))
   r.continue_()
  p.route('**/*',gate);p.on('download',lambda d:dls.append(d.suggested_filename));p.on('pageerror',lambda e:errs.append(str(e)))
  p.add_init_script("""window.outputEncodes=0;
    const orig=HTMLCanvasElement.prototype.toBlob;HTMLCanvasElement.prototype.toBlob=function(...a){++outputEncodes;return orig.apply(this,a);};""")
  p.goto(base+'#local-text')
  def audit(name,c):
   expect(c).to_be_visible();h=c.bounding_box()['height'];t=c.inner_text();cr=c.evaluate(rgb);assert cr>=4.5,(theme,name,cr)
   assert t.strip() and c.get_attribute('type')=='button';measures[name]=[round(h,1),round(cr,2)]
  def focused():return p.evaluate("""()=>{const e=document.activeElement;return e.id || Object.keys(e.dataset)[0] || e.tagName}""")
  a=p.locator('#local-text-a');a.fill('练习\n练习');t=lambda q:p.locator('#local-text-'+q)
  t('run').press('Enter');audit('txtOffer',t('export'))
  t('export').press('Enter');expect(t('export-confirm')).to_be_focused();audit('txtConfirm',t('export-confirm'));audit('txtCancel',t('export-cancel'))
  p.keyboard.press('Tab');expect(t('export-cancel')).to_be_focused();p.keyboard.press('Enter');expect(t('export')).to_be_focused()
  assert dls==[]
  t('export').press('Enter');p.emulate_media(color_scheme='light' if theme=='dark' else 'dark');expect(t('export-confirm')).to_be_focused()
  with p.expect_download() as ev:p.keyboard.press('Enter')
  assert ev.value.suggested_filename=='skypilot-text-result.txt'
  expect(t('export')).to_be_focused();expect(a).to_have_value('练习\n练习')
  p.emulate_media(color_scheme=theme);p.locator('.brand').click();p.locator('.task-hub a[href="#local-files"]').press('Enter')
  with p.expect_file_chooser() as ev:p.locator('[data-local-pick-list]').press('Enter')
  ev.value.set_files([{'name':'封面练习.png','mimeType':'image/png','buffer':fi.getvalue()}])
  p.locator('[data-local-results] button').first.press('Enter')
  ph=lambda q:p.locator('[data-photo-'+q+']')
  ph('crop').focus();ph('crop').select_option('16:9');expect(ph('generate')).to_be_enabled();p.keyboard.press('Tab');expect(ph('generate')).to_be_focused()
  audit('pngGenerate',ph('generate'));p.keyboard.press('Enter');expect(ph('download')).to_be_enabled();expect(ph('cover')).to_be_visible()
  afterGenerate=focused();p.keyboard.press('Tab');afterGenerateTab=focused()
  audit('pngDownload',ph('download'));audit('pngCancel',ph('cancel'))
  assert p.evaluate('document.documentElement.scrollWidth===innerWidth')
  assert dls==['skypilot-text-result.txt'] and p.evaluate('outputEncodes')==1
  # Reach cancel in DOM order, not by programmatically moving focus there.
  assert afterGenerateTab=='photoDownload',afterGenerateTab
  p.keyboard.press('Tab');expect(ph('cancel')).to_be_focused();p.keyboard.press('Enter')
  expect(ph('cover')).to_have_count(0);expect(ph('generate')).to_be_focused()
  afterCancel=focused()
  assert p.evaluate('outputEncodes')==1 and dls==['skypilot-text-result.txt']
  assert all(measures[k][0]>=44 for k in ('pngGenerate','pngDownload','pngCancel')),measures
  # Space from the restored button is now the only action that requests a new encode.
  p.keyboard.press('Space');expect(ph('download')).to_be_enabled();assert p.evaluate('outputEncodes')==2
  p.emulate_media(color_scheme='light' if theme=='dark' else 'dark')
  with p.expect_download() as ev:ph('download').press('Enter')
  assert ev.value.suggested_filename=='skypilot-cover-16x9.png'
  expect(ph('download')).to_be_disabled();afterDownload=focused()
  p.emulate_media(color_scheme=theme)
  ph('crop').select_option('9:16');expect(ph('cover')).to_have_count(0);expect(ph('download')).to_be_hidden()
  ph('generate').press('Enter');expect(ph('download')).to_be_enabled()
  ph('download').focus()
  if out:p.screenshot(path=str(out/f'cover-{width}-{theme}.png'),caret='hide',animations='disabled')
  p.locator('#stop').press('Enter');expect(ph('cover')).to_have_count(0);expect(t('export')).to_be_hidden();expect(a).to_have_value('')
  assert posts==['api/stop'] and not bad and not errs and dls==['skypilot-text-result.txt','skypilot-cover-16x9.png'],(posts,bad,errs,dls)
  print(json.dumps(dict(width=width,theme=theme,measures=measures,afterGenerate=afterGenerate,afterGenerateTab=afterGenerateTab,afterCancel=afterCancel,afterDownload=afterDownload,explicitDownloads=len(dls),unexpectedDownloads=0,externalRequests=0),ensure_ascii=False),flush=True);ctx.close()
 b.close()
