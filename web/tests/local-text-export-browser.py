"""Exact result-only downloads, stale/cancel guards and no extra access. Only loopback + synthetic files."""
import argparse,json,re
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
from playwright.sync_api import expect,sync_playwright

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('url');p.add_argument('chromium',type=Path);args=p.parse_args()
    u=urlsplit(args.url);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not(u.username or u.password or u.query) and u.path in ('','/')
    base=urlunsplit((u.scheme,u.netloc,'/','',''))
    with TemporaryDirectory(prefix='skypilot-export-fixture-') as tmp, sync_playwright() as pw:
        temp=Path(tmp)
        src=temp/'不应泄露到建议名-会议初稿.txt'; original='  建议：记录 👋🏽  \r\n\r\n  <img>按原文而非 HTML</img>  \r\n'.encode()
        src.write_bytes(original)
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        ctx=browser.new_context(accept_downloads=True,service_workers='block',locale='zh-CN')
        ctx.add_init_script("""window.probe={created:0,revoked:0,reads:0,clip:0};window.refuseBlob=false;
        for(const [obj,m,k] of [[URL,'createObjectURL','created'],[URL,'revokeObjectURL','revoked'],[FileReader.prototype,'readAsArrayBuffer','reads'],[FileReader.prototype,'readAsDataURL','reads']]){
          const orig=obj[m];obj[m]=function(...args){if(k==='created' && refuseBlob)throw Error('synthetic refusal');++probe[k];return orig.apply(this,args)}
        }
        if(navigator.clipboard)for(const m of ['read','write','readText','writeText'])Object.defineProperty(navigator.clipboard,m,{value:()=>{++probe.clip;throw Error('test fixture')}});
        """)
        page=ctx.new_page();downloads=[];external=[];calls=[];errors=[]
        page.on('download',lambda d:downloads.append(d));page.on('pageerror',lambda e:errors.append(str(e)))
        def route(r):
            if not r.request.url.startswith(base):external.append(r.request.url);r.abort()
            else:
                if r.request.method!='GET':calls.append(r.request.url.removeprefix(base))
                r.continue_()
        ctx.route('**/*',route)
        try:
            page.goto(base+'#local-files')
            f=lambda k:page.locator('[data-local-'+k+']')
            t=lambda k:page.locator('#local-text-'+k)
            page.set_default_timeout(3500)
            def check_download():
                shown=t('output').input_value();assert shown
                before=len(downloads);t('export').press('Enter')
                expect(t('export-confirm')).to_be_focused()
                assert len(downloads)==before
                with page.expect_download() as waiter:t('export-confirm').press('Enter')
                d=waiter.value;assert d.suggested_filename=='skypilot-text-result.txt' and d.failure() is None
                # Inspect the actual temporary browser download; app never chooses this path.
                body=d.path().read_bytes();assert body==shown.encode('utf-8')
                expect(t('export-status')).to_contain_text('已交给浏览器');expect(t('export-status')).to_contain_text('未核实')
                expect(t('export-confirm')).to_be_hidden();expect(t('export')).to_be_focused()
                expect(page.locator('[data-receipt-rows] li').first).to_contain_text('文本副本')
                return body
            expect(t('export')).to_have_count(1,timeout=1800)
            with page.expect_file_chooser() as chooser:f('pick-list').click()
            chooser.value.set_files([src]);f('results').get_by_role('button',name=re.compile('会议初稿')).click()
            f('send').press('Enter');expect(t('a')).to_be_focused();expect(t('export')).to_be_hidden()
            t('mode').select_option('tidy');t('run').evaluate('b=>b.click()');expect(t('export')).to_be_hidden()
            t('run').press('Enter')
            assert t('output').input_value()=='建议：记录 👋🏽\n<img>按原文而非 HTML</img>'
            # Preparing cannot be triggered by synthetic click and does not itself write or allocate.
            t('export').evaluate('b=>b.click()');expect(t('export-confirm')).to_be_hidden()
            t('export').press('Enter');expect(t('export-confirm')).to_be_visible()
            t('export-confirm').evaluate('b=>b.click()');assert page.evaluate('probe.created')==0
            t('export-cancel').press('Enter');expect(t('export-confirm')).to_be_hidden();expect(t('export')).to_be_focused()
            assert not downloads and page.evaluate('probe.created')==0
            texts=[check_download()]
            t('export').press('Enter');t('a').fill('模拟修改');expect(t('export')).to_be_hidden();expect(t('export-confirm')).to_be_hidden();expect(t('export-status')).to_be_empty()
            t('run').press('Enter');t('export').press('Enter');t('mode').select_option('jsonformat');expect(t('export')).to_be_hidden()
            t('run').press('Enter');expect(t('export')).to_be_hidden();expect(t('status')).to_contain_text('不是有效 JSON')
            t('a').fill('{"0":123456789012345678901,"0":"🪄","esc":"\\u4e2d"}');t('run').press('Enter')
            assert '"0": 123456789012345678901' in t('output').input_value() and '"0": "🪄"' in t('output').input_value()
            texts.append(check_download())
            t('mode').select_option('ordered');t('b').fill('对照水印');t('run').press('Enter');texts.append(check_download());t('export').press('Enter')
            t('b').fill('对照稿仍在');expect(t('export-confirm')).to_be_hidden();t('mode').select_option('tidy')
            t('a').fill('  \n\t');t('run').press('Enter');expect(t('result')).to_be_visible();expect(t('export')).to_be_hidden()
            t('mode').select_option('ordered');expect(t('b')).to_have_value('对照稿仍在')
            t('run').press('Enter');t('export').press('Enter')
            page.locator('#local-text > summary').click();expect(t('a')).to_have_value('');expect(t('b')).to_have_value('')
            page.locator('#local-text > summary').click();expect(t('export-confirm')).to_be_hidden()
            t('mode').select_option('unique')
            # An explicit rerun also replaces a pending confirmation even with identical input.
            t('a').fill('合成结果');t('run').press('Enter');t('export').press('Enter');t('run').press('Enter')
            expect(t('export-confirm')).to_be_hidden();expect(t('export')).to_be_enabled()
            t('export').press('Enter');page.evaluate('window.refuseBlob=true');t('export-confirm').press('Enter')
            expect(t('export-status')).to_contain_text('未能');assert len(downloads)==3;expect(page.locator('[data-receipt-rows] li').first).to_contain_text('文本处理')
            page.evaluate('window.refuseBlob=false')
            # An orphan surrogate has no lossless UTF-8 encoding; do not silently replace it or report a download.
            t('a').evaluate("e=>{e.value='test'+String.fromCharCode(0xD800);e.dispatchEvent(new Event('input',{bubbles:true}))}")
            t('run').press('Enter');t('export').press('Enter');t('export-confirm').press('Enter')
            expect(t('export-status')).to_contain_text('未下载');assert len(downloads)==3;expect(page.locator('[data-receipt-rows] li').first).to_contain_text('文本处理')
            t('export').press('Enter');t('clear').press('Enter');expect(t('export-confirm')).to_be_hidden();expect(t('a')).to_have_value('')
            t('a').fill('stop before sending');t('run').press('Enter');t('export').press('Enter')
            page.locator('#stop').click();expect(page.locator('#status')).to_contain_text('已停止');expect(t('export-confirm')).to_be_hidden()
            expect(t('a')).to_have_value('');expect(t('b')).to_have_value('')
            assert [len(downloads),len(texts)]==[3,3] and calls==['api/stop'] and not external and not errors
            page.wait_for_function('probe.revoked===3')
            assert page.evaluate('probe')=={'created':3,'revoked':3,'reads':1,'clip':0} and src.read_bytes()==original
            print(json.dumps({'chromium':browser.version,'sourceFixtureReads':1,'clipboardCalls':0,'actualDownloads':len(texts),'exactUtf8Bytes':[len(x) for x in texts],'fixedNames':True,'createdAndReleasedObjectURLs':3,'tested':['prepare and trusted confirmation only','cancel and synthetic clicks create no blob','edits to A/B, mode switch, errors, empty output, rerun, clear, fold and Stop invalidate','simulated Blob failure and unencodable text have no false receipt','original bytes unchanged','B retained across modes','only Stop POST']},ensure_ascii=False))
        finally:ctx.close();browser.close()
if __name__=='__main__':main()
