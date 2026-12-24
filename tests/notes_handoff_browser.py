"""Real Chromium + compiled loopback service; synthetic personal notes only, no provider.
Usage: SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/notes_handoff_browser.py /absolute/path/to/SkyPilot.LinuxDesk
"""
import argparse, json, os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from ai_acceptance import running

def run(cmd):
    checks=[];posts=[];external=[];errors=[];events=[]
    def check(name,truth=True):
        assert truth,name
        checks.append(name)
    with running(cmd,{}) as server,sync_playwright() as pw:
        b=pw.chromium.launch(headless=True,executable_path=os.environ.get('SKYPILOT_CHROMIUM') or None,
            args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
        ctx=b.new_context(service_workers='block',locale='zh-CN',viewport={'width':1080,'height':760})
        base=server.url.rstrip('/')+'/'
        def gate(r):
            if not r.request.url.startswith(base):
                external.append(r.request.url);r.abort();return
            if r.request.method=='POST':posts.append(urlsplit(r.request.url).path)
            r.continue_()
        ctx.route('**/*',gate)
        p=ctx.new_page();p.set_default_timeout(4500)
        p.on('pageerror',lambda e:errors.append(str(e)))
        # Record read operations and sent handoffs for negative assertions; do not mock the reader.
        p.add_init_script("""
          window.readNotes=0; const orig=FileReader.prototype.readAsArrayBuffer;
          FileReader.prototype.readAsArrayBuffer=function(...args){window.readNotes++;return orig.apply(this,args)};
          window.clipHandoffs=[];
          document.addEventListener('skypilot:ai-draft',e=>window.clipHandoffs.push(e.detail));
        """)
        p.goto(base,wait_until='networkidle')
        cd=lambda k:p.locator('#cd-'+k)
        def pick(name,data):
            cd('file').set_input_files(dict(name=name,mimeType='application/octet-stream',buffer=data))
        def load(name,data):
            pick(name,data);cd('extract').click();expect(cd('body')).to_be_visible()
        def stage(a,b):
            if not cd('line-panel').evaluate('e=>e.open'):cd('line-panel').locator('summary').click()
            cd('line-start').fill(str(a));cd('line-end').fill(str(b))
            cd('stage-lines').click();expect(cd('excerpt')).to_be_visible()
        def keep(a,b):
            stage(a,b);cd('clip-add').click();expect(cd('clips')).to_be_visible()
        p.locator('[data-core-example=notes]').click()
        expect(p.locator('#core-plan')).to_be_visible()
        check('home example offers an existing local tool without opening any note',p.evaluate('readNotes')==0)
        p.locator('#core-document-wrap > summary').click()
        n1='周五十点带上蓝色笔记本。';n2='投影机由小林归还。';n3='Call π 🌱'
        body1='# 私人上文\r\n'+n1+'\r# 私人末行';fname='DO-NOT-INCLUDE.md'
        pick(fname,b'\xef\xbb\xbf'+body1.encode())
        cd('extract').evaluate('e=>e.click()')
        check('selection and synthetic click alone do not read or submit any file',p.evaluate('readNotes')==0)
        cd('extract').click();expect(cd('body')).to_have_value(body1.replace('\r\n','\n').replace('\r','\n'));keep(2,2)
        expect(cd('clip-list')).to_contain_text(n1);check('BOM/CRLF personal note yields only reviewed line')
        # A cancelled picker, invalid decoded bytes or an overlarge file must not lose a deliberately kept clip.
        cd('file').dispatch_event('cancel');expect(cd('body')).to_have_value('');expect(cd('clip-list')).to_contain_text(n1)
        picks=[('x.txt',b'\xc0\xaf','不是有效的 UTF-8'),('x.txt',b'a\x00b','控制字符'),('x.md',b'x'*30001,'超过 30,000')]
        for name,data,message in picks:
            pick(name,data);cd('extract').click();expect(cd('state')).to_contain_text(message);expect(cd('body')).to_have_value('')
        n=p.evaluate('readNotes');pick('too-big.md',b'x'*(128*1024+1));expect(cd('extract')).to_be_disabled()
        check('cancel, invalid UTF-8, binary, length and pre-read size rejection preserve kept excerpt',p.evaluate('readNotes')==n and cd('clip-list').inner_text().strip().startswith(n1))
        html='<img src="https://example.invalid/UNSELECTED"> [skip](https://example.invalid/other)'
        load('second.TXT',(html+'\n'+n2+'\nNEVER_INCLUDE').encode());keep(2,2)
        check('Markdown/HTML literal not rendered or followed and two source files joined',cd('result').locator('img,a').count()==0 and not external)
        cd('clips-preview').click();expect(cd('clips-exact')).to_have_text('【摘录 1】\n'+n1+'\n\n【摘录 2】\n'+n2)
        load('third.markdown',('局部说明\n'+n3).encode());keep(2,2)
        expect(cd('clips-review')).to_be_hidden()
        stage(1,1);expect(cd('clip-add')).to_be_disabled()
        check('third addition invalidates prior review and fourth addition is disabled')
        cd('clips-preview').click();expected='【摘录 1】\n'+n1+'\n\n【摘录 2】\n'+n2+'\n\n【摘录 3】\n'+n3
        expect(cd('clips-exact')).to_have_text(expected)
        cd('clips-handoff').evaluate('e=>e.click()')
        expect(p.locator('#ai-source')).to_have_value('')
        p.locator('#ai-task').fill('Existing task');cd('clips-handoff').click()
        expect(p.locator('#ai-task')).to_have_value('Existing task');expect(p.locator('#ai-source')).to_have_value('')
        expect(cd('clips-state')).to_contain_text('未写入')
        check('untrusted button and occupied draft rejected, three kept excerpts still available',p.evaluate('clipHandoffs')==[])
        p.locator('#ai-task').fill('');cd('clips-handoff').click();expect(p.locator('#ai-source')).to_have_value(expected)
        expect(cd('clips')).to_be_hidden();events=p.evaluate('clipHandoffs')
        check('real trusted UI confirms exact three-clip composite and sends no filename or other paragraphs',
          events==[{'origin':'localDocument','text':expected}] and not any(s in expected for s in (fname,html,'NEVER_INCLUDE')))
        load('next.txt',b'A\nB');keep(1,1);keep(2,2);cd('clips-preview').click();cd('clip-remove-1').click()
        expect(cd('clips-review')).to_be_hidden();expect(cd('clip-list')).to_contain_text('B')
        check('deletion invalidates old final text and reindexes surviving entries',cd('clip-list').locator('li').count()==1)
        p.locator('#core-document-wrap > summary').click();p.locator('#core-document-wrap > summary').click()
        expect(cd('clips')).to_be_hidden();expect(cd('body')).to_have_value('');expect(p.locator('#ai-source')).to_have_value(expected)
        check('closing panel clears clips/current note, not previously handed-off AI draft')
        load('stop.txt',b'last');keep(1,1)
        p.locator('#stop').click();expect(cd('clips')).to_be_hidden();expect(p.locator('#ai-source')).to_have_value('')
        check('global stop clears both pending basket and previously handed-off AI draft')
        check('no document read API, model inference or foreign origin reached',
            not external and not(set(posts)&{'/api/docx/read','/api/pptx/read','/api/ai/suggest','/api/ai/vision','/api/ai/transcribe'}))
        check('no browser page errors',not errors)
        result={'browser':b.version,'verified':checks,'passed':len(checks),'origin':'actual compiled loopback service','modelRequests':0,'externalRequests':0,'localDocumentApiRequests':0}
        ctx.close();b.close()
        return result
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',nargs='+')
    print(json.dumps(run(parser.parse_args().command),ensure_ascii=False,indent=2))
