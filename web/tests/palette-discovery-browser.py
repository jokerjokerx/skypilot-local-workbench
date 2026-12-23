"""Exact feature shortcuts in the actual loopback UI; synthetic text/files, no native apps."""
import argparse, json,re
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
from playwright.sync_api import sync_playwright,expect

def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('url');args.add_argument('chromium',type=Path);a=args.parse_args()
    u=urlsplit(a.url);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not (u.username or u.password or u.path not in ('','/') or u.query)
    base=urlunsplit((u.scheme,u.netloc,'/','',''))
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            page=b.new_page(viewport={'width':390,'height':850},locale='zh-CN')
            page.add_init_script("""window.fileReads=0;for(const m of ['readAsArrayBuffer','readAsDataURL']){const old=FileReader.prototype[m];FileReader.prototype[m]=function(...args){++fileReads;return old.apply(this,args)}};""")
            outside=[];payload=[];choosers=[];errs=[]
            def route(r):
                if not r.request.url.startswith(base):outside.append(r.request.url);r.abort()
                else:
                    if r.request.method!='GET':payload.append(r.request.url.removeprefix(base))
                    r.continue_()
            page.on('filechooser',lambda _:choosers.append('explicit chooser'))
            page.on('pageerror',lambda e:errs.append(str(e)))
            page.route('**/*',route);page.goto(base+'#local-files')
            f=page.locator('#local-files');t=page.locator('#local-text')
            fk=lambda key:f.locator('[data-local-'+key+']')
            tk=lambda key:t.locator('#local-text-'+key)
            modal=page.locator('#task-palette');box=page.locator('#task-palette-query')
            # No chosen range: a capacity match focuses the existing file-picker
            # button, without clicking it or creating an input/change event.
            page.keyboard.press('Control+k');box.fill('容量概览');box.press('Enter')
            expect(fk('pick-list')).to_be_focused()
            expect(fk('pick-list')).to_have_accessible_description(re.compile('容量概览'))
            assert not choosers and page.evaluate('fileReads')==0
            with page.expect_file_chooser() as picker:fk('pick-list').click()
            picker.value.set_files({'name':'我的合成草稿.txt','mimeType':'text/plain','buffer':'占位'.encode()})
            expect(fk('results')).to_contain_text('我的合成草稿')
            fk('search').fill('合成草稿')
            t.locator('summary').click();tk('mode').select_option('compare')
            tk('a').fill('合成私人 A');tk('b').fill('合成私人 B');tk('run').click()
            saved_text=tk('output').input_value()
            before_file=fk('status').inner_text()
            before_text=tk('status').inner_text()
            before_receipts=page.locator('[data-receipt-rows]').text_content()
            queries=[
                (' JSON 排版 ','local-text','排版 JSON'),('逐行比较','local-text','逐行比较'),
                ('容量','local-files','容量概览'),('找大文件','local-files','大文件优先'),
                ('Markdown 标题','local-files','跳到标题'),('图片构图','local-files','不裁切'),
                ('CSV 预览','local-files','只读分列')
            ]
            controls=[tk('mode'),tk('mode'),fk('overview-toggle'),fk('order'),fk('search'),fk('search'),fk('search')]
            for i,(s,id,hint) in enumerate(queries):
                page.keyboard.press('Control+k');expect(modal).to_be_visible();box.fill(s)
                opt=modal.get_by_role('option');expect(opt).to_have_count(1);expect(opt).to_contain_text(hint)
                if i%2:opt.click()
                else:box.press('Enter')
                expect(modal).to_be_hidden()
                target=page.locator('#'+id);summary=target.locator('summary').first
                expect(controls[i]).to_be_focused()
                expect(controls[i]).to_have_accessible_description(re.compile(re.escape(hint)))
                expect(summary).to_have_accessible_description(re.compile(re.escape(hint)))
                expect(fk('overview-toggle')).to_have_attribute('aria-expanded','false')
                assert tk('mode').input_value()=='compare' and fk('order').input_value()==''
                expect(page.locator('#'+id+'-palette-help')).to_contain_text(hint)
                other='local-text' if id=='local-files' else 'local-files'
                expect(page.locator('#'+other+'-palette-help')).to_be_hidden()
            assert fk('order').get_attribute('aria-describedby') is None
            assert tk('mode').input_value()=='compare' and tk('a').input_value()=='合成私人 A' and tk('b').input_value()=='合成私人 B'
            assert tk('output').input_value()==saved_text and tk('status').inner_text()==before_text
            assert fk('search').input_value()=='合成草稿' and fk('status').inner_text()==before_file
            assert page.locator('[data-receipt-rows]').text_content()==before_receipts
            assert page.evaluate('fileReads')==0 and choosers==['explicit chooser'] and not payload and not outside,(choosers,payload,outside)
            page.keyboard.press('Control+k');box.fill('JSON 排')
            expect(modal.get_by_role('option')).to_have_count(1)
            box.press('Enter');expect(modal).to_be_visible()
            box.fill('JSON 排版然后复制');expect(modal.get_by_role('option')).to_have_count(0);box.press('Enter');expect(modal).to_be_visible()
            box.fill('JSON 排');box.press('ArrowDown');box.press('Enter');expect(modal).to_be_hidden()
            tip=page.locator('#local-text-palette-help');expect(tip).to_be_visible()
            t.locator('summary').press('Enter');expect(tip).to_be_hidden()
            page.keyboard.press('Control+k');box.fill('JSON');box.press('Enter');expect(tip).to_be_visible()
            page.locator('#stop').click();expect(tip).to_be_hidden();expect(page.locator('#status')).to_contain_text('已停止')
            assert payload==['api/stop'] and not outside and not errs and len(choosers)==1
            print(json.dumps({'chromium':b.version,'navigated':7,'preserved':['A/B','mode','prior result','file scope','filters','receipts'],'fileReads':0,'extraChoosers':0,'networkOtherThanStop':0,'featureFocus':['pick without scope','mode selector without mode switch','closed capacity toggle','sort without sorting','search without matching preview'],'checks':['prefix requires selection','compound no match','mouse/keyboard','fixed accessible hint','clear on close/stop']},ensure_ascii=False))
        finally:b.close()
if __name__=='__main__':main()
