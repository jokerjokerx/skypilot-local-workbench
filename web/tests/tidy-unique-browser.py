"""A synthetic 5→4→3 meeting-note cleanup, checked via real UI and actual local TXT download."""
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import json,re,sys
from playwright.sync_api import sync_playwright,expect

url=urlsplit(sys.argv[1]);assert url.scheme=='http' and url.hostname=='127.0.0.1' and url.port and url.path in ('','/') and not(url.query or url.username or url.password)
base=urlunsplit((url.scheme,url.netloc,'/','',''))
source='　 整理口播　\n \n核对  附件\n整理口播\n核对 附件 '
expected='整理口播\n核对  附件\n核对 附件'
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=str(Path(sys.argv[2]).resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx=browser.new_context(accept_downloads=True,service_workers='block')
    ctx.add_init_script("""window.calls={clips:0,reads:0};for(const k of ['readAsArrayBuffer','readAsDataURL']){const fn=FileReader.prototype[k];FileReader.prototype[k]=function(...args){++calls.reads;return fn.apply(this,args)}}
    if(navigator.clipboard)for(const k of ['read','write','readText','writeText'])Object.defineProperty(navigator.clipboard,k,{value:()=>{++calls.clips;throw Error('fixture')}})""")
    p=ctx.new_page();errors=[];external=[];posts=[];downloads=[]
    p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(d.suggested_filename))
    def route(r):
        if not r.request.url.startswith(base):external.append(r.request.url);r.abort();return
        if r.request.method!='GET':posts.append(r.request.url.removeprefix(base))
        r.continue_()
    ctx.route('**/*',route);p.goto(base+'#local-text')
    t=lambda k:p.locator('#local-text-'+k)
    try:
        expect(t('mode').get_by_role('option',name='整理空白并去重',exact=True)).to_have_count(1,timeout=1500)
        t('mode').select_option('ordered');t('a').fill(source);t('b').fill('保留的隐藏对照草稿')
        t('mode').select_option(label='整理空白并去重');expect(t('b')).to_be_hidden();expect(t('result')).to_be_hidden()
        expect(t('mode')).to_have_accessible_description(re.compile('行内空白'))
        expect(t('a')).to_have_value(source);expect(t('b')).to_have_value('保留的隐藏对照草稿')
        t('run').press('Enter');expect(t('output')).to_have_value(expected);expect(t('status')).to_have_text('输入 5 行；清理后 4 行；去重后 3 行。')
        expect(t('a')).to_have_value(source);expect(t('b')).to_have_value('保留的隐藏对照草稿')
        t('export').press('Enter');t('export-cancel').press('Enter');expect(t('export-confirm')).to_be_hidden();assert not downloads
        t('export').press('Enter')
        with p.expect_download() as waiter:t('export-confirm').press('Enter')
        actual=waiter.value
        assert not actual.failure() and actual.suggested_filename=='skypilot-text-result.txt' and actual.path().read_bytes()==expected.encode('utf-8')
        expect(t('export-status')).to_contain_text('已交给浏览器')
        t('export').press('Enter');t('mode').select_option('tidy');expect(t('export-confirm')).to_be_hidden()
        t('run').press('Enter');expect(t('output')).to_have_value('整理口播\n核对  附件\n整理口播\n核对 附件')
        t('mode').select_option('unique');t('run').press('Enter');expect(t('output')).to_have_value(source)
        t('mode').select_option('compare');expect(t('b')).to_be_visible();expect(t('b')).to_have_value('保留的隐藏对照草稿')
        t('mode').select_option('tidyunique');t('run').press('Enter');t('export').press('Enter')
        p.locator('#stop').click();expect(p.locator('#status')).to_contain_text('已停止');expect(t('a')).to_have_value('')
        expect(t('b')).to_have_value('');expect(t('result')).to_be_hidden();expect(t('export-confirm')).to_be_hidden()
        assert downloads==['skypilot-text-result.txt'] and not errors and not external and posts==['api/stop'] and p.evaluate('calls')=={'clips':0,'reads':0}
        print(json.dumps({'chromium':browser.version,'counts':[5,4,3],'actualUtf8DownloadBytes':len(expected.encode()),'interiorDoubleSpacePreserved':True,'originalAndHiddenBUnchangedBeforeStop':True,'cancelSwitchStopInvalidate':True,'oldModesUnchanged':True,'clipboardAndFileReads':0},ensure_ascii=False))
    finally:ctx.close();browser.close()
