"""Offline synthetic photos only. Run with a SkyPilot loopback URL and SKYPILOT_CHROMIUM.
The UI reports a download request only. This test separately saves and reopens its own downloads."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
import os, sys
from PIL import Image
from playwright.sync_api import sync_playwright, expect

base=sys.argv[1].rstrip('/'); u=urlsplit(base)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query and not u.fragment
def sha(path):return sha256(path.read_bytes()).hexdigest()
def assert_pixels(actual, reference, tolerance, transparent=False):
    assert actual.format=='PNG' and actual.size==reference.size
    a=actual.convert('RGBA'); e=reference.convert('RGBA')
    maximum=0
    for av,ev in zip((a.get_flattened_data if hasattr(a,'get_flattened_data') else a.getdata)(),
                     (e.get_flattened_data if hasattr(e,'get_flattened_data') else e.getdata)()):
        assert av[3]==ev[3],(av,ev)
        if transparent and ev[3]==0:continue # transparent RGB is unspecified
        maximum=max(maximum,max(abs(x-y) for x,y in zip(av[:3],ev[:3])))
    assert maximum<=tolerance,maximum
    return maximum

with TemporaryDirectory(prefix='sky-cover-only-') as tmp, sync_playwright() as pw:
    work=Path(tmp); scope=work/'inputs'; scope.mkdir(); out=work/'test-downloads';out.mkdir()
    # RGB landmarks differ in both axes, including through the centered crop.
    pixels=Image.new('RGB',(96,64)); pixels.putdata([
        (25+50*(x//16)%220,20+65*(y//16),10+30*((x//16 + 3*(y//16))%7))
        for y in range(64) for x in range(96)])
    for orientation in range(1,9):
        ex=Image.Exif();ex[274]=orientation;ex[315]='Synthetic fixture only'
        pixels.save(scope/f'fixture-{orientation}.jpg',quality=98,subsampling=0,exif=ex)
    alpha=Image.new('RGBA',(41,31));alpha.putdata([(x*5%256,y*7%256,(x+3*y)%256,[0,128,255][(x+y)%3])
        for y in range(31) for x in range(41)]);alpha.save(scope/'odd.png')
    Image.new('RGBA',(2304,3072),(0,42,96,128)).save(scope/'large.png')
    Image.new('RGBA',(1,1),(1,2,3,0)).save(scope/'tiny.png')
    Image.new('RGB',(4032,3024),(48,50,52)).save(scope/'over.jpg',quality=70)
    (scope/'overbytes.png').write_bytes(b'\0'*(4*1024*1024+1))
    initial={p.name:sha(p) for p in scope.iterdir()}; assert (scope/'over.jpg').stat().st_size<4*1024*1024
    browser=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    page=browser.new_page(locale='zh-CN',viewport={'width':430,'height':820})
    errors=[];blocked=[];calls=[];downloads=[]
    def visit(r):
        if not r.request.url.startswith(base+'/'):blocked.append(r.request.url);r.abort();return
        calls.append((r.request.method,r.request.url[len(base):]));r.continue_()
    page.route('**/*',visit);page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('download',lambda d:downloads.append(d.suggested_filename))
    page.add_init_script("""window.reads=[];for(const k of ['readAsArrayBuffer','readAsDataURL']){
      const f=FileReader.prototype[k];FileReader.prototype[k]=function(b){reads.push([k,b.size]);return f.apply(this,arguments);};
    }
    window.drain=null;window.delayEncode=false;window.failEncode=false;
    const native=HTMLCanvasElement.prototype.toBlob;
    HTMLCanvasElement.prototype.toBlob=function(cb,...args){return native.call(this,b=>{
      if(window.delayEncode){document.documentElement.dataset.syntheticEncode='ready';window.drain=()=>{
        delete document.documentElement.dataset.syntheticEncode;window.drain=null;cb(b);
      };}else cb(window.failEncode===2?new Blob([new Uint8Array(8*1024*1024+1)],{type:'image/png'}):window.failEncode?null:b);
    },...args);};""")
    page.goto(base+'/#local-files',wait_until='networkidle'); panel=page.locator('#local-files')
    with page.expect_file_chooser() as ch: panel.locator('[data-local-pick-dir]').click()
    ch.value.set_files(scope)
    def photo(name):panel.locator('[data-local-results]').get_by_role('button').filter(has_text=name).click()
    q=lambda key:panel.locator('[data-photo-'+key+']')
    reads=lambda:page.evaluate('reads.length'); assert reads()==0 and not downloads
    def generate(r):
        q('crop').select_option(r);expect(q('generate')).to_be_enabled();expect(q('download')).to_be_hidden()
        n=len(downloads);q('generate').click();expect(q('download')).to_be_enabled();expect(q('cover')).to_be_visible()
        expect(q('status')).to_contain_text('尚未下载');assert len(downloads)==n
    def fetch(r,index):
        # Single trusted click (test browser saves in its own temp directory, not alongside source).
        with page.expect_download() as ev:q('download').click()
        d=ev.value; assert d.suggested_filename==f'skypilot-cover-{r.replace(":","x")}.png'
        p=out/f'{index}.png';d.save_as(p);assert d.failure() is None and 0<p.stat().st_size<=8*1024*1024
        expect(q('status')).to_contain_text('已将下载请求交给浏览器');expect(q('download')).to_be_disabled()
        return p
    # No implicit generation or download when the user just changes a ratio.
    photo('odd.png');q('crop').select_option('9:16');n=reads()
    expect(q('cover')).to_have_count(0);assert not downloads
    # Programmatic click is ignored.
    q('generate').evaluate('(b)=>b.click()');expect(q('cover')).to_have_count(0)
    generate('9:16');assert n==reads()
    assert q('cover').evaluate('(el)=>el.getBoundingClientRect().width<=el.parentElement.clientWidth')
    q('download').evaluate('(b)=>b.click()');assert not downloads
    with Image.open(fetch('9:16','transparent')) as im:
        # 41x31 -> maximal 9:16 is 9x16 at (16,7); odd leftover pixel goes bottom.
        max_alpha_error=assert_pixels(im,alpha.crop((16,7,25,23)),1,True)
    assert n==reads()
    # Pillow independently decodes each fixture; these are explicit EXIF display transforms
    # on *synthetic* fixtures. Product does not inspect metadata.
    T=Image.Transpose
    transpose=[None,T.FLIP_LEFT_RIGHT,T.ROTATE_180,T.FLIP_TOP_BOTTOM,T.TRANSPOSE,T.ROTATE_270,T.TRANSVERSE,T.ROTATE_90]
    max_jpeg_error=0
    for i,mode in enumerate(transpose,1):
        photo(f'fixture-{i}.jpg');expect(q('geometry')).to_be_visible();r=reads();generate('4:5')
        with Image.open(scope/f'fixture-{i}.jpg') as src:ref=src.convert('RGB')
        if mode is not None:ref=ref.transpose(mode)
        w,h=ref.size;s=min(w//4,h//5);cw,ch=4*s,5*s;x=(w-cw)//2;y=(h-ch)//2
        with Image.open(fetch('4:5',f'orientation-{i}')) as im:
            assert not im.getexif() and 'Synthetic fixture only'.encode() not in (out/f'orientation-{i}.png').read_bytes()
            max_jpeg_error=max(max_jpeg_error,assert_pixels(im,ref.crop((x,y,x+cw,y+ch)),3))
        assert r==reads()
    photo('large.png');generate('9:16')
    with Image.open(fetch('9:16','bounded')) as im:
        assert im.size==(1080,1920) and im.convert('RGBA').getpixel((300,600))[3]==128
    photo('tiny.png');q('crop').select_option('9:16');expect(q('generate')).to_be_hidden()
    n=reads();photo('overbytes.png');expect(panel.locator('[data-local-info]')).to_contain_text('超过 4 MiB')
    assert reads()==n;expect(q('generate')).to_have_count(0)
    photo('over.jpg');expect(panel.locator('[data-local-info]')).to_contain_text('800 万像素');expect(q('generate')).to_have_count(0)
    assert reads()==n+1
    photo('odd.png');q('crop').select_option('1:1')
    for fake in [1,2]:
        page.evaluate('(x)=>window.failEncode=x',fake);q('generate').click();expect(q('status')).to_contain_text('未生成')
        expect(q('download')).to_be_hidden()
    page.evaluate('window.failEncode=false')
    # Save stale nodes only inside the test harness to explicitly check race invalidation.
    expected_downloads=len(downloads); assert expected_downloads==10
    for method in ['cancel','ratio','clear','replace','scope','close','stop']:
        # Ensure every iteration starts with the scope and panel restored.
        if not panel.evaluate('e=>e.open'):panel.locator('summary').click()
        with page.expect_file_chooser() as ch:panel.locator('[data-local-pick-dir]').click()
        ch.value.set_files(scope)
        photo('odd.png');q('crop').select_option('9:16')
        page.evaluate('window.delayEncode=true');q('generate').click();expect(page.locator('html')).to_have_attribute('data-synthetic-encode','ready')
        stale=q('download').element_handle()
        if method=='cancel':q('cancel').click()
        if method=='ratio':q('crop').select_option('1:1')
        if method=='clear':panel.locator('[data-local-clear]').click()
        if method=='replace':photo('fixture-1.jpg')
        if method=='scope':
            with page.expect_file_chooser() as ch:panel.locator('[data-local-pick-list]').click()
            ch.value.set_files(scope/'fixture-3.jpg')
        if method=='close':panel.locator('summary').click()
        if method=='stop':page.locator('#stop').click()
        page.evaluate('window.delayEncode=false;window.drain()');expect(q('cover')).to_have_count(0)
        expect(q('download')).to_be_hidden();stale.evaluate('e=>e.click()');assert len(downloads)==expected_downloads
    # Existing *ready* result also disappears, not just pending results.
    if not panel.evaluate('e=>e.open'):panel.locator('summary').click()
    with page.expect_file_chooser() as ch:panel.locator('[data-local-pick-dir]').click()
    ch.value.set_files(scope);photo('odd.png');generate('1:1');q('crop').select_option('4:5')
    expect(q('cover')).to_have_count(0);expect(q('download')).to_be_hidden()
    assert {p.name:sha(p) for p in scope.iterdir()}==initial and not errors and not blocked
    assert all(m=='GET' or p=='/api/stop' for m,p in calls) and len(downloads)==10
    assert page.evaluate('localStorage.length===0 && sessionStorage.length===0')
    print(f'PASS {browser.version}: reopened 10 actual PNG downloads; all 8 JPEG orientations matched independent center-pixel oracle (all pixels, max RGB difference {max_jpeg_error}); transparent odd PNG pixel alpha exact, max visible RGB difference {max_alpha_error}; capped 1080x1920; original {len(initial)} files unchanged; 7 cancel/clear/stop/switch races and new-ratio invalidation passed, zero extra content reads for 9 measured crops; local only.')
    browser.close()
