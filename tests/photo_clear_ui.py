"""Local synthetic PNG. Distinguish discarding an unexported cover from clearing the preview
after the handoff. No system path access other than the test's own temporary files."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import expect,sync_playwright
import os,sys,zlib,struct

base=sys.argv[1].rstrip('/');u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query
def png(w,h):
    def chunk(t,b):return struct.pack('>I',len(b))+t+b+struct.pack('>I',zlib.crc32(t+b))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+w*bytes([31,77,60,129]))*h))+chunk(b'IEND',b'')
with TemporaryDirectory(prefix='sky-cover-clear-') as temp,sync_playwright() as pw:
    work=Path(temp);src=work/'selected.png';original=png(31,41);src.write_bytes(original)
    b=pw.chromium.launch(executable_path=os.environ['SKYPILOT_CHROMIUM'],args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    p=b.new_page(viewport={'width':320,'height':640},color_scheme='dark');outer=[];error=[];downloads=[];posts=[]
    def guard(r):
        if not r.request.url.startswith(base+'/'):outer.append(r.request.url);r.abort();return
        if r.request.method!='GET':posts.append(r.request.url[len(base):])
        r.continue_()
    p.route('**/*',guard)
    p.on('pageerror',lambda e:error.append(str(e)));p.on('download',lambda d:downloads.append(d.suggested_filename))
    p.add_init_script("""window.failNextHandoff=false;const make=URL.createObjectURL.bind(URL);URL.createObjectURL=(b)=>{
       if(failNextHandoff){failNextHandoff=false;throw new Error('Synthetic handoff failure');}return make(b);
    };""")
    p.goto(base+'/#local-files');panel=p.locator('#local-files');q=lambda k:panel.locator('[data-photo-'+k+']');receipts=p.locator('[data-receipt-rows]')
    with p.expect_file_chooser() as c:panel.locator('[data-local-pick-list]').press('Enter')
    c.value.set_files(src);panel.locator('[data-local-results] button').press('Enter')
    q('crop').select_option('4:5');baseline=receipts.text_content()
    def generate():
        q('generate').press('Enter');expect(q('download')).to_be_enabled();expect(q('cover')).to_be_visible()
        expect(q('cancel')).to_have_accessible_name('放弃这张副本');expect(q('status')).to_contain_text('尚未下载')
    def discard():
        q('cancel').press('Enter');expect(q('cover')).to_have_count(0);expect(q('generate')).to_be_focused()
        expect(q('status')).to_have_text('已放弃本次副本。')
    def fail_once():
        p.evaluate('window.failNextHandoff=true');q('download').press('Enter')
        expect(q('status')).to_contain_text('未能发起下载');expect(q('download')).to_be_enabled()
        expect(q('cancel')).to_have_accessible_name('放弃这张副本')
    generate();discard();assert not downloads and receipts.text_content()==baseline
    generate();fail_once();discard();assert not downloads and receipts.text_content()==baseline
    generate();fail_once()
    with p.expect_download() as ev:q('download').press('Enter')
    d=ev.value;out=work/'download.png';d.save_as(out);assert d.failure() is None
    raw=out.read_bytes();assert raw[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',raw[16:24])==(28,35)
    expect(q('status')).to_contain_text('清除页面预览不会撤回该请求')
    expect(q('cancel')).to_have_accessible_name('清除页面预览');expect(q('download')).to_be_disabled()
    after=receipts.text_content();assert after!=baseline and '未核实保存' in after
    q('cancel').press('Enter');expect(q('status')).to_have_text('已清除页面预览，未撤回已交给浏览器的下载请求。')
    expect(q('cover')).to_have_count(0);expect(q('cancel')).to_be_hidden();expect(q('generate')).to_be_focused()
    assert receipts.text_content()==after and (src.read_bytes(),out.read_bytes())==(original,raw)
    q('crop').select_option('1:1');generate();discard();assert receipts.text_content()==after
    p.locator('#stop').press('Enter');assert not receipts.text_content() and not outer and not error and posts==['/api/stop']
    assert downloads==['skypilot-cover-4x5.png'] and (src.read_bytes(),out.read_bytes())==(original,raw)
    print(f'PASS Chromium {b.version}, 320px dark/keyboard: discard before handoff, discard after failed handoff, successful retry, clear preview after delivery, reset for next draft; exactly one actual PNG 28×35 ({len(raw)} bytes), source and downloaded SHA-256 unchanged; previous delivery receipt survives clear, Stop clears it. No further download or nonlocal requests.')
    b.close()
