"""Check selected-image limits and recovery in real SkyPilot Chromium with generated, not user, images.
Test-only dependencies: Pillow and playwright. No network, graphical chooser, EXIF, or account required.
Usage: SKYPILOT_CHROMIUM=/path/to/chromium python tests/photo_guidance_ui.py http://127.0.0.1:PORT
"""
import os, random, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from PIL import Image
from playwright.sync_api import sync_playwright, expect

base=sys.argv[1].rstrip('/')
u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query and not u.fragment
with TemporaryDirectory(prefix='synthetic-photo-limit-') as td, sync_playwright() as pw:
    scope=Path(td)
    def flat(name,size):
        # Generated solid raster only. No installed/user photos, tags or attached metadata.
        with Image.new('L',size,142) as im: im.save(scope/name)
    flat('原始尺寸.jpg',(4032,3024))
    flat('过长.png',(5000,10))
    flat('小副本.png',(2800,2100))
    (scope/'仅后缀.HEIC').write_bytes(b'synthetic extension-only example')
    with Image.frombytes('RGB',(2048,2048),random.Random(42).randbytes(2048*2048*3)) as im:
        im.save(scope/'噪声照片.jpg',quality=99,subsampling=0)
    large=(scope/'噪声照片.jpg').stat().st_size
    small=(scope/'原始尺寸.jpg').stat().st_size
    assert 0<small<4*1024*1024<large
    info={p.name:(p.stat().st_size,p.stat().st_mtime_ns) for p in scope.iterdir()}
    browser=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    page=browser.new_page(viewport={'width':430,'height':820},locale='zh-CN');calls=[];errors=[];bad=[]
    def route(r):
        if not r.request.url.startswith(base+'/'):bad.append(r.request.url);r.abort();return
        calls.append((r.request.method,r.request.url[len(base):]));r.continue_()
    page.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script("""window.readCalls=[]; for (const m of ['readAsArrayBuffer','readAsDataURL','readAsText']) {
        const original=FileReader.prototype[m];FileReader.prototype[m]=function(blob){window.readCalls.push(m);return original.apply(this,arguments);};
    }""")
    page.goto(base+'/#local-files',wait_until='networkidle'); panel=page.locator('#local-files')
    get=lambda key:panel.locator('[data-local-'+key+']')
    with page.expect_file_chooser() as picker:get('pick-dir').click()
    picker.value.set_files(scope)
    expect(get('status')).to_contain_text('5 / 5')
    click=lambda name:get('results').get_by_role('button').filter(has_text=name).click()
    click('仅后缀.HEIC');expect(get('info')).to_contain_text('此扩展名不支持图片预览，未读取内容')
    click('噪声照片.jpg');expect(get('info')).to_contain_text(f'{large:,} 字节，超过 4 MiB。未读取内容或尺寸')
    assert page.evaluate('window.readCalls')==[]
    click('原始尺寸.jpg');expect(get('info')).to_contain_text('文件头标注 4032 × 3024，超过总计 800 万像素上限。未解码图片')
    expect(get('info')).to_contain_text('另存静态 JPEG/PNG 副本')
    expect(get('view').locator('img')).to_have_count(0);expect(panel.locator('[data-photo-crop]')).to_have_count(0)
    assert page.evaluate('window.readCalls')==['readAsArrayBuffer']
    click('过长.png');expect(get('info')).to_contain_text('文件头标注 5000 × 10，超过单边 4,096 像素上限')
    assert page.evaluate('window.readCalls')==['readAsArrayBuffer']*2
    click('小副本.png');expect(get('info')).to_contain_text('本地预览 · 2800 × 2100')
    expect(panel.locator('[data-photo-crop]')).to_be_visible()
    assert page.evaluate('window.readCalls')==['readAsArrayBuffer']*3+['readAsDataURL']
    page.locator('#stop').click();expect(get('info')).to_have_text('')
    assert not errors and not bad and [p for m,p in calls if m!='GET']==['/api/stop']
    assert info=={p.name:(p.stat().st_size,p.stat().st_mtime_ns) for p in scope.iterdir()}
    browser.close()
print(f'PASS Chromium: valid 4032x3024 JPEG ({small:,} B, under 4 MiB) rejected specifically on 12,192,768 pixels; 5000x10 PNG rejected solely on side length; valid noisy 2048x2048 JPEG ({large:,} B) + HEIC extension fixture did not trigger content reads; 2800x2100 synthetic PNG previewed and enabled framing. Limits unchanged, no decode on rejection, originals unchanged, only Stop POST.')
