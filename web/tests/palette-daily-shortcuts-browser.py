"""No actions: fixed navigation preserves old drafts/results and requires the video inspection to be manually activated."""
import sys,json,re
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not(u.username or u.password or u.query or u.fragment) and u.path=='/'
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=str(Path(sys.argv[2]).resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    p=b.new_page(locale='zh-CN');outside=[];posts=[];pickers=[];errors=[];downloads=[]
    p.on('pageerror',lambda e:errors.append(str(e)));p.on('filechooser',lambda e:pickers.append(1));p.on('download',lambda e:downloads.append(1))
    def route(r):
        if not r.request.url.startswith(base):outside.append(r.request.url);r.abort();return
        if r.request.method!='GET':posts.append(r.request.url)
        r.continue_()
    p.route('**/*',route)
    p.add_init_script("""window.navProbe={reads:0,blobs:0,play:0};for(const [o,k,f] of [[FileReader.prototype,'readAsArrayBuffer','reads'],[FileReader.prototype,'readAsDataURL','reads'],[URL,'createObjectURL','blobs'],[HTMLMediaElement.prototype,'play','play']]){const orig=o[k];o[k]=function(...args){++navProbe[f];return orig.apply(this,args)}}""")
    p.goto(base+'#local-text');p.set_default_timeout(2500)
    t=lambda k:p.locator('#local-text-'+k);f=lambda k:p.locator('[data-local-'+k+']')
    rows=p.locator('[data-receipt-rows] li');query=p.locator('#task-palette-query')
    def go(term,focus):
        before=(p.evaluate('navProbe'),len(pickers),rows.all_text_contents())
        p.keyboard.press('Control+k');query.fill(term)
        expect(p.locator('#task-palette-results [role=option]')).to_have_count(1,timeout=1500)
        query.press('Enter');expect(focus).to_be_focused();expect(focus).to_have_accessible_description(re.compile('下一步：'))
        assert before==(p.evaluate('navProbe'),len(pickers),rows.all_text_contents())
    try:
        t('mode').select_option('ordered');t('a').fill('初稿');t('b').fill('修订稿');t('run').press('Enter');prior=t('output').input_value()
        go('整理空白并去重',t('mode'));go('口播稿去重',t('mode'))
        expect(t('mode')).to_have_value('ordered');expect(t('a')).to_have_value('初稿');expect(t('b')).to_have_value('修订稿');expect(t('output')).to_have_value(prior)
        go('视频信息',f('pick-list'));assert not pickers
        with p.expect_file_chooser() as ch:f('pick-list').click()
        # Synthetic movie-shaped placeholder: navigation must not look inside it to verify its format.
        ch.value.set_files([{'name':'合成片段.webm','mimeType':'video/webm','buffer':b'untouched navigation fixture'}])
        go('查看视频时长',f('search'))
        f('results').get_by_role('button',name=re.compile('合成片段')).click();inspect=p.locator('[data-video-inspect]')
        expect(inspect).to_be_enabled();go('视频尺寸',inspect);go('视频信息',inspect)
        expect(f('info')).to_contain_text('点下方按钮后');assert p.evaluate('navProbe')=={'reads':0,'blobs':0,'play':0}
        # Simulate the visible but unavailable control independently from any film decode.
        # Both native and ARIA unavailable states must fall back instead of claiming a new action.
        inspect.evaluate("e=>e.setAttribute('aria-disabled','true')");go('视频属性',f('search'))
        inspect.evaluate("e=>{e.removeAttribute('aria-disabled');e.disabled=true}");go('视频时长',f('search'))
        inspect.evaluate("e=>e.disabled=false");go('视频属性',inspect)
        assert len(pickers)==1 and p.evaluate('navProbe')=={'reads':0,'blobs':0,'play':0}
        expect(t('mode')).to_have_value('ordered');expect(t('output')).to_have_value(prior);assert not (outside or posts or errors or downloads)
        print(json.dumps({'chromium':b.version,'activeAndFallbackFocus':['mode (unchanged)','choose files (no prompt)','search within scope','visible video inspection button','aria-disabled/native disabled → existing search'],'actualNavigationReads':0,'plays':0,'blobs':0,'downloads':0,'chooserOnlyFromManualSelection':True,'previousABAndResultUnchanged':True},ensure_ascii=False))
    finally:b.close()
