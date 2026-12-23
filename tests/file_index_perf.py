"""Synthetic 5k selected-folder acceptance for bundled loopback SkyPilot; writes only to own temp directory."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
from statistics import median
from math import ceil
import json, os, sys

from playwright.sync_api import sync_playwright, expect
url=sys.argv[1].rstrip('/');u=urlsplit(url)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path
INSTRUMENT="""window.marks=[]; window.indexFrames=[]; window.arm=null; window.readCount=0;
for(const key of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']) {
 const original=FileReader.prototype[key];FileReader.prototype[key]=function() {window.readCount++;return original.apply(this,arguments);};
}
for(const type of ['click','change','input']){
  document.addEventListener(type,e=>{
    const a=window.arm;
    if(!a||a.type!==type||!e.target.closest('[data-local-'+a.sel+']'))return;
    window.arm=null;const start=performance.now();
    const mark={name:a.name,js:null,frame:null};
    document.addEventListener(type,()=>{mark.js=performance.now()-start;},{once:true});
    if(a.sel==='dir'){
      let last=start,count=0,maxGap=0,first=null;
      const pulse=()=>{
        const now=performance.now(); maxGap=Math.max(maxGap,now-last);last=now;
        count++; if(first===null) first=now-start;
        const status=document.querySelector('[data-local-status]').textContent;
        if(status.includes('匹配 5000 / 5000')) window.indexFrames.push({first,maxGap,count,total:now-start});
        else if (now-start<30000) requestAnimationFrame(pulse);
      };
      requestAnimationFrame(pulse);
    }
    requestAnimationFrame(()=>requestAnimationFrame(()=>{mark.frame=performance.now()-start;window.marks.push(mark);}));
  },{capture:true});
}"""
exts=('txt','jpg','mp4','csv','pdf','zip','md','heic','wav','xlsx')
with TemporaryDirectory(prefix='spy-synthetic-5k-') as t:
    f=Path(t)/'合作样例';f.mkdir();files=[]
    for part in range(50):(f/f'合成{part:02d}').mkdir()
    for i in range(5000):
        prefix=('验收标签' if i%8==0 else '项目文件')
        name=f'{prefix}-{i:04d}.{exts[i%len(exts)]}'
        p=f/f'合成{i%50:02d}'/name
        size=(0 if i%67==0 else 100*2**20+i if i%997==0 else 2**20+i*17 if i%37==0 else 1+((i*5783)%131072))
        tm=1720000000+(i*37%5000)*60  # injective
        with p.open('xb') as fh:fh.truncate(size)
        os.utime(p,(tm,tm)); files.append((name,size,tm))
    assert len(files)==5000
    total=sum(x[1] for x in files); medium=sum(2**20<=s<100*2**20 for _,s,_ in files); empty=sum(s==0 for _,s,_ in files)
    time_first=max(files,key=lambda x:x[2])[0];big_first=max(files,key=lambda x:x[1])[0]
    nquery=sum('验收标签' in t[0] for t in files)
    metrics=defaultdict(lambda:{'js':[],'frame':[]}); wall=[]; frames=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['SKYPILOT_CHROMIUM'],
          args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        print('chromium',browser.version, '5k files',total,'logical bytes, number in medium band',medium,'empty',empty,flush=True)
        for repeat in range(3):
            context=browser.new_context(viewport={'width':900,'height':750},locale='zh-CN',timezone_id='UTC')
            page=context.new_page();page.set_default_timeout(20000);calls=[];blocked=[];errors=[]
            def route(r):
                if not r.request.url.startswith(url+'/'):blocked.append(r.request.url);r.abort();return
                if r.request.method!='GET':calls.append((r.request.method,r.request.url[len(url):]))
                r.continue_()
            page.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
            page.add_init_script(INSTRUMENT);page.goto(url+'/#local-files',wait_until='networkidle')
            panel=page.locator('#local-files');q=lambda key:panel.locator('[data-local-'+key+']')
            def measure(name,sel,event,act):
                before=page.evaluate('window.marks.length')
                page.evaluate('(x)=>{window.arm=x;}',{'name':name,'sel':sel,'type':event})
                t0=monotonic();act()
                page.evaluate('''async n => {const start=performance.now();while(window.marks.length<=n){
                  if(performance.now()-start>12000) throw new Error('missing event measurement');
                  await new Promise(done=>requestAnimationFrame(done));} }''', before)
                m=page.evaluate('window.marks.at(-1)')
                assert m['name']==name and m['js'] is not None and m['frame']>=m['js']>=0,m
                for k in ('js','frame'):metrics[name][k].append(m[k])
                return monotonic()-t0
            with page.expect_file_chooser() as chooser:q('pick-dir').click()
            wall.append(measure('choose-5000','dir','change',lambda:chooser.value.set_files(f)))
            expect(q('status')).to_contain_text('匹配 5000 / 5000',timeout=30000)
            frame=page.evaluate('''async()=>{while(!window.indexFrames.length)await new Promise(done=>requestAnimationFrame(done));return window.indexFrames[0];}''')
            frames.append(frame)
            expect(q('overview-head')).to_contain_text(f'{total:,} 字节')
            expect(q('results').get_by_role('button')).to_have_count(50)
            expect(q('page')).to_have_text('1 / 100 页')
            for j in range(6):
                measure('sort-size','order','input',lambda:q('order').select_option('size'))
                expect(q('results').get_by_role('button').first).to_contain_text(big_first)
                measure('next-page-size','next','click',lambda:q('next').click())
                expect(q('page')).to_have_text('2 / 100 页')
                expect(q('overview-head')).to_contain_text(f'{total:,} 字节')
                measure('sort-recent','order','input',lambda:q('order').select_option('recent'))
                expect(q('results').get_by_role('button').first).to_contain_text(time_first)
                measure('filter-text','search','input',lambda:q('search').fill('验收标签'))
                expect(q('status')).to_contain_text(f'{nquery} / 5000')
                measure('clear-query','search','input',lambda:q('search').fill(''))
                expect(q('status')).to_contain_text('5000 / 5000')
                measure('filter-medium-size','size-band','input',lambda:q('size-band').select_option('medium'))
                expect(q('status')).to_contain_text(f'{medium} / 5000')
                measure('reset-criteria','reset-filters','click',lambda:q('reset-filters').click())
                expect(q('overview-head')).to_contain_text(f'{total:,} 字节')
            measure('show-overview','overview-toggle','click',lambda:q('overview-toggle').click())
            expect(q('overview-report')).to_be_visible()
            assert f'{total:,} 字节' in q('overview-report').input_value()
            q('size-band').select_option('zero');expect(q('status')).to_contain_text(f'{empty} / 5000')
            page.locator('#stop').click();expect(q('results').locator('li')).to_have_count(0)
            assert page.evaluate('window.readCount')==0 and not errors and not blocked and calls==[('POST','/api/stop')],(errors,blocked,calls)
            print('pass new browser context',repeat+1,'picker automation wall ms',round(wall[-1]*1000),flush=True)
            context.close()
        browser.close()
    def summary(xs):return {'samples':len(xs),'median_ms':round(median(xs),1),'p95_ms':round(sorted(xs)[ceil(.95*len(xs))-1],1),'max_ms':round(max(xs),1)}
    print('first complete selection rAF observations (ms except count)',json.dumps(frames),flush=True)
    for name,res in metrics.items():print(name, 'JS handlers',json.dumps(summary(res['js'])), 'after two rAF callbacks',json.dumps(summary(res['frame'])),flush=True)
    print('PASS exact 5000 selected entries, no file reads/nonlocal requests, fixed 50-row list, 100 pages, independent metric checks, clean stop in three browser contexts. No physical desktop/low-end devices measured.')
