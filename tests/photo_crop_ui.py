"""Synthetic local image framing, on a running SkyPilot build. No real photos or EXIF inspection.
Run with the same SKYPILOT_CHROMIUM and loopback URL as file_capacity_ui.py.
"""
import base64, os, struct, sys, zlib, re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

base=sys.argv[1].rstrip('/')
u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query and not u.fragment
def png(w,h):
    def ck(t,d):return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
    return b'\x89PNG\r\n\x1a\n'+ck(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+ck(b'IDAT',zlib.compress(h*(b'\x00'+w*b'\x33\x55\x66')))+ck(b'IEND',b'')

with TemporaryDirectory(prefix='sky-photo-only-fixtures-') as t, sync_playwright() as pw:
    scope=Path(t); initial={'横图.png':png(601,401),'像素.png':png(1,1),'极窄.png':png(1,4096),'近方图.png':png(2049,2048),'合成照片.jpg':base64.b64decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAQABgDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFgEBAQEAAAAAAAAAAAAAAAAAAAUG/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AgAElnQAH/9k='),'不合格.jpg':b'Not JPEG'}
    for n,data in initial.items():(scope/n).write_bytes(data)
    browser=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    page=browser.new_page(viewport={'width':430,'height':820},locale='zh-CN');calls=[];blocked=[];errors=[]
    def visit(r):
        if not r.request.url.startswith(base+'/'):blocked.append(r.request.url);r.abort();return
        # Allow precisely the local empty JSON readiness lookup, not any other POST.
        req=r.request
        if not (req.method=="POST" and req.url==base+"/api/ai/status" and req.post_data_json=={}):
            calls.append((req.method,req.url[len(base):]))
        r.continue_()
    page.route('**/*',visit);page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script("""window.imageReads=[];for(const key of ['readAsArrayBuffer','readAsDataURL']){
       const original=FileReader.prototype[key];FileReader.prototype[key]=function(b){window.imageReads.push([key,b.size]);return original.apply(this,arguments);};
    }""")
    page.goto(base+'/#local-files',wait_until='networkidle'); panel=page.locator('#local-files')
    with page.expect_file_chooser() as chooser:panel.locator('[data-local-pick-dir]').click()
    chooser.value.set_files(scope)
    q=lambda key:panel.locator('[data-photo-'+key+']')
    assert page.evaluate('window.imageReads')==[]
    click=lambda name:panel.locator('[data-local-results]').get_by_role('button').filter(has_text=name).click()
    click('横图.png')
    expect(q('geometry')).to_have_text('横图 · 显示比例 601:401 · 241,001 像素')
    q('crop').select_option('9:16')
    expect(q('result')).to_have_text('最大居中裁框 225 × 400（90,000 像素，保留约 37.3%）。四边裁去：左 188、右 188、上 0、下 1 像素。未分析主体位置。')
    q('crop').select_option('1:1')
    expect(q('result')).to_contain_text('401 × 401'); expect(q('result')).to_contain_text('左 100、右 100、上 0、下 0')
    q('crop').select_option('')
    expect(q('result')).to_contain_text('不会裁图或生成文件')
    assert page.evaluate('window.imageReads')==[['readAsArrayBuffer',len(initial['横图.png'])],['readAsDataURL',len(initial['横图.png'])]]
    click('像素.png')
    expect(q('geometry')).to_have_text('方图 · 显示比例 1:1 · 1 像素')
    q('crop').select_option('9:16');expect(q('result')).to_contain_text('原图太小')
    q('crop').select_option('1:1');expect(q('result')).to_contain_text('保留100%');expect(q('result')).to_contain_text('无需裁切')
    click('合成照片.jpg');expect(q('geometry')).to_have_text('横图 · 显示比例 3:2 · 384 像素')
    q('crop').select_option('3:2');expect(q('result')).to_contain_text('保留100%');expect(q('result')).to_contain_text('无需裁切')
    click('极窄.png');q('crop').select_option('1:1')
    expect(q('result')).to_contain_text('保留不足 0.1%');expect(q('result')).to_contain_text('上 2047、下 2048')
    click('近方图.png');q('crop').select_option('1:1')
    expect(q('result')).to_contain_text('保留超过 99.9%');expect(q('result')).to_contain_text('左 0、右 1')
    click('不合格.jpg');expect(q('crop')).to_have_count(0)
    expect(panel.locator('[data-local-info]')).to_contain_text('图片格式')
    click('横图.png');expect(q('crop')).to_have_value('')
    page.locator('#stop').click();expect(q('result')).to_have_count(0)
    assert not errors and not blocked
    assert [p for m,p in calls if m!='GET']==['/api/stop']
    assert page.evaluate('localStorage.length===0 && sessionStorage.length===0')
    assert initial=={f.name:f.read_bytes() for f in scope.iterdir()}
    browser.close()
print('PASS real Chromium: 601x401 -> 9:16 is 225x400/37.3% (left/right 188; top 0/bottom 1), square estimate and 1x1 exact/impossible ratios. Native JPEG 24x16 exact 3:2; 1x4096 and 2049x2048 neither falsely round to 0% nor to 100%. No additional file reads during estimate, invalid image has no estimator, stop clears report, no mutation/nonlocal calls.')
