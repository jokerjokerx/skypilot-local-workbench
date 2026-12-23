"""Packaged UI and compatibility API: filter full immutable stock results, not just this visible page."""
import argparse,re,select,subprocess,hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import Workbook
from playwright.sync_api import sync_playwright,expect
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('launcher',type=Path);ap.add_argument('chromium',type=Path)
ap.add_argument('--expected-version',required=True);a=ap.parse_args()
def notebooks(d,case):
    paths=[]
    for side in ('before','after'):
        w=Workbook();s=w.active;s.title='盘点'
        s.append(['仓库','商品','单位','数量'])
        if case=='two':
            rows=[(f'物料{i:03d}',None if side=='after' and i==61 else 12 if side=='after' and i==62 else 10) for i in range(1,63)]
        elif case=='thirtyone':
            rows=[(f'物料{i:03d}',None if side=='after' and i==59 else 12 if side=='after' and 31<=i<=58 else 10) for i in range(1,61)]
            rows.append((('只在早表' if side=='before' else '只在晚表'),5))
        else:rows=[('稳定项',7)]
        for name,num in rows:s.append(['合成仓',name,'箱',num])
        path=d/f'{case}-{side}.xlsx';w.save(path);w.close();paths.append(path)
    return paths
def main():
 with TemporaryDirectory(prefix='sky-filter-paging-') as td:
    d=Path(td);home=d/'home';home.mkdir();cases=['two','thirtyone','none'];files={case:notebooks(d,case) for case in cases}
    digests={f:hashlib.sha256(f.read_bytes()).digest() for pair in files.values() for f in pair}
    service=subprocess.Popen([str(a.launcher.resolve(strict=True)),'--open-task','compare'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env={'HOME':str(home),'PATH':'/bin:/usr/bin','LANG':'C.UTF-8'})
    try:
        assert select.select([service.stdout],[],[],12)[0];url=service.stdout.readline().strip();base=url.partition('#')[0];assert re.fullmatch(r'http://127\.0\.0\.1:\d+/',base)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=['--no-proxy-server','--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            try:
                for case in cases:
                    p=browser.new_page(locale='zh-CN',viewport={'width':375,'height':812});outside=[];errors=[];downloads=[];events=[]
                    def guard(r):
                        if r.request.url.startswith(base):r.continue_()
                        else:outside.append(r.request.url);r.abort()
                    p.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda x:downloads.append(x.suggested_filename))
                    q=lambda k:p.locator('[data-compare-'+k+']')
                    # In race cases, delay delivery of one REAL successful fully received response.
                    p.add_init_script("""{
                    const raw=window.fetch.bind(window); window.timeline=[];window.holdPage=false;window.releasePage=null;
                    window.fetch=async(input,opts={})=>{
                      const isPage=input==='/api/compare/page',hold=isPage&&window.holdPage;
                      if(hold)window.holdPage=false;
                      const response=await raw(input,opts);
                      if(typeof input==='string'&&input.startsWith('/api/compare/')){
                        const route=input.split('/').pop();const data=await response.clone().json();
                        timeline.push({route,ok:response.ok,data:route==='begin'?{id:data.roundId}:['run','page'].includes(route)?{id:data.viewId,mode:data.mode,total:data.totalItems,visible:data.visibleItems}:{}});
                      }
                      if(hold){
                        const bytes=await response.arrayBuffer();
                        document.documentElement.dataset.qaComparePending='1';
                        await new Promise(ok=>window.releasePage=ok);window.releasePage=null;
                        // DOM-state locators work under the shipped CSP; schedule this
                        // marker after the old response has resumed in the microtask queue.
                        setTimeout(()=>delete document.documentElement.dataset.qaComparePending,0);
                        return new Response(bytes,{status:response.status,headers:response.headers});
                      }
                      return response;
                    }}""")
                    p.goto(url);assert f'id="running-version">{a.expected_version}</dd>' in p.request.get(base+'guide/status').text()
                    for side,path in zip(['before','after'],files[case]):
                        with p.expect_file_chooser() as fc:q(side).click()
                        fc.value.set_files(path)
                    q('read').click()
                    for side in ['before','after']:
                        s=q('sheet-'+side);s.locator('option',has_text='盘点').wait_for(state='attached');s.select_option('盘点')
                    q('run').click();expect(q('filter-summary')).to_contain_text('当前匹配')
                    toggle=q('differences');expect(toggle).not_to_be_checked();expect(q('page')).to_have_text('第 1 / '+('1' if case=='none' else '3')+' 页')
                    items=q('items').locator('tr')
                    if case=='two':
                        expect(q('filter-summary')).to_have_text('全部 62 项；当前匹配 62 项。本页列出 30 项。')
                        assert items.locator('td:nth-child(2)').all_inner_texts()==['未变化']*30
                    toggle.focus();toggle.press('Space');expect(toggle).to_be_checked();expect(toggle).to_be_focused()
                    if case=='two':
                        expect(q('filter-summary')).to_have_text('全部 62 项；当前匹配 2 项。本页列出 2 项。')
                        expect(items).to_have_count(2);assert '物料061' in items.nth(0).inner_text() and '物料062' in items.nth(1).inner_text()
                        assert '需复核' in items.nth(0).inner_text() and '数量变化' in items.nth(1).inner_text();expect(q('next')).to_be_disabled()
                        ids=p.evaluate("({roundId:timeline.find(x=>x.route==='begin').data.id,viewId:timeline.find(x=>x.route==='run').data.id})")
                        def api(**fields):
                            return p.evaluate("""async args=>{const r=await fetch('/api/compare/page',{method:'POST',headers:{'content-type':'application/json','X-SkyPilot-Session':document.querySelector('meta[name="skypilot-session"]').content},body:JSON.stringify(args)});return {status:r.status,json:await r.json()};}""",{**ids,**fields})
                        old=api(page=0);explicit=api(page=0,mode='all');assert old==explicit and old['status']==200 and old['json']['visibleItems']==62 and len(old['json']['items'])==30
                        for fields in [{'page':1,'mode':'differences'},{'page':0,'mode':None},{'page':0,'mode':'ALL'},{'page':0,'mode':False},{'page':0,'extra':'no'}]:assert api(**fields)['status']==400,fields
                        # Delay switching to all; undo while pending and drain the old successful response.
                        p.evaluate('window.holdPage=true');toggle.uncheck();expect(p.locator('html')).to_have_attribute('data-qa-compare-pending','1');toggle.check()
                        expect(q('filter-summary')).to_contain_text('当前匹配 2 项');p.evaluate('releasePage()');expect(p.locator('html[data-qa-compare-pending]')).to_have_count(0)
                        expect(q('filter-summary')).to_contain_text('当前匹配 2 项');expect(items).to_have_count(2)
                        # A delayed all-mode response arriving after global Stop must not restore rows.
                        p.evaluate('window.holdPage=true');toggle.uncheck();expect(p.locator('html')).to_have_attribute('data-qa-compare-pending','1');p.locator('#stop').click()
                        expect(q('view')).to_be_hidden();p.evaluate('releasePage()');expect(p.locator('html[data-qa-compare-pending]')).to_have_count(0);expect(q('items')).to_be_empty();expect(q('filter-summary')).to_be_empty();expect(toggle).not_to_be_checked()
                    elif case=='thirtyone':
                        expect(q('filter-summary')).to_have_text('全部 62 项；当前匹配 31 项。本页列出 30 项。');expect(q('page')).to_have_text('第 1 / 2 页')
                        names=items.locator('td:first-child').all_inner_texts();kinds=items.locator('td:nth-child(2)').all_inner_texts()
                        q('next').click();expect(q('page')).to_have_text('第 2 / 2 页');expect(q('filter-summary')).to_have_text('全部 62 项；当前匹配 31 项。本页列出 1 项。')
                        names+=items.locator('td:first-child').all_inner_texts();kinds+=items.locator('td:nth-child(2)').all_inner_texts()
                        assert len(names)==len(set(names))==31 and kinds.count('数量变化')==28 and kinds.count('新增')==1 and kinds.count('移除')==1 and sum('需复核' in k for k in kinds)==1,kinds
                        toggle.uncheck();expect(q('page')).to_have_text('第 1 / 3 页');expect(q('filter-summary')).to_contain_text('当前匹配 62 项')
                    else:
                        expect(q('filter-summary')).to_have_text('全部 1 项；当前匹配 0 项。本页列出 0 项。');expect(items).to_have_count(1);expect(items).to_contain_text('没有变化或需复核项')
                        expect(q('prev')).to_be_disabled();expect(q('next')).to_be_disabled();toggle.uncheck();expect(q('filter-summary')).to_contain_text('当前匹配 1 项');expect(items).to_contain_text('稳定项')
                    routes=p.evaluate('timeline.map(x=>x.route)')
                    assert all(routes.count(k)==1 for k in ['begin','import-before','import-after','run']) and not outside and not errors and not downloads,(routes,outside,errors,downloads)
                    print(f'PASS {case}: full immutable comparison retained; once each begin/import-before/import-after/run, explicit page calls={routes.count("page")}; outside/errors/downloads=0.');p.close()
                assert all(hashlib.sha256(f.read_bytes()).digest()==dig for f,dig in digests.items())
                print('PASS Chromium '+browser.version+': all 6 sources unchanged; compatibility strict-mode errors, 62→2, 31→30+1, 0, role/focus, undo and Stop against delayed successful responses.')
            finally:browser.close()
    finally:service.terminate();service.communicate(timeout=12);assert service.returncode==143
if __name__=='__main__':main()
