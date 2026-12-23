"""Real SkyPilot loopback: keyboard handoff, CRLF disclosure, accessible rule, restrained live status."""
import argparse,re
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
from playwright.sync_api import sync_playwright,expect

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("url")
    p.add_argument("chromium",type=Path)
    p.add_argument("--observe-baseline",action="store_true")
    args=p.parse_args()
    u=urlsplit(args.url)
    assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not(u.username or u.password or u.query) and u.path=='/'
    base=urlunsplit((u.scheme,u.netloc,'/','',''))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            page=browser.new_page(locale='zh-CN',viewport={'width':430,'height':820})
            outside=[]; nonget=[]; errors=[]
            def route(r):
                if not r.request.url.startswith(base):outside.append(r.request.url);r.abort()
                else:
                    if r.request.method!='GET':nonget.append(r.request.url.removeprefix(base))
                    r.continue_()
            page.route('**/*',route)
            page.on('pageerror',lambda err:errors.append(str(err)))
            page.goto(base+'#local-files')
            files=page.locator('#local-files');text=page.locator('#local-text')
            f=lambda k:files.locator('[data-local-'+k+']')
            t=lambda k:text.locator('#local-text-'+k)
            expect(files).to_have_attribute('open','')
            raw='A\r\nB\rC\r\n😀'
            with page.expect_file_chooser() as q:f('pick-list').press('Enter')
            q.value.set_files({'name':'合成换行.txt','mimeType':'text/plain','buffer':raw.encode()})
            f('results').get_by_role('button').press('Enter')
            expect(f('send')).to_be_visible()
            f('send').press('Enter')
            expect(t('a')).to_be_focused()
            expect(t('a')).to_have_value('A\nB\nC\n😀')
            expect(t('output')).to_have_value('')
            notice=t('status').text_content()
            t('mode').select_option('count')
            t('run').press('Enter')
            expect(t('output')).to_have_value("Unicode 码点（含换行）：7\n逻辑行数：4\n空白行数：0")
            # A mutation of an ARIA live status, not an assertion about a physical screen reader.
            t('status').evaluate("""s=>{window.notices=0;window.notesObserver=new MutationObserver(rs=>notices+=rs.filter(r=>r.type==='childList'||r.type==='characterData').length);notesObserver.observe(s,{subtree:true,childList:true,characterData:true});}""")
            t('a').press('End');t('a').press_sequentially('12345',delay=20)
            expect(t('result')).to_be_hidden()
            edits=page.evaluate('notices')
            page.evaluate('notesObserver.disconnect()')
            if args.observe_baseline:
                print('Baseline: source code points',len(raw),'editor code points',len(t('a').input_value())-5,
                      'CRLF disclosed',('CRLF' in notice),'ARIA rule bound',t('mode').get_attribute('aria-describedby'),
                      'live status mutations for 5 keys',edits)
            else:
                assert 'CRLF' in notice and 'LF' in notice and '原文件' in notice,notice
                expect(t('mode')).to_have_accessible_description(re.compile('编辑框.*Unicode.*LF'))
                expect(t('a')).to_have_accessible_description(re.compile('换行'))
                assert edits==1,edits
                # A second use has ordinary LF already: no false conversion disclosure.
                t('clear').press('Enter')
                with page.expect_file_chooser() as q:f('pick-list').press('Enter')
                q.value.set_files({'name':'合成 LF.txt','mimeType':'text/plain','buffer':b'A\nB'})
                expect(f('results')).to_contain_text('合成 LF.txt')
                f('results').get_by_role('button').press('Enter');expect(f('send')).to_be_visible();expect(f('send')).to_be_enabled();f('send').press('Enter')
                expect(t('a')).to_be_focused()
                expect(t('a')).to_have_value('A\nB')
                expect(t('status')).not_to_contain_text('已将 CRLF')
                # DevTools IME composition drives actual browser editing events; this
                # exercises the editor, not a claim about a physical OS IME.
                t('clear').press('Enter');t('a').focus()
                ime=page.context.new_cdp_session(page)
                t('a').evaluate("e=>{window.testImeEvents=[];for(const name of ['compositionstart','compositionend'])e.addEventListener(name,ev=>testImeEvents.push([ev.type,ev.isTrusted]));}")
                ime.send('Input.imeSetComposition',{'text':'拼','selectionStart':1,'selectionEnd':1})
                ime.send('Input.imeSetComposition',{'text':'拼音','selectionStart':2,'selectionEnd':2})
                ime.send('Input.insertText',{'text':'拼音'})
                expect(t('a')).to_have_value('拼音')
                expect(t('result')).to_be_hidden()
                observed=page.evaluate('testImeEvents');assert [x[0] for x in observed]==['compositionstart','compositionend'] and observed[0][1] is True,observed
                t('run').press('Enter')
                expect(t('output')).to_have_value(re.compile('Unicode 码点（含换行）：2'))
                ime.detach()
                assert not nonget and not outside and not errors,(nonget,outside,errors)
                print('PASS Chromium',browser.version,'real keyboard file -> text focus, CRLF/CR normalized with disclosure, 9 original vs 7 editor code points, accessible mode rule, 1 status mutation per edit burst, pure LF unchanged, DevTools-driven Chinese IME sequence; zero writes/remote requests.')
        finally:browser.close()

if __name__=='__main__':main()
