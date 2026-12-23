"""Synthetic VP8 container. Audit command reachability, local-only silent metadata and returned keyboard focus."""
import re,sys,json,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert u.hostname=='127.0.0.1' and u.scheme=='http' and u.port
out=Path(sys.argv[3]) if len(sys.argv)>3 else None
if out:out.mkdir(parents=True,exist_ok=True)
with TemporaryDirectory(prefix='sky-real-video-ux-') as tmp,sync_playwright() as pw:
 clip=Path(tmp)/'合成短片.webm';bad=Path(tmp)/'无效片段.webm';bad.write_bytes(b'plain-text fixture only')
 subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','color=c=blue:size=208x112:rate=10:duration=1.2','-map','0:v','-an','-map_metadata','-1','-c:v','libvpx','-threads','1','-pix_fmt','yuv420p',str(clip)],check=True)
 b=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 for w,theme in [(320,'dark'),(430,'light'),(320,'light'),(430,'dark')]:
  ctx=b.new_context(locale='zh-CN',color_scheme=theme,viewport={'width':w,'height':730},reduced_motion='reduce');p=ctx.new_page()
  remote=[];posts=[];errs=[];dls=[]
  def guard(r):
   if not r.request.url.startswith(base):remote.append(r.request.url);r.abort();return
   if r.request.method!='GET':posts.append(r.request.url)
   r.continue_()
  p.route('**/*',guard);p.on('pageerror',lambda e:errs.append(str(e)));p.on('download',lambda e:dls.append(str(e)))
  p.add_init_script("""window.probe={media:0,play:0,connected:0,read:0};const play=HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play=function(...a){++probe.play;return play.apply(this,a)};
    const fr=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(...a){++probe.read;return fr.apply(this,a)};
    const src=Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype,'src');Object.defineProperty(HTMLMediaElement.prototype,'src',{...src,set(v){if(this.tagName==='VIDEO'){
    if(this.isConnected||this.autoplay||this.controls||!this.muted||this.preload!=='metadata')throw Error('unexpected player');
    ++probe.media;}return src.set.call(this,v)}});
    new MutationObserver(rs=>{for(const r of rs)for(const n of r.addedNodes)if(n.nodeType===1 && n.matches('video[src]'))++probe.connected}).observe(document,{childList:true,subtree:true});""")
  p.goto(base+'#local-text');t=lambda q:p.locator('#local-text-'+q)
  a='　 姓名　\n\n姓名';bb='保留的 B 草稿';t('mode').select_option('ordered');t('a').fill(a);t('b').fill(bb)
  t('mode').select_option('tidyunique');expect(t('result')).to_be_hidden();t('run').press('Enter')
  expect(t('status')).to_contain_text('输入 3 行；清理后 2 行；去重后 1 行');expect(t('output')).to_have_value('姓名')
  p.locator('.brand').click();p.locator('.task-hub a[href="#local-files"]').press('Enter')
  q=lambda n:p.locator('[data-local-'+n+']');info=q('info');inspect=p.get_by_role('button',name='读取此视频的属性（不播放）')
  with p.expect_file_chooser() as ch:q('pick-list').press('Enter')
  ch.value.set_files([clip,bad]);rows=q('results')
  def active():return p.evaluate("""()=>{let e=document.activeElement;return Object.keys(e.dataset)[0]||e.id||e.tagName}""")
  def access(name):
   rows.get_by_role('button',name=re.compile(name)).press('Enter')
   p.keyboard.press('Tab');p.keyboard.press('Enter');expect(q('title')).to_be_focused()
   p.keyboard.press('Tab');expect(q('back-to-choice')).to_be_focused()
   p.keyboard.press('Tab');expect(inspect).to_be_focused()
   expect(info).to_have_attribute('role','status');expect(info).to_have_attribute('aria-live','polite')
  access('合成短片');assert p.evaluate('probe')==dict(media=0,play=0,connected=0,read=0)
  height=inspect.bounding_box()['height'];assert p.evaluate('document.documentElement.scrollWidth===innerWidth')
  p.keyboard.press('Enter');expect(info).to_contain_text('时长 1.2 秒 · 显示尺寸 208 × 112 像素')
  expect(inspect).to_be_focused();expect(inspect).to_be_disabled()
  spotDone=active()
  # Real repeated activation of the completed button must not read or decode again.
  p.keyboard.press('Enter');p.keyboard.press('Space')
  p.keyboard.press('Tab');spotDoneTab=active()
  assert p.evaluate('probe')==dict(media=1,play=0,connected=0,read=1)
  expect(q('view').locator('video')).to_have_count(0);expect(p.locator('video[src]')).to_have_count(0)
  expect(t('a')).to_have_value(a);expect(t('b')).to_have_value(bb);expect(t('output')).to_have_value('姓名')
  info.scroll_into_view_if_needed()
  if out:p.screenshot(path=str(out/f'info-{w}-{theme}.png'),animations='disabled',caret='hide')
  access('无效片段');p.keyboard.press('Enter');expect(info).to_contain_text('格式不符');expect(inspect).to_be_enabled()
  expect(inspect).to_be_focused();spotFail=active()
  # A *trusted and explicit* retry can now happen from the unmoved focus.
  assert p.evaluate('probe')==dict(media=1,play=0,connected=0,read=2)
  p.keyboard.press('Enter');expect(info).to_contain_text('格式不符');expect(inspect).to_be_focused()
  assert p.evaluate('probe')==dict(media=1,play=0,connected=0,read=3)
  p.keyboard.press('Tab');spotFailTab=active()
  assert not remote and not errs and not posts and not dls
  print(json.dumps(dict(width=w,theme=theme,inspectHeight=height,nativeStatus=True,successFocus=spotDone,successNextTab=spotDoneTab,errorFocus=spotFail,errorNextTab=spotFailTab,originalMode=t('mode').input_value(),mediaStarts=0,attachedVideo=0,selectedReadsBeforeAction=0),ensure_ascii=False),flush=True)
  ctx.close()
 b.close()
