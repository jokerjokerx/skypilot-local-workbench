"""Run against a disposable local SkyPilot process. Uses only the bundled synthetic note.
Usage: SKYPILOT_CHROMIUM=/path/chromium python tests/desktop/quickstart_browser.py http://127.0.0.1:PORT 0.5.4
"""
import argparse
import http.client
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('base')
parser.add_argument('version_token')
args = parser.parse_args()
base = args.base.rstrip('/')
url = urlsplit(base)
assert url.scheme == 'http' and url.hostname == '127.0.0.1' and url.port and not (url.username or url.password or url.path or url.query or url.fragment)
assert re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', args.version_token)
sample = '整理会议记录\n核对附件\n整理会议记录\n'.encode('utf-8')
expected = '整理会议记录\n核对附件\n'
def get(path, method='GET'):
    conn = http.client.HTTPConnection('127.0.0.1', url.port, timeout=5)
    try:
        conn.request(method, path); response = conn.getresponse()
        data = response.read(20000); assert not response.read()
        return response.status, dict((k.lower(),v) for k,v in response.getheaders()), data
    finally:
        conn.close()

for endpoint in ('/guide', '/guide/status', '/guide/example.txt'):
    code, headers, content = get(endpoint)
    assert code == 200 and headers['cache-control'] == 'no-store'
    assert headers['x-content-type-options'] == 'nosniff' and headers['referrer-policy'] == 'no-referrer'
    assert 'set-cookie' not in headers
    assert get(endpoint+'?unexpected=yes')[0] == 400
    assert get(endpoint, 'POST')[0] == 405
    if endpoint.endswith('.txt'):
        assert content == sample and 'attachment;' in headers['content-disposition'] and headers['content-type'].startswith('text/plain')
    else:
        assert headers['content-type'].startswith('text/html') and b'lang="zh-CN"' in content
        assert b'skypilot-session' not in content.lower() and b'<script' not in content.lower()
print('PASS three fixed GET routes; exact synthetic download, no-store/no cookies, query rejected and POST not allowed')

with TemporaryDirectory(prefix='skypilot-quickstart-test-') as d, sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
             args=['--disable-background-networking','--disable-sync','--no-proxy-server',
                   '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx = browser.new_context(service_workers='block', accept_downloads=True, locale='zh-CN', viewport={'width':390,'height':844})
    posts=[]; outside=[]; requests=[]; errors=[]
    def route(r):
        if not r.request.url.startswith(base+'/'):
            outside.append(r.request.url); r.abort(); return
        if r.request.method != 'GET': posts.append(r.request.url)
        requests.append(urlsplit(r.request.url).path)
        r.continue_()
    ctx.route('**/*', route)
    ctx.on('page', lambda p: p.on('pageerror', lambda e: errors.append(str(e))))
    home = ctx.new_page()
    assert home.goto(base+'/',wait_until='networkidle').ok
    text_panel = home.locator('#local-text')
    text_panel.locator(':scope > summary').click()
    home.locator('#local-text-a').fill('已存在的合成草稿')
    with ctx.expect_page() as popup:
        home.get_by_role('link',name='入门指南与运行检查（新标签页）').click()
    guide = popup.value; guide.wait_for_load_state('networkidle')
    expect(guide).to_have_title('入门指南 · SkyPilot')
    assert guide.evaluate('()=>window.opener === null')
    expect(guide.get_by_role('heading', name='先用一张练习便笺')).to_be_visible()
    assert guide.evaluate('()=>document.documentElement.scrollWidth <= innerWidth')
    expect(guide.locator('script')).to_have_count(0)
    with guide.expect_download() as event:
        guide.get_by_role('link',name='下载合成便笺（TXT）').click()
    downloaded=event.value
    assert downloaded.url == base+'/guide/example.txt' and downloaded.suggested_filename == 'SkyPilot-练习便笺.txt'
    path=Path(d)/downloaded.suggested_filename;downloaded.save_as(path)
    assert path.read_bytes()==sample
    guide.get_by_role('link',name='查看本机运行状态').click()
    expect(guide.locator('#running-version')).to_have_text(args.version_token)
    expect(guide.locator('#native-mode')).to_contain_text('本次不可用')
    assert guide.evaluate('()=>document.documentElement.scrollWidth <= innerWidth')
    guide.get_by_role('link',name='重新检查').click()
    expect(guide.locator('#running-version')).to_have_text(args.version_token)
    guide.get_by_role('link',name='返回入门指南').click()
    expect(guide.get_by_role('heading',name='三步练习')).to_be_visible()
    assert guide.locator('pre[aria-label="示例预期结果"]').text_content() == expected
    guide.close()
    expect(home.locator('#local-text-a')).to_have_value('已存在的合成草稿')
    home.locator('#local-text-clear').click()
    find=home.locator('#local-files')
    find.locator(':scope > summary').click()
    with home.expect_file_chooser() as choose:
        find.locator('[data-local-pick-list]').click()
    choose.value.set_files(path)
    find.locator('[data-local-results]').get_by_role('button').click()
    expect(find.locator('[data-local-view] pre')).to_contain_text('核对附件')
    find.locator('[data-local-send]').click()
    expect(home.locator('#local-text-a')).to_have_value(sample.decode())
    home.locator('#local-text-mode').select_option('unique')
    home.locator('#local-text-run').click()
    expect(home.locator('#local-text-output')).to_have_value(expected)
    home.locator('#local-text-export').click()
    with home.expect_download() as export: home.locator('#local-text-export-confirm').click()
    dcopy = export.value
    assert dcopy.failure() is None and dcopy.suggested_filename == 'skypilot-text-result.txt'
    assert dcopy.path().read_bytes() == expected.encode('utf-8')
    assert path.read_bytes()==sample
    assert not outside and not posts and not errors, (outside,posts,errors)
    observed=set(r for r in requests if r.startswith('/guide'))
    assert '/guide/status' in observed and observed <= {'/guide','/guide/status','/guide/example.txt'}, observed
    ctx.close()
    # Help and snapshot remain usable when the browser disables JavaScript.
    nj=browser.new_context(java_script_enabled=False)
    nj.route('**/*', route)
    p=nj.new_page();assert p.goto(base+'/guide').ok
    p.get_by_role('link',name='查看本机运行状态').click();expect(p.locator('#running-version')).to_have_text(args.version_token)
    nj.close();browser.close()
print('PASS real Chromium at 390px, no-JS guide + compiled version snapshot, separate tab preserves draft, download bytes -> real file chooser -> preview -> text dedupe; source unmodified; no POSTs/outside requests/page errors')
