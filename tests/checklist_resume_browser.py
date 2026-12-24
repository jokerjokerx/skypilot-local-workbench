"""Real Chromium + compiled loopback service. User-chosen synthetic JSON only.
No provider configured, no external data/API. Exercises actual downloads and a
test-controlled delayed FileReader callback to prove cancel/Stop/stale boundaries.
"""
import argparse, json, os, tempfile
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running

def canonical(items):
    # JSON.stringify canonical output for these well-formed synthetic Unicode strings.
    return (json.dumps(dict(format='skypilot-checklist',version=1,items=items),ensure_ascii=False,indent=2)+'\n').encode()

def run(cmd):
    checks=[];foreign=[];posts=[];errors=[];downloads=[]
    def check(label,condition=True):
        assert condition,label;checks.append(label)
    rows=[{'text':'  核对蓝色笔记本 🌿  ','checked':True},{'text':'归还投影机','checked':False},
          {'text':'归还投影机','checked':False},{'text':'<img src="https://example.invalid/never">','checked':False}]
    expected=canonical(rows)
    with tempfile.TemporaryDirectory(prefix='skypilot-checkpoint-') as tmp,running(cmd,{}) as svc,sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
                 args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
        ctx=b.new_context(accept_downloads=True,service_workers='block',locale='zh-CN',viewport={'width':1024,'height':760})
        p=ctx.new_page();p.set_default_timeout(6000);base=svc.url.rstrip('/')+'/'
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('download',lambda d:downloads.append(d.suggested_filename))
        def gate(r):
            req=r.request
            if not req.url.startswith(base):foreign.append(req.url);r.abort();return
            if req.method=='POST':posts.append(urlsplit(req.url).path)
            r.continue_()
        ctx.route('**/*',gate)
        p.add_init_script("""(()=>{
          window.fixture={reads:0,storage:0,delay:false,pending:null};
          const old=FileReader.prototype.readAsArrayBuffer;
          FileReader.prototype.readAsArrayBuffer=function(...xs){
            fixture.reads++; if(fixture.delay){const cb=this.onload;
              this.onload=()=>{fixture.pending=()=>cb.call(this)};}return old.apply(this,xs);
          };
          const s=Storage.prototype.setItem;Storage.prototype.setItem=function(...xs){fixture.storage++;return s.apply(this,xs);};
        })()""")
        p.goto(base,wait_until='networkidle')
        dc=lambda name:p.locator('#dc-'+name)
        def rowtexts():return [e.text_content() for e in dc('items').locator('li label span').all()]
        def add(text):
            dc('input').fill(text);dc('preview').click();dc('add').click()
        def select(data=expected,name='synthetic.json'):
            dc('restore-file').set_input_files(dict(name=name,mimeType='application/json',buffer=data))
        def read():
            dc('restore-read').click();expect(dc('restore-panel')).to_be_visible()
        def delayed():
            select()
            p.evaluate('fixture.delay=true;fixture.pending=null')
            dc('restore-read').click()
            # Strict CSP intentionally disallows eval; bound test polling via
            # ordinary DevTools evaluate rather than wait_for_function's eval.
            for _ in range(100):
                if p.evaluate('typeof fixture.pending==="function"'):break
                p.wait_for_timeout(30)
            else:raise AssertionError('test fixture did not capture read callback')
        def release():
            p.evaluate('fixture.delay=false;fixture.pending();fixture.pending=null')
        def check_no_storage():
            return p.evaluate('fixture.storage===0&&!localStorage.length&&!sessionStorage.length')
        add('\n'.join(x['text'] for x in rows));dc('check-1').check()
        dc('snapshot-save').click()
        review=dc('export-preview').text_content();assert review.encode()==expected
        dc('export-cancel').click();assert not downloads
        dc('snapshot-save').click();dc('check-1').uncheck();expect(dc('export-panel')).to_be_hidden()
        dc('check-1').check();dc('snapshot-save').click()
        with p.expect_download() as dl:dc('download').click()
        saved=Path(tmp)/'personal-handoff.json';dl.value.save_as(saved)
        check('exact reviewed download, round-trip flags/whitespace/repeats, stale & cancelled export no file',
            saved.read_bytes()==expected and downloads==['SkyPilot-今日事项.skypilot.json'])
        p.reload(wait_until='networkidle');expect(dc('items').locator('li')).to_have_count(0)
        p.evaluate('window.fixture.reads=0')
        dc('restore-file').set_input_files(str(saved))
        expect(dc('restore-meta')).to_contain_text('personal-handoff.json')
        dc('restore-read').evaluate('e=>e.click()')
        check('file selection and synthetic click do not read or restore',p.evaluate('fixture.reads')==0)
        read();expect(dc('restore-summary')).to_contain_text('其中 1 项已勾选')
        expect(dc('items').locator('li')).to_have_count(0);expect(dc('restore-confirm')).to_have_text('确认恢复到空清单')
        check('preview displays exactly the four items and completion markers, markup not interpreted',
            dc('restore-items').locator('li').all_text_contents()==[('[x] ' if x['checked'] else '[ ] ')+x['text'] for x in rows]
            and dc('restore-items').locator('img,a').count()==0)
        dc('restore-confirm').evaluate('e=>e.click()');expect(dc('items').locator('li')).to_have_count(0)
        dc('restore-confirm').click();assert rowtexts()==[x['text'] for x in rows]
        flags=dc('items').locator('input[type=checkbox]').evaluate_all('xs=>xs.map(e=>e.checked)')
        check('explicit confirmation restores 4 exact rows and only the saved checked flag',flags==[True,False,False,False])
        # Existing board stays present through selection/preview and cancelled replacement.
        other=canonical([dict(text='替换版',checked=False)])
        select(other);read();expect(dc('restore-confirm')).to_have_text('确认以备份替换现有 4 项')
        assert rowtexts()==[x['text'] for x in rows]
        dc('restore-cancel').click();expect(dc('restore-panel')).to_be_hidden();assert len(rowtexts())==4
        select(other);read();dc('check-1').uncheck()
        expect(dc('restore-panel')).to_be_hidden();assert len(rowtexts())==4
        select(other);read();dc('restore-confirm').click();assert rowtexts()==['替换版']
        check('occupied list requires explicit replacement; cancelled and stale review preserve old board')
        dc('input').fill('未提交输入')
        before=p.evaluate('fixture.reads');select();expect(dc('restore-read')).to_be_disabled()
        dc('restore-read').evaluate('e=>e.click()')
        check('pending addition blocks reader without losing typed draft',p.evaluate('fixture.reads')==before and dc('input').input_value()=='未提交输入')
        dc('input').fill('')
        edit=dc('items').locator('button').first
        edit.click();dc('edit-input').fill('未保存的编辑')
        select();expect(dc('restore-read')).to_be_disabled()
        expect(dc('edit-input')).to_have_value('未保存的编辑');dc('edit-cancel').click()
        dc('restore-cancel').click() if dc('restore-cancel').is_enabled() else None
        # Invalid snapshots are all-or-nothing.
        defects=[(b'\xff\xfe\x00','broken.json','不是有效的 UTF-8'),
                 (b'{"format":"skypilot-checklist","version":2,"items":[]}','broken.json','不是受支持'),
                 (expected.replace(b'"version": 1',b'"version": 9,\n  "version": 1'),'dupe.json','不明确的字段'),
                 (expected,b'wrong.txt'.decode(),'没有读取文件'),
                 (b'x'*65537,'oversize.json','没有读取文件')]
        for data,name,reason in defects:
            select(data,name)
            if dc('restore-read').is_enabled():dc('restore-read').click()
            expect(dc('status')).to_contain_text(reason);expect(dc('restore-panel')).to_be_hidden()
            assert rowtexts()==['替换版']
        check('invalid encoding/version/duplicate key/extension/size fail closed preserving board')
        select();dc('restore-file').dispatch_event('cancel');expect(dc('restore-read')).to_be_disabled()
        delayed();dc('restore-cancel').click();release();expect(dc('restore-panel')).to_be_hidden();assert rowtexts()==['替换版']
        check('cancelled file picker and late reader completion cannot stage a preview')
        delayed();dc('input').fill('读取时开始写新事项');release()
        expect(dc('restore-panel')).to_be_hidden();expect(dc('input')).to_have_value('读取时开始写新事项')
        dc('input').fill('')
        check('late result after input change invalidated')
        delayed();p.locator('#stop').click();release()
        expect(dc('items').locator('li')).to_have_count(0);expect(dc('restore-panel')).to_be_hidden()
        check('global Stop cancels in-flight reader, cleans pending state, saved file unaffected',saved.read_bytes()==expected)
        check('no external requests, inference, secret settings or storage writes',not foreign and not errors and check_no_storage()
              and not(set(posts)&{'/api/ai/suggest','/api/ai/vision','/api/ai/transcribe','/api/ai/configure','/api/ai/disconnect','/api/docx/read','/api/pptx/read'}))
        out=dict(browser=b.version,passed=len(checks),checks=checks,modelRequests=0,externalRequests=0,pageErrors=0,downloads=downloads)
        ctx.close();b.close();return out

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('command',nargs='+')
    print(json.dumps(run(ap.parse_args().command),ensure_ascii=False,indent=2))
