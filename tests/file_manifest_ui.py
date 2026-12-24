"""Check one user-selected synthetic directory on an already running SkyPilot on IPv4 loopback.
Usage: python3 tests/file_manifest_ui.py http://127.0.0.1:PORT /path/to/chromium
Requires Python Playwright and Chromium. No business files, external services, or clipboard.
"""
import hashlib,json,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import expect,sync_playwright

base=sys.argv[1].rstrip('/')+'/'
u=urlsplit(base)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and u.path=='/' and not (u.username or u.password or u.query or u.fragment)
with TemporaryDirectory() as tmp, sync_playwright() as pw:
    folder=Path(tmp)/'合成交接'
    folder.mkdir(); files=[]
    for n in range(65):
        group=folder/('成品' if n<55 else '备选')
        group.mkdir(exist_ok=True)
        p=group/(('合成 双空格  '+str(n) if n<2 else '合成-"a,b"-'+str(n))+'.bin')
        p.write_bytes((b'PRIVATE-CONTENT'+(b'.'*n)));files.append(p)
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    before={p:digest(p) for p in files}
    expected=[{'path':str(p.relative_to(folder.parent)),'bytes':p.stat().st_size} for p in files[:55][::-1]]
    b=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx=b.new_context(accept_downloads=True,locale='zh-CN',viewport={'width':390,'height':844},service_workers='block')
    page=ctx.new_page();events=[];network=[];external=[];errors=[]
    def local(route):
        req=route.request
        if not req.url.startswith(base): external.append(req.url);route.abort();return
        # Exempt only the bodyless-of-user-data capability lookup; keep every other request.
        if not (req.method=="POST" and req.url==base+"api/ai/status" and req.post_data_json=={}):
            network.append((req.method,req.url[len(base):]))
        route.continue_()
    page.route('**/*',local);page.on('download',lambda dl:events.append(dl.suggested_filename));page.on('pageerror',lambda e:errors.append(str(e)))
    page.add_init_script("""window.inputReads=0; window.clipCalls=0;
      for(const [proto,names] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL','readAsBinaryString']],
                                   [Blob.prototype,['arrayBuffer','text','stream','slice']]]){
        for(const name of names){const orig=proto[name];if(orig)proto[name]=function(...args){
          if(this instanceof FileReader || this instanceof File) window.inputReads++;
          return orig.apply(this,args);
        };}
      }
      if(navigator.clipboard)for(const k of ['write','writeText','read','readText']){
        Object.defineProperty(navigator.clipboard,k,{configurable:true,value(){window.clipCalls++;throw Error('No clipboard');}});
      }""")
    page.goto(base+'#local-files',wait_until='networkidle')
    q=lambda k:page.locator('[data-local-'+k+']')
    m=lambda k:q('manifest-'+k)
    expect(q('manifest')).to_be_hidden()
    def pick():
        with page.expect_file_chooser() as chooser:q('pick-dir').click()
        chooser.value.set_files(folder)
        expect(q('status')).to_contain_text('65 / 65')
        q('search').fill('成品');q('order').select_option('size');expect(q('status')).to_contain_text('55 / 65')
    pick()
    expect(q('results').get_by_role('button')).to_have_count(50)
    m('open').press('Enter');expect(m('heading')).to_be_focused()
    expect(m('range')).to_have_text('共 55 项；本页第 1 至 20 项。下载包含全部匹配项。')
    def current():return m('rows').locator('li bdi').all_text_contents()
    shown=current()
    m('next').press('Enter');shown+=current();expect(m('range')).to_contain_text('第 21 至 40 项')
    m('next').press('Enter');shown+=current();expect(m('range')).to_contain_text('第 41 至 55 项');expect(m('prev')).to_be_focused()
    assert shown==[r['path'] for r in expected]
    assert m('rows').locator('bdi').first.evaluate('(e)=>getComputedStyle(e).whiteSpace')=='pre-wrap'
    assert page.evaluate('document.documentElement.scrollWidth===innerWidth')
    m('cancel').press('Enter');expect(m('review')).to_be_hidden();expect(m('open')).to_be_focused()
    m('open').click();q('order').select_option('');expect(m('review')).to_be_hidden();expect(m('rows').locator('li')).to_have_count(0)
    m('open').click();q('search').fill('备选');expect(m('review')).to_be_hidden();expect(m('range')).to_be_empty()
    m('open').click();q('clear').click();expect(q('manifest')).to_be_hidden()
    pick();m('open').click()
    with page.expect_file_chooser() as chooser:q('pick-list').click()
    chooser.value.set_files(files[0])
    expect(m('review')).to_be_hidden()
    m('open').click();expect(m('range')).to_contain_text('共 1 项');assert current()==[files[0].name]
    with page.expect_response(lambda r:r.url==base+'api/stop' and r.request.method=='POST') as stopped:page.locator('#stop').click()
    assert stopped.value.status==200
    expect(q('manifest')).to_be_hidden();expect(m('rows').locator('li')).to_have_count(0)
    assert events==[]
    pick();m('open').press('Enter')
    with page.expect_download() as result:m('confirm').press('Enter')
    dl=result.value;assert dl.suggested_filename=='skypilot-file-list.json' and not dl.failure()
    payload=dl.path().read_bytes()
    assert json.loads(payload.decode('utf-8'))=={'version':1,'files':expected}
    assert b'PRIVATE-CONTENT' not in payload and str(folder.parent).encode() not in payload
    expect(m('open')).to_be_focused();expect(m('review')).to_be_hidden()
    receipts=page.locator('[data-receipt-rows]').text_content()
    assert '文件清单已交给浏览器下载' in receipts and '合成' not in receipts and files[0].name not in receipts
    assert events==['skypilot-file-list.json'] and not errors and not external,(events,errors,external)
    assert [path for method,path in network if method!='GET']==['api/stop']
    assert page.evaluate('[window.inputReads,window.clipCalls,localStorage.length,sessionStorage.length]')==[0,0,0,0]
    assert {p:digest(p) for p in files}==before
    ctx.close();b.close()
    print('PASS: 390px, 65 selected -> 55 matched, main page 50; independently checked every review row across 20/20/15 and all 55 JSON rows in requested size order. Cancel/filter/sort/clear/reselect/Stop invalidated pending review; no unwanted downloads, input content reads, clipboard, outside calls or private receipt details; 65 source files unchanged. Explicit JSON bytes:',len(payload))
