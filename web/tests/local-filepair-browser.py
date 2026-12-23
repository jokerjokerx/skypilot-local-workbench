"""Verify two previewed synthetic files can be explicitly handed off without re-reads or overwrites."""
import argparse, hashlib,json,re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit,urlunsplit
from playwright.sync_api import sync_playwright,expect

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('url');parser.add_argument('chromium',type=Path);a=parser.parse_args()
    u=urlsplit(a.url);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and u.path in ('','/') and not(u.username or u.password or u.query)
    base=urlunsplit((u.scheme,u.netloc,'/','',''))
    with TemporaryDirectory(prefix='skypilot-pair-fixture-') as d,sync_playwright() as pw:
        lab=Path(d)
        fixtures={'初稿.txt':'第一段\n截止周三\n','改稿.txt':'第一段\r\n截止周五\r\n','第三稿.txt':'第三份内容','空.txt':'','超限.txt':'x'*50001,'截断.txt':'x'*65537}
        for n,s in fixtures.items():(lab/n).write_bytes(s.encode())
        digests={n:hashlib.sha256((lab/n).read_bytes()).hexdigest() for n in fixtures}
        b=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            p=b.new_page(locale='zh-CN',viewport={'width':430,'height':820});calls=[];external=[];errors=[]
            p.add_init_script("""window.pairReads=0;for(const m of ['readAsArrayBuffer','readAsDataURL']){const fn=FileReader.prototype[m];FileReader.prototype[m]=function(...args){++pairReads;return fn.apply(this,args)}}""")
            def route(r):
                if not r.request.url.startswith(base):external.append(r.request.url);r.abort()
                else:
                    if r.request.method!='GET':calls.append(r.request.url.removeprefix(base))
                    r.continue_()
            p.route('**/*',route);p.on('pageerror',lambda e:errors.append(str(e)));p.goto(base+'#local-files')
            f=p.locator('#local-files');text=p.locator('#local-text')
            fk=lambda k:f.locator('[data-local-'+k+']');t=lambda k:text.locator('#local-text-'+k)
            read_count=lambda:p.evaluate('pairReads');status=fk('handoff-status');receipt=p.locator('[data-receipt-rows] li')
            def pick(name):
                row=fk('results').get_by_role('button',name=re.compile(re.escape(name)));row.click()
                expect(fk('title')).to_have_text(re.compile(re.escape(name)))
            with p.expect_file_chooser() as choose:fk('pick-list').click()
            choose.value.set_files([lab/n for n in fixtures])
            expect(fk('status')).to_contain_text('6 / 6')
            assert read_count()==0
            pick('初稿.txt');expect(fk('send')).to_be_enabled();expect(fk('send-b')).to_be_visible()
            assert read_count()==1
            fk('send-b').press('Enter');expect(status).to_contain_text('比较方式');expect(t('a')).to_have_value('')
            fk('send').press('Enter');expect(t('a')).to_be_focused();expect(t('a')).to_have_value(fixtures['初稿.txt'])
            expect(t('mode')).to_have_value('unique');t('run').press('Enter');prior=t('output').input_value()
            pick('改稿.txt');expect(fk('send-b')).to_be_enabled()
            fk('send-b').press('Enter')
            expect(status).to_contain_text('比较方式');expect(t('mode')).to_have_value('unique');expect(t('output')).to_have_value(prior);expect(t('b')).to_have_value('')
            assert read_count()==2
            t('mode').select_option('ordered');expect(t('result')).to_be_hidden()
            # Synthetic JS click is not user activation. Actual keyboard action is.
            fk('send-b').evaluate('b=>b.click()')
            expect(t('b')).to_have_value('')
            fk('send-b').press('Enter');expect(t('b')).to_be_focused()
            expect(t('a')).to_have_value(fixtures['初稿.txt']);expect(t('b')).to_have_value('第一段\n截止周五\n')
            expect(t('mode')).to_have_value('ordered');expect(t('result')).to_be_hidden()
            expect(t('status')).to_contain_text('CRLF');expect(status).to_contain_text('对照 B')
            assert read_count()==2
            t('run').press('Enter')
            expect(t('output')).to_have_value(re.compile(r'− A2 "截止周三"\n\+ B2 "截止周五"'))
            old=t('output').input_value();oldstate=t('status').inner_text()
            pick('第三稿.txt');expect(fk('send-b')).to_be_enabled();before_count=receipt.count()
            fk('send-b').press('Enter');expect(status).to_contain_text('未覆盖')
            expect(t('output')).to_have_value(old);expect(t('status')).to_have_text(oldstate)
            expect(t('b')).to_have_value('第一段\n截止周五\n');assert read_count()==3 and receipt.count()==before_count
            fk('send').press('Enter');expect(status).to_contain_text('未覆盖');expect(t('a')).to_have_value(fixtures['初稿.txt'])
            t('mode').select_option('count');expect(t('b')).to_be_hidden();fk('send-b').press('Enter')
            expect(status).to_contain_text('比较方式');t('mode').select_option('compare');expect(t('b')).to_have_value('第一段\n截止周五\n')
            for name in ('空.txt','超限.txt','截断.txt'):
                pick(name)
                expect(fk('info')).to_contain_text(re.compile('UTF-8|仅显示前 64 KiB'))
                expect(fk('send')).to_be_hidden();expect(fk('send-b')).to_be_hidden()
            assert read_count()==6 and not calls and not external
            t('clear').press('Enter');expect(t('a')).to_have_value('');expect(t('b')).to_have_value('')
            pick('改稿.txt');expect(fk('send-b')).to_be_enabled();fk('send-b').press('Enter')
            expect(status).to_contain_text('原文 A');expect(t('b')).to_have_value('')
            t('a').fill('原文手动输入');fk('send-b').press('Enter');expect(t('b')).to_have_value('第一段\n截止周五\n')
            p.locator('#stop').click();expect(p.locator('#status')).to_contain_text('已停止')
            expect(t('a')).to_have_value('');expect(t('b')).to_have_value('');expect(t('result')).to_be_hidden();expect(fk('send-b')).to_be_hidden();expect(receipt).to_have_count(0)
            assert read_count()==7 and calls==['api/stop'] and not external and not errors
            assert digests=={n:hashlib.sha256((lab/n).read_bytes()).hexdigest() for n in fixtures}
            print(json.dumps({'chromium':b.version,'fixtures':6,'explicitPreviews':7,'fileReads':7,'handoffRereads':0,'checks':['A legacy no overwrite','B requires explicit compare and nonempty A','stale result preserved on refusal','manual diff only','focus B, CRLF disclosed','hidden/occupied B not overwritten','oversize, empty and truncated unavailable','Stop clears A/B and receipts','unchanged fixture bytes; only Stop posts']},ensure_ascii=False))
        finally:b.close()
if __name__=='__main__':main()
