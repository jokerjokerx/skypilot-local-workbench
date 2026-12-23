"""Real selected-folder indexing boundaries and cancellation. All fixtures synthetic.
Run a loopback SkyPilot build; supply its URL and set SKYPILOT_CHROMIUM.
Timing-race tests also explicitly gate one scheduler continuation to reproduce late completions.
"""
import asyncio, os, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.async_api import async_playwright, expect
url=sys.argv[1].rstrip('/');u=urlsplit(url)
assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path
async def run():
  with TemporaryDirectory(prefix='sky-index-cancel-') as td:
    root=Path(td);many=root/'many';many.mkdir()
    for i in range(5001):(many/f'safe-{i:04d}.txt').touch()
    other=root/'other';other.mkdir();(other/'替换范围.txt').write_bytes(b'replacement')
    async with async_playwright() as pw:
      browser=await pw.chromium.launch(executable_path=os.environ['SKYPILOT_CHROMIUM'],
        args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
      page=await browser.new_page(viewport={'width':900,'height':800},locale='zh-CN');page.set_default_timeout(15000)
      requests=[];bad=[];errors=[]
      async def route(r):
          if not r.request.url.startswith(url+'/'):bad.append(r.request.url);await r.abort();return
          if r.request.method!='GET':requests.append((r.request.method,r.request.url[len(url):]))
          await r.continue_()
      await page.route('**/*',route);page.on('pageerror',lambda e:errors.append(str(e)))
      await page.add_init_script("""window.pathReads=0;window.contentReads=0;window.gateAt=0;window.gateHeld=false;
        const d=Object.getOwnPropertyDescriptor(File.prototype,'webkitRelativePath');
        Object.defineProperty(File.prototype,'webkitRelativePath',{...d,get(){window.pathReads++;return d.get.call(this);}});
        for(const k of ['readAsText','readAsArrayBuffer','readAsDataURL','readAsBinaryString']){
          const orig=FileReader.prototype[k];FileReader.prototype[k]=function(){window.contentReads++;return orig.apply(this,arguments);};
        }
        const real=window.scheduler.yield.bind(window.scheduler);
        Object.defineProperty(window.scheduler,'yield',{configurable:true,value(){if(window.gateAt>0 && --window.gateAt===0)
            return new Promise(r=>{window.gateHeld=true;window.releaseGate=()=>{window.gateHeld=false;r();};});
          return real();}});
        """)
      await page.goto(url+'/#local-files',wait_until='networkidle')
      panel=page.locator('#local-files');q=lambda k:panel.locator('[data-local-'+k+']')
      async def chooser(key='pick-dir'):
          async with page.expect_file_chooser() as event:await q(key).click()
          return await event.value
      async def pick(folder):await (await chooser()).set_files(folder)
      async def frames(n=3):
          await page.evaluate('''async n=>{for(let i=0;i<n;i++)await new Promise(r=>requestAnimationFrame(r));}''',n)
      async def pause_big():
          await page.evaluate('window.gateAt=2');await pick(many)
          await page.evaluate('''async()=>{const t=performance.now();while(!window.gateHeld){
                   if(performance.now()-t>10000)throw Error('no test gate');
                   await new Promise(done=>requestAnimationFrame(done));}}''')
          await expect(q('status')).to_contain_text('正在整理已选文件信息')
          await expect(q('results').locator('li')).to_have_count(0)
          await expect(q('duplicates-run')).to_be_disabled();await expect(q('size-band')).to_be_disabled()
          await expect(q('clear')).to_be_enabled();await expect(q('overview')).to_be_hidden()
      async def release_stale():
          before=await page.evaluate('window.pathReads');await page.evaluate('window.releaseGate()');await frames()
          assert await page.evaluate('window.pathReads')==before, 'a cancelled index touched more selected metadata'
      # No per-entry operations before the hard cap rejects the selection.
      await pick(many);await expect(q('status')).to_contain_text('5,000')
      assert await page.evaluate('window.pathReads')==0 and not await page.evaluate('window.gateHeld')
      await expect(q('results').locator('li')).to_have_count(0)
      (many/'safe-5000.txt').unlink()  # only the final empty fixture created above
      # Real click, concurrently with Playwright's directory transfer/ack; no scheduler gate here.
      picker=await chooser()
      cdp=await page.context.new_cdp_session(page)
      await page.evaluate("""window.started=new Promise(resolve=>{const status=document.querySelector('[data-local-status]');
        const observer=new MutationObserver(()=>{if(status.textContent.includes('正在整理已选文件信息')){
          observer.disconnect();const box=document.querySelector('[data-local-clear]').getBoundingClientRect();
          resolve({x:box.x+box.width/2,y:box.y+box.height/2,paths:window.pathReads,t:performance.now()});}});observer.observe(status,{subtree:true,childList:true,characterData:true});});void 0;""")
      async def actual_clear():
          evt=await cdp.send('Runtime.evaluate',{'expression':'window.started','awaitPromise':True,'returnByValue':True})
          point=evt['result']['value']
          assert point['paths']==0,point
          for kind in ('mousePressed','mouseReleased'):
            await cdp.send('Input.dispatchMouseEvent',{'type':kind,'button':'left','x':point['x'],'y':point['y'],'clickCount':1})
      await asyncio.wait_for(asyncio.gather(picker.set_files(many),actual_clear()),20)
      await expect(q('status')).to_contain_text('未选择')
      early=await page.evaluate('window.pathReads');await frames(6)
      assert 0<=early<5000 and await page.evaluate('window.pathReads')==early,early
      # Force older work to resume after the user has cleared/stopped/replaced its scope.
      await pause_big();await q('clear').click();await release_stale()
      await expect(q('status')).to_contain_text('未选择');await expect(q('results').locator('li')).to_have_count(0)
      await pause_big();await panel.locator(':scope > summary').click();await expect(panel).not_to_have_attribute('open','')
      await release_stale();await panel.locator(':scope > summary').click();await expect(q('status')).to_contain_text('未选择')
      await pause_big();await page.locator('#stop').click();await expect(q('status')).to_contain_text('未选择');await release_stale()
      await pause_big();await pick(other);await expect(q('status')).to_contain_text('匹配 1 / 1');await release_stale()
      await expect(q('results').get_by_role('button')).to_contain_text('替换范围.txt')
      await pick(many);await expect(q('status')).to_contain_text('匹配 5000 / 5000',timeout=25000)
      await expect(q('results').get_by_role('button')).to_have_count(50);await expect(q('page')).to_have_text('1 / 100 页')
      assert await page.evaluate('window.contentReads')==0
      # Timer fallback and surviving selected-file handles, without sending content out of process.
      await page.evaluate("Object.defineProperty(window.scheduler,'yield',{configurable:true,value:undefined}); void 0;")
      await (await chooser('pick-list')).set_files([many/f'safe-{i:04d}.txt' for i in range(161)])
      await expect(q('status')).to_contain_text('匹配 161 / 161')
      assert await page.evaluate('window.contentReads')==0
      await q('results').get_by_role('button').first.click()
      await expect(q('view').locator('pre')).to_contain_text('空文件')
      assert await page.evaluate('window.contentReads')==1
      await q('clear').click()
      assert not bad and not errors and requests==[('POST','/api/stop')],(bad,errors,requests)
      await browser.close()
      print(f'PASS Chromium: actual selected 5001 refused with 0 per-path probes, 5000 allowed; ordinary trusted Clear stopped after {early}/5000 paths. Forced late continuation after Clear, panel close, Stop, and replacement did not read or republish; fresh 5000 succeeded. Timer fallback handled 161 selected files and one intentional preview. No partial results, 0 content reads before explicit preview, only Stop POST.')
asyncio.run(run())
