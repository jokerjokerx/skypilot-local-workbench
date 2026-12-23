"""Normal GUI comparisons, two generated Excel files with independent expected statuses and pagination."""
import argparse,hashlib,json,os,re,tempfile
from pathlib import Path
from openpyxl import Workbook
from playwright.sync_api import sync_playwright,expect,Error
ap=argparse.ArgumentParser();ap.add_argument('url');ap.add_argument('chrome',type=Path);args=ap.parse_args()
assert re.fullmatch(r'http://127\.0\.0\.1:\d{4,5}/?',args.url);base=args.url.rstrip('/')+'/'
with tempfile.TemporaryDirectory(prefix='sky-qa-filter-') as tmp:
    root=Path(tmp);h=root/'home';h.mkdir();files=[];labels={i:('未变化' if i<32 else '数量变化' if i<=58 else '移除' if i==59 else '新增' if i==60 else '需复核') for i in range(63)}
    for after in (False,True):
        w=Workbook();sheet=w.active;sheet.title='核对';sheet.append(['仓库','商品','单位','数量']);zero=w.create_sheet('相同');zero.append(['仓库','商品','单位','数量']);zero.append(['合成仓','两册一致','盒',4])
        for i in range(63):
            if i==59 and after or i==60 and not after:continue
            qty=(100+int(after and 32<=i<=58)) if i!=61 or after else '=1+2'
            sheet.append(['合成仓',f'样品-{i:03d}','盒',qty])
            if i==62 and not after:sheet.append(['合成仓',f'样品-{i:03d}','盒',3])
        f=root/f"synthetic-{int(after)}.xlsx";w.save(f);files.append(f)
    before=[hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=str(args.chrome),env={'HOME':str(h),'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','FONTCONFIG_FILE':os.environ['FONTCONFIG_FILE']},args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        ctx=b.new_context(viewport={'width':430,'height':780});off=[];errors=[];down=[];calls=[];page_ids=set();round_ids=set();reqmodes=[];pending=[];hold=[False]
        def guard(r):
            if not r.request.url.startswith(base):off.append(r.request.url);return r.abort()
            u=r.request.url.removeprefix(base)
            if r.request.method=='POST':
                calls.append(u)
                if u=='api/compare/page':
                    z=r.request.post_data_json;round_ids.add(z['roundId']);page_ids.add(z['viewId']);reqmodes.append((z['mode'],z['page']))
                    if hold[0]:
                        pending.append((r,r.fetch()));return
            r.continue_()
        ctx.route('**/*',guard);p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:down.append(d.suggested_filename));p.goto(base)
        panel=p.locator('#stock-compare')
        if not panel.evaluate('e=>e.open'):panel.locator(':scope > summary').press('Enter')
        q=lambda k:panel.locator('[data-compare-'+k+']')
        q('before').set_input_files(files[0]);q('after').set_input_files(files[1]);assert not calls;q('read').press('Enter')
        for k in ['sheet-before','sheet-after']:
            q(k).locator('option').filter(has_text='核对').wait_for(state='attached');q(k).select_option('核对')
        q('run').press('Enter');expect(q('filter-summary')).to_contain_text('全部 63 项；当前匹配 63 项。本页列出 30 项');expect(q('differences')).not_to_be_checked()
        summary=q('counts').inner_text();expected={'数量变化':27,'未变化':32,'新增':1,'移除':1,'需复核':2}
        assert all(f'{x} {v}' in summary for x,v in expected.items()),summary
        def extract():
            items=q('items').locator('tr');result={}
            for row in items.all():
                name=row.locator('td').first.locator('div').nth(1).text_content();k=int(name.split('-')[1]);kind=row.locator('td').nth(1).evaluate('e=>e.firstChild.textContent')
                assert k not in result and labels[k]==kind,(k,kind);result[k]=kind
            return result
        full=extract();q('next').press('Enter');expect(q('page')).to_contain_text('第 2 / 3 页');mid=extract();q('next').press('Enter');expect(q('page')).to_contain_text('第 3 / 3 页');last=extract()
        assert [len(full),len(mid),len(last)]==[30,30,3] and full|mid|last==labels
        q('differences').press('Space');expect(q('filter-summary')).to_contain_text('当前匹配 31 项。本页列出 30 项')
        expect(q('page')).to_contain_text('第 1 / 2 页');one=extract();q('next').press('Enter');expect(q('filter-summary')).to_contain_text('当前匹配 31 项。本页列出 1 项');two=extract()
        assert len(one)==30 and len(two)==1 and not one.keys()&two.keys() and one|two=={k:v for k,v in labels.items() if v!='未变化'} and q('counts').inner_text()==summary
        q('differences').press('Space');expect(q('page')).to_contain_text('第 1 / 3 页');assert extract()==full
        assert len(page_ids)==len(round_ids)==1 and calls.count('api/compare/run')==1 and calls.count('api/compare/import-before')==calls.count('api/compare/import-after')==1
        for k in ['sheet-before','sheet-after']:q(k).select_option('相同')
        expect(q('view')).to_be_hidden();expect(q('items').locator('tr')).to_have_count(0);q('run').press('Enter');expect(q('filter-summary')).to_contain_text('全部 1 项；当前匹配 1 项');expect(q('differences')).not_to_be_checked()
        q('differences').press('Space');expect(q('filter-summary')).to_contain_text('全部 1 项；当前匹配 0 项。本页列出 0 项');expect(q('prev')).to_be_disabled();expect(q('next')).to_be_disabled()
        zero=q('items').text_content();assert ('没有变化' in zero or '未变化' in zero or '全部相同' in zero) and '可查看全部' in zero,zero
        hold[0]=True;q('differences').press('Space')
        for _ in range(70):
            if pending:break
            p.wait_for_timeout(20)
        assert len(pending)==1 and pending[0][1].ok
        with p.expect_response(lambda r:r.url==base+'api/stop') as stop:p.locator('#stop').press('Enter')
        hold[0]=False;timing='fulfilled only after Stop'
        try:pending[0][0].fulfill(response=pending[0][1])
        except Error as ex:
            if not any(term in str(ex).lower() for term in ['already handled','canceled','cancelled','disposed','invalid interception']):raise
            timing='browser already canceled held response'
        p.wait_for_timeout(180)
        assert stop.value.ok;expect(q('view')).to_be_hidden();expect(q('items').locator('tr')).to_have_count(0);expect(q('filter-summary')).to_be_empty()
        assert not off and not errors and not down and before==[hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        print(json.dumps({'browser':b.version,'fullKeys':63,'fullPages':[30,30,3],'independentOutcomes':expected,'filteredKeys':31,'filteredPages':[30,1],'sameRoundIdAndSnapshotWithinFirstComparison':True,'noReimportOrRecomputationForFilter':True,'restoredAllToPageOne':True,'equalPair':zero,'emptyChangeCountVsNoInventoryDistinct':True,'stopCleared':True,'lateValidResponse':timing,'external':0,'downloads':0,'originalsUnchanged':True},ensure_ascii=False));b.close()
