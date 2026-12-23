"""Synthetic real browser acceptance: one edited cell, unchanged CSV/TSV record count; user-requested TXT copy."""
import argparse, hashlib, os, re, select, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('launcher',type=Path);cli.add_argument('chromium',type=Path)
    cli.add_argument('--expected-version')
    args=cli.parse_args()
    launcher=args.launcher.resolve(strict=True);chrome=args.chromium.resolve(strict=True)
    expected='按顺序比较：B 较 A 新增 1 行、减少 1 行。\n− A3 "贴纸\\""\n+ B3 "标签\\""'
    with tempfile.TemporaryDirectory(prefix='sky-doc-record-lines-') as d:
        tmp=Path(d);home=tmp/'home';home.mkdir()
        srv=subprocess.Popen([str(launcher),'--open-task','files'],cwd=launcher.parent,
            env={'HOME':str(home),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'},
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            assert select.select([srv.stdout],[],[],12)[0]
            url=srv.stdout.readline().strip()
            assert re.fullmatch(r'http://127\.0\.0\.1:[1-9]\d{3,4}/#local-files',url),url
            base=url.split('#')[0]
            with sync_playwright() as pw:
                b=pw.chromium.launch(executable_path=str(chrome),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
                try:
                    for ext,delimiter in [('csv',','),('tsv','\t')]:
                        files=[]
                        before=[]
                        for i,note in enumerate(['贴纸','标签']):
                            path=tmp/(('初稿','改稿')[i]+'.'+ext)
                            raw=('商品'+delimiter+'备注\r\n茶包'+delimiter+'"上层\r\n'+note+'"\r\n').encode()
                            path.write_bytes(raw);files.append(path);before.append(raw)
                        p=b.new_page(viewport={'width':390,'height':820},locale='zh-CN',accept_downloads=True)
                        outside=[];writes=[];signals=[];errors=[]
                        def guard(r):
                            if not r.request.url.startswith(base):outside.append(r.request.url);r.abort();return
                            if r.request.method!='GET':writes.append(r.request.method)
                            r.continue_()
                        p.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
                        p.on('download',lambda d:signals.append(d.suggested_filename))
                        p.goto(url)
                        if args.expected_version:
                            assert f'id="running-version">{args.expected_version}</dd>' in p.request.get(base+'guide/status').text()
                        fp=p.locator('#local-files');tp=p.locator('#local-text')
                        f=lambda k:fp.locator('[data-local-'+k+']');t=lambda k:tp.locator('#local-text-'+k)
                        with p.expect_file_chooser() as fc:f('pick-list').click()
                        fc.value.set_files(files)
                        for i,path in enumerate(files):
                            f('results').get_by_role('button',name=re.compile(re.escape(path.name))).click()
                            expect(f('info')).to_contain_text('共 2 条记录，最宽 2 列')
                            expect(f('view').get_by_role('rowheader')).to_have_count(2)
                            expect(f('view').locator('caption')).to_contain_text('行数增减不代表商品或库存增减')
                            assert f('view').locator('tbody tr').nth(1).locator('td').nth(1).text_content().replace('\r\n','\n')=='上层\n'+('贴纸','标签')[i]
                            f('send' if i==0 else 'send-b').click()
                            expect(t('a' if i==0 else 'b')).to_have_value(before[i].decode().replace('\r\n','\n'))
                            if i==0:t('mode').select_option('ordered')
                        assert signals==[]
                        t('run').click();expect(t('output')).to_have_value(expected)
                        t('export').click();expect(t('export-confirm')).to_be_focused()
                        assert signals==[]
                        with p.expect_download() as dl:t('export-confirm').press('Enter')
                        report=tmp/('已核对-'+ext+'.txt')
                        dl.value.save_as(report);assert dl.value.failure() is None
                        assert report.read_bytes()==expected.encode()
                        with p.expect_file_chooser() as fc:f('pick-list').click()
                        fc.value.set_files(report)
                        f('results').get_by_role('button',name=re.compile(re.escape(report.name))).click()
                        expect(f('view').locator('pre')).to_have_text(expected,use_inner_text=False)
                        assert report.read_bytes()==expected.encode() and signals==['skypilot-text-result.txt']
                        assert [p.read_bytes() for p in files]==before
                        assert not (outside or writes or errors),(outside,writes,errors)
                        print(f'PASS {ext.upper()} Chromium {b.version}: 2 records per file (header + one item), quoted cell spans two source lines; +1/-1 at A3/B3, no business counting. User-confirmed {len(report.read_bytes())} B TXT downloads=1, re-opened independently and byte-equal. Original bytes unchanged [A={len(before[0])}, B={len(before[1])}], non-GET=0 external attempted=0 page errors=0.')
                        p.close()
                finally:b.close()
        finally:
            srv.terminate();srv.communicate(timeout=12);assert srv.returncode==143,srv.returncode

if __name__=='__main__':main()
