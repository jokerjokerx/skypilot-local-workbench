"""Real chooser → exact identifiers → confirmed XLSX → reopen; original notes are not current diagnoses."""
import argparse,hashlib,os,re,select,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import Workbook,load_workbook
from playwright.sync_api import sync_playwright,expect
cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('launcher',type=Path);cli.add_argument('chromium',type=Path);cli.add_argument('--expected-version',required=True);cli.add_argument('--old-display',action='store_true');a=cli.parse_args()
with TemporaryDirectory(prefix='sky-stock-id-qa-') as td:
    d=Path(td);home=d/'home';home.mkdir();src=d/'合成六行.xlsx';copy=d/'已核对副本.xlsx'
    rows=[['仓库','商品','单位','数量'],['合成  仓','A B','纸 袋',10],['合成  仓','A  B','纸  袋',20],['合成 仓','不选','桶',1],['合成  仓','估算','箱','=1+2'],['合成  仓','待录','箱',None],['合成  仓','误录','箱','非数']]
    w=Workbook();s=w.active;s.title='合成库存'
    for row in rows:s.append(row)
    w.save(src);w.close();before=src.read_bytes()
    app=subprocess.Popen([str(a.launcher.resolve(strict=True)),'--open-task','inventory'],env={'HOME':str(home),'LANG':'C.UTF-8','PATH':'/bin:/usr/bin'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        assert select.select([app.stdout],[],[],12)[0];url=app.stdout.readline().strip();base=url.partition('#')[0]
        assert re.fullmatch(r'http://127\.0\.0\.1:\d+/',base)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=['--no-proxy-server','--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            try:
                p=browser.new_page(locale='zh-CN',viewport={'width':375,'height':820},accept_downloads=True);q=p.locator;outside=[];errors=[];downloads=[]
                def guard(r):
                    if not r.request.url.startswith(base):outside.append(r.request.url);r.abort()
                    else:r.continue_()
                p.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda f:downloads.append(f.suggested_filename))
                p.goto(url);assert f'id="running-version">{a.expected_version}</dd>' in p.request.get(base+'guide/status').text()
                def preview(path, sheet):
                    with p.expect_file_chooser() as fc:q('#workbook').click()
                    fc.value.set_files(path);q('#sheet option',has_text=sheet).wait_for(state='attached');q('#sheet').select_option(sheet);q('#warehouse').fill('合成  仓');q('#run-preview').click()
                    expect(q('#preview-scope')).to_contain_text(sheet);expect(q('#rows tr')).to_have_count(5);expect(q('#unknown-count')).to_have_text('3')
                def capture():
                    return q('#rows tr').evaluate_all("rr=>rr.map(r=>[...r.children].map(c=>[c.textContent,c.innerText]))")
                preview(src,'合成库存');first=capture()
                for i in [0,1]:
                    assert [first[i][j][0] for j in [1,2,3]]==rows[i+1][:3]
                if a.old_display:
                    assert [first[i][2][1] for i in [0,1]]==['A B','A B'] and [first[i][3][1] for i in [0,1]]==['纸 袋','纸 袋']
                    assert first[1][1][1]=='合成 仓' and q('#current-source-note').count()==0
                else:
                    assert [first[i][2][1] for i in [0,1]]==['A B','A  B'] and [first[i][3][1] for i in [0,1]]==['纸 袋','纸  袋']
                    assert first[1][1][1]=='合成  仓' and '合成  仓' in q('#preview-scope').inner_text()
                    badges=q('#units li').all_inner_texts();assert '纸 袋：10' in badges and '纸  袋：20' in badges,badges
                    note=q('#current-source-note');expect(note).to_be_visible();expect(q('#rows').locator('..')).to_have_accessible_description(note.inner_text())
                    assert q('#rows').locator('..').get_attribute('aria-describedby')=='current-source-note'
                a_notes=[r[5][1] for r in first[2:]];assert a_notes==['公式未计算（缓存未采信）','数量缺失','无法确定数量']
                q('#open-review').click();expect(q('#confirm-export')).to_be_visible();assert not downloads
                with p.expect_download() as dl:q('#confirm-export').press('Enter')
                dl.value.save_as(copy);assert dl.value.failure() is None
                w=load_workbook(copy,read_only=True,data_only=False);exported=list(w.active.values);w.close()
                assert [r[4] for r in exported[3:]]==[5,6,7] and [r[5] for r in exported[3:]]==a_notes and exported[1][1:4]==('A B','纸 袋',10) and exported[2][1:4]==('A  B','纸  袋',20)
                preview(copy,'筛选结果');re=capture();assert [v[0][1] for v in re[2:]]==['4','5','6'] and [v[5][1] for v in re[2:]]==['数量缺失']*3
                if not a.old_display:expect(q('#current-source-note')).to_be_visible()
                assert src.read_bytes()==before and len(downloads)==1 and not outside and not errors
                print(('BASELINE DUPLICATES REPRODUCED' if a.old_display else 'PASS PRESENTATION')+f': Chromium {browser.version}. 5 selected/6 original, 3 unknown; raw/displayed product pairs: {[(r[2][0],r[2][1]) for r in first[:2]]}; filenames never uploaded outside loopback. Original row 5/6/7 and reasons preserved in downloaded workbook; reimport remains correctly attached to current rows 4/5/6, no revival of historical diagnoses. Current-file note visible+accessible={not a.old_display}; once confirmed, 1 download independently opened; source unchanged.')
            finally:browser.close()
    finally:app.terminate();app.communicate(timeout=12);assert app.returncode==143
