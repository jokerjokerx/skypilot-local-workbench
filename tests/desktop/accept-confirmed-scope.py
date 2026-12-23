"""Check confirmation shows the same exact source file, worksheet and selected warehouse as export."""
import argparse,re,select,subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import Workbook,load_workbook
from playwright.sync_api import sync_playwright,expect
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('launcher',type=Path);ap.add_argument('chromium',type=Path);ap.add_argument('--expected-version',required=True);ap.add_argument('--baseline-collapses',action='store_true');a=ap.parse_args()
with TemporaryDirectory(prefix='sky-confirm-wh-') as td:
    d=Path(td);h=d/'home';h.mkdir();src=d/'合成  日表.xlsx';target=d/'checked.xlsx'
    w=Workbook();s=w.active;s.title='盘点  结果';s.append(['仓库','商品','单位','数量'])
    wh=['演示 仓','演示  仓']
    for i,k in enumerate(wh):s.append([k,['样品一','样品二'][i],'盒',i+1])
    w.save(src);w.close();original=src.read_bytes()
    srv=subprocess.Popen([str(a.launcher.resolve(strict=True)),'--open-task','inventory'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env={'HOME':str(h),'PATH':'/bin:/usr/bin','LANG':'C.UTF-8'})
    try:
        assert select.select([srv.stdout],[],[],12)[0];url=srv.stdout.readline().strip();base=url.partition('#')[0];assert re.fullmatch(r'http://127\.0\.0\.1:\d+/',base)
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            try:
                p=b.new_page(locale='zh-CN',viewport={'width':375,'height':820},accept_downloads=True);q=p.locator;outside=[];errors=[];done=[]
                def guard(r):
                    if not r.request.url.startswith(base):outside.append(r.request.url);r.abort()
                    else:r.continue_()
                p.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda x:done.append(x.suggested_filename))
                p.goto(url);assert f'id="running-version">{a.expected_version}</dd>' in p.request.get(base+'guide/status').text()
                with p.expect_file_chooser() as fc:q('#workbook').click()
                fc.value.set_files(src);q('#sheet option',has_text='盘点  结果').wait_for(state='attached');q('#sheet').select_option('盘点  结果')
                widths=[]
                for i,key in enumerate(wh):
                    q('#warehouse').fill(key);q('#run-preview').click();expect(q('#rows tr')).to_have_count(1);expect(q('#rows tr td').nth(2)).to_have_text(['样品一','样品二'][i])
                    assert q('#rows tr td').nth(1).inner_text()==key
                    q('#open-review').click();dlg=q('#review');expect(dlg).to_be_visible()
                    byname=dlg.locator('dt').evaluate_all("""ds=>Object.fromEntries(ds.map(dt=>{const dd=dt.nextElementSibling,r=document.createRange();r.selectNodeContents(dd);return [dt.textContent,{raw:dd.textContent,visible:dd.innerText,px:r.getBoundingClientRect().width,white:getComputedStyle(dd).whiteSpace,hasOverflow:dd.scrollWidth>dd.clientWidth+1}]}))""")
                    for label,raw in [('来源',src.name),('工作表','盘点  结果'),('仓库',key)]:
                        row=byname[label];assert row['raw']==raw and row['visible']==(re.sub(' +',' ',raw) if a.baseline_collapses else raw),row
                        assert row['white']==('normal' if a.baseline_collapses else 'pre-wrap') and not row['hasOverflow']
                    widths.append(byname['仓库']['px']);assert byname['匹配行']['visible']=='1' and not done
                    box=dlg.bounding_box();assert box['x']>=0 and box['x']+box['width']<=376
                    if i==0:
                        q('#close-review').press('Enter');expect(dlg).to_be_hidden();assert not done
                    else:
                        with p.expect_download() as dl:q('#confirm-export').press('Enter')
                        dl.value.save_as(target);assert dl.value.failure() is None
                if a.baseline_collapses:assert abs(widths[1]-widths[0])<0.1,widths
                else:assert widths[1]-widths[0]>1,widths
                w=load_workbook(target,read_only=True);actual=list(w.active.values);w.close()
                assert len(actual)==2 and actual[1][:5]==('演示  仓','样品二','盒',2,3) and src.read_bytes()==original and len(done)==1 and not outside and not errors
                print(('BASELINE REPRODUCED' if a.baseline_collapses else 'PASS')+f': Chromium {b.version} 375px; source and sheet names both carry 2 spaces; exact warehouses 1 vs 2 spaces in preview/confirmation. Rendered confirmation warehouse text widths {widths}px; cancelled first (+0 downloads), chose second (+1); workbook row exactly {actual[1][:5]!r}. No overflow/outside requests/page errors/source changes.')
            finally:b.close()
    finally:srv.terminate();srv.communicate(timeout=12);assert srv.returncode==143
