"""Two real localhost tabs plus synthetic PNG fixtures; check download handoff, not disk-save claims."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import sys,json,struct,zlib
from playwright.sync_api import sync_playwright,expect

URL=sys.argv[1].rstrip('/');u=urlsplit(URL)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not(u.username or u.password or u.path or u.query or u.fragment)
IMAGE='已显示所选本机图片预览'
SENT='图片副本已交给浏览器，未核实保存'
def chunk(k,b):return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b))
def png(red):return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',4,2,8,6,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+bytes([red,0,30,255])*4)*2))+chunk(b'IEND',b''))
with TemporaryDirectory(prefix='sky-synthetic-receipts-') as tmp,sync_playwright() as pw:
    files=[Path(tmp)/'不能写进回执的名字.png',Path(tmp)/'另一份合成资料.png']
    original=[png(80),png(190)]
    for f,data in zip(files,original):f.write_bytes(data)
    browser=pw.chromium.launch(executable_path=str(Path(sys.argv[2]).resolve(strict=True)),args=['--disable-background-networking','--disable-sync','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx=browser.new_context(accept_downloads=True,service_workers='block')
    errors=[];external=[];posts=[];downloads=[]
    def route(r):
        if not r.request.url.startswith(URL+'/'):external.append(r.request.url);r.abort();return
        if r.request.method!='GET':posts.append(r.request.url.removeprefix(URL))
        r.continue_()
    ctx.route('**/*',route)
    ctx.add_init_script("""window.encodeMode='native';window.releaseEncode=null;window.failClick=false;
    const enc=HTMLCanvasElement.prototype.toBlob,click=HTMLAnchorElement.prototype.click;
    HTMLCanvasElement.prototype.toBlob=function(cb,...args){return enc.call(this,blob=>{
      if(encodeMode==='hold'){document.documentElement.dataset.syntheticHeld='yes';window.releaseEncode=()=>{delete document.documentElement.dataset.syntheticHeld;window.releaseEncode=null;cb(blob)}}
      else cb(encodeMode==='error'?null:blob)
    },...args)};
    HTMLAnchorElement.prototype.click=function(){if(failClick)throw Error('synthetic browser refusal');return click.call(this)};
    """)
    a,b=ctx.new_page(),ctx.new_page()
    for p in (a,b):
        p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(d))
        p.goto(URL+'/#local-files',wait_until='networkidle');p.set_default_timeout(3500)
    rows=lambda p:p.locator('[data-receipt-rows] li')
    sel=lambda p,k:p.locator('[data-photo-'+k+']')
    def choose(p,i):
        panel=p.locator('#local-files')
        if not panel.evaluate('el=>el.open'):panel.locator('summary').click()
        with p.expect_file_chooser() as c:panel.locator('[data-local-pick-list]').click()
        c.value.set_files([files[i]])
        panel.locator('[data-local-results] button').click();expect(sel(p,'crop')).to_be_visible()
        sel(p,'crop').select_option('1:1')
    def ready(p):
        sel(p,'generate').press('Enter');expect(sel(p,'download')).to_be_enabled()
    def hold(p):
        p.evaluate("window.encodeMode='hold'");sel(p,'generate').press('Enter')
        expect(p.locator('html')).to_have_attribute('data-synthetic-held','yes')
    def release(p):p.evaluate("window.encodeMode='native';window.releaseEncode()")
    def send(p):
        with p.expect_download() as waiter:sel(p,'download').press('Enter')
        asset=waiter.value;assert asset.failure() is None and asset.suggested_filename=='skypilot-cover-1x1.png'
        data=asset.path().read_bytes();assert data.startswith(b'\x89PNG') and struct.unpack('>II',data[16:24])==(2,2)
        expect(sel(p,'status')).to_contain_text('交给浏览器');expect(sel(p,'download')).to_be_disabled()
    try:
        choose(a,0);expect(rows(a)).to_have_text([IMAGE]);expect(rows(b)).to_have_count(0)
        a.evaluate("window.encodeMode='error'");sel(a,'generate').press('Enter');expect(sel(a,'status')).to_contain_text('未生成')
        expect(rows(a)).to_have_text([IMAGE]);a.evaluate("window.encodeMode='native'")
        ready(a);sel(a,'download').evaluate('e=>e.click()');expect(rows(a)).to_have_text([IMAGE]);assert not downloads
        a.evaluate('window.failClick=true');sel(a,'download').press('Enter');expect(sel(a,'status')).to_contain_text('未能发起')
        expect(rows(a)).to_have_text([IMAGE]);assert not downloads
        a.evaluate('window.failClick=false');sel(a,'cancel').press('Enter');expect(sel(a,'download')).to_be_hidden();expect(rows(a)).to_have_text([IMAGE])
        ready(a);send(a);expect(rows(a)).to_have_text([SENT,IMAGE]);expect(rows(b)).to_have_count(0)
        # A scope replacement revokes the pending old encoder. Releasing it must not earn a receipt.
        hold(a);choose(a,1);release(a);expect(sel(a,'download')).to_be_hidden();expect(rows(a)).to_have_text([IMAGE,SENT,IMAGE])
        assert len(downloads)==1
        # A second real tab has its own history; stop in the *other* tab invalidates both and any late encoder.
        choose(b,0);ready(b);send(b);expect(rows(b)).to_have_text([SENT,IMAGE])
        expect(rows(a)).to_have_text([IMAGE,SENT,IMAGE]);hold(a)
        b.locator('#stop').click();expect(b.locator('#status')).to_contain_text('已停止')
        expect(rows(a)).to_have_count(0);expect(rows(b)).to_have_count(0)
        release(a);expect(sel(a,'download')).to_be_hidden();assert len(downloads)==2
        expect(rows(a)).to_have_count(0);expect(rows(b)).to_have_count(0)
        # Observe the real pagehide event during reload, after the app handler, without storing user content.
        choose(a,0);ready(a);send(a)
        a.evaluate("""window.name='pending';window.addEventListener('pagehide',()=>window.name='after:'+document.querySelectorAll('[data-receipt-rows] li').length,{once:true})""")
        a.reload(wait_until='networkidle');assert a.evaluate('window.name')=='after:0';expect(rows(a)).to_have_count(0)
        assert not errors and not external and posts==['/api/stop'] and len(downloads)==3
        assert [f.read_bytes() for f in files]==original
        print(json.dumps({'chromium':browser.version,'actualPngDownloads':3,'reopenedSize':[2,2],'fixedReceipt':SENT,'twoTabs':True,'noReceiptOn':['synthesized click','encoder failure','browser click refusal','cancel','late callback after file switch','late callback after other-tab Stop'],'pagehideObservedAfterClear':True,'scopeRead':'synthetic fixtures only','extraPosts':0},ensure_ascii=False))
    finally:ctx.close();browser.close()
