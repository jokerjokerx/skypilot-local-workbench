"""Accept the file-capacity workflow on an already-running SkyPilot loopback executable.
Run: SKYPILOT_CHROMIUM=/path/to/chromium python tests/file_capacity_ui.py http://127.0.0.1:PORT
All selected files are disposable fixtures. Sparse files exercise large-size metadata without reading content.
"""
import os, re, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

base=sys.argv[1].rstrip('/')
u=urlsplit(base)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query and not u.fragment
MiB=1024*1024
with TemporaryDirectory(prefix='sky-capacity-fixtures-') as t, sync_playwright() as pw:
    scope=Path(t)/'合成范围'
    scope.mkdir()
    def write(name,size,time):
        p=scope/name
        with p.open('xb') as f: f.truncate(size)
        os.utime(p,(time,time))
    stamp=1797854400
    for i in range(51):write(f'练习{i}.txt',1,stamp)
    write('空.md',0,stamp+1)
    write('报表.CSV',MiB,stamp+2)
    write('视频.MP4',100*MiB,stamp-50)
    write('资料.PDF',19,stamp+3)
    expected_metadata={p.name:(p.stat().st_mtime_ns,p.stat().st_size) for p in scope.iterdir()}
    browser=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    page=browser.new_page(viewport={'width':430,'height':890}, timezone_id='UTC', locale='zh-CN')
    calls=[]; errors=[]; blocked=[]
    def route(r):
        if not r.request.url.startswith(base+'/'):
            blocked.append(r.request.url);r.abort();return
        # Allow precisely the local empty JSON readiness lookup, not any other POST.
        req=r.request
        if not (req.method=="POST" and req.url==base+"/api/ai/status" and req.post_data_json=={}):
            calls.append((req.method,req.url[len(base):]))
        r.continue_()
    page.route('**/*',route)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script("""window.observedReads = 0; window.clipboardCalls = 0;
    for (const [proto,methods] of [[FileReader.prototype,['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']],
                                   [Blob.prototype,['arrayBuffer','text','stream','slice']]]) {
      for (const key of methods) { const original=proto[key]; if(original) proto[key]=function(...args) {
          window.observedReads++; return original.apply(this,args);
      }; }
    }
    if (navigator.clipboard) for(const method of ['write','writeText','read','readText']){
      Object.defineProperty(navigator.clipboard,method,{configurable:true,value(){window.clipboardCalls++;return Promise.reject();}});
    }""")
    page.goto(base+'/#local-files',wait_until='networkidle')
    panel=page.locator('#local-files')
    q=lambda k:panel.locator('[data-local-'+k+']')
    expect(panel).to_have_attribute('open','')
    expect(q('overview')).to_be_hidden()
    expect(q('size-band')).to_be_disabled()
    expect(q('order')).to_be_disabled()
    with page.expect_file_chooser() as chooser:q('pick-dir').click()
    chooser.value.set_files(scope)
    expect(q('status')).to_contain_text('55 / 55')
    expect(q('results').get_by_role('button')).to_have_count(50)
    expected=51+MiB+100*MiB+19
    expect(q('overview-head')).to_contain_text(f'{expected:,} 字节')
    q('overview-toggle').click()
    text=q('overview-report').input_value()
    assert '音视频：1 个，100.0 MiB' in text and '电子表格：1 个，1.0 MiB' in text and '文本与代码：52 个，51 字节' in text
    assert all(p.name not in text for p in scope.iterdir())
    q('next').click()
    expect(q('results').get_by_role('button')).to_have_count(5)
    assert q('overview-report').input_value()==text
    q('order').select_option('size')
    expect(q('results').get_by_role('button').first).to_contain_text('视频.MP4')
    q('order').select_option('recent')
    expect(q('results').get_by_role('button').first).to_contain_text('资料.PDF')
    q('size-band').select_option('large')
    expect(q('status')).to_contain_text('1 / 55')
    expect(q('overview-head')).to_contain_text('104,857,600 字节')
    q('size-band').select_option('medium')
    expect(q('status')).to_contain_text('1 / 55')
    expect(q('overview-head')).to_contain_text('1,048,576 字节')
    expect(q('results').get_by_role('button').first).to_contain_text('报表.CSV')
    q('size-band').select_option('zero')
    expect(q('status')).to_contain_text('1 / 55')
    expect(q('overview-head')).to_contain_text('0 字节')
    q('size-band').select_option('small')
    expect(q('status')).to_contain_text('52 / 55')
    q('search').fill('练习')
    expect(q('status')).to_contain_text('51 / 55')
    q('select-report').click()
    assert q('overview-report').evaluate('(e) => e.selectionStart===0 && e.selectionEnd===e.value.length && document.activeElement===e')
    assert '练习' not in q('overview-report').input_value()
    assert page.evaluate('window.clipboardCalls')==0 and page.evaluate('window.observedReads')==0
    assert page.evaluate('localStorage.length===0 && sessionStorage.length===0')
    q('search').fill('NO-SUCH-FILE')
    expect(q('overview-head')).to_contain_text('0 / 55 个文件，合计 0 字节')
    q('from').fill('2026-12-22');q('to').fill('2026-12-20')
    expect(q('overview')).to_be_hidden()
    expect(q('overview-report')).to_have_value('')
    # Date inversion must not hide previous summary in an exposed textarea.
    q('to').fill('2026-12-23')
    expect(q('overview')).to_be_visible()
    expect(q('overview-toggle')).to_have_attribute('aria-expanded','false')
    page.locator('#stop').click()
    expect(q('overview')).to_be_hidden()
    expect(q('overview-report')).to_have_value('')
    expect(q('size-band')).to_have_value('');expect(q('order')).to_have_value('')
    expect(q('size-band')).to_be_disabled()
    assert page.evaluate('window.observedReads')==0 and page.evaluate('window.clipboardCalls')==0
    assert not errors and not blocked, (errors,blocked)
    assert [p for m,p in calls if m!='GET']==['/api/stop']
    assert {p.name:(p.stat().st_mtime_ns,p.stat().st_size) for p in scope.iterdir()}==expected_metadata
    browser.close()
print('PASS real Chromium, 55 synthetic files (large sparse 100 MiB): 50+5 cross-page summary, size/recent order, four bands, name query, no-match and invalid-date/reset; exact bytes, selection-only private report. 0 content reads/clipboard calls/nonlocal requests; Stop only POST, original fixture sizes and modification times unchanged.')
