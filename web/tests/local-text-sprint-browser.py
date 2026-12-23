"""Run on a live SkyPilot loopback URL; no third-party requests or actual clipboard access."""
import argparse, json, re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from playwright.sync_api import sync_playwright, expect

def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("url")
    arg.add_argument("chromium",type=Path)
    a=arg.parse_args()
    u=urlsplit(a.url)
    if u.scheme!="http" or u.hostname!="127.0.0.1" or u.username or u.password or not u.port or u.path!="/" or u.query or u.fragment not in ("local-text",""):
        raise SystemExit("Expected the local development runtime, not a remote host.")
    base=urlunsplit((u.scheme,u.netloc,"/","",""))
    checks=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(a.chromium.resolve(strict=True)),args=["--disable-background-networking","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        try:
            context=browser.new_context(viewport={"width":390,"height":860},locale="zh-CN",service_workers="block")
            page=context.new_page()
            calls=[]; external=[]; errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            def route(r):
                if not r.request.url.startswith(base):
                    external.append(r.request.url);r.abort();return
                if r.request.method!="GET":calls.append((r.request.method,r.request.url[len(base):]))
                r.continue_()
            page.route("**/*",route)
            context.add_init_script("""window.textWrites=[];Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>{textWrites.push(s);return Promise.resolve()},readText:()=>{throw Error('unexpected read')}}});""")
            response=page.goto(base+"#local-text")
            assert response and response.status==200
            panel=page.locator('#local-text'); expect(panel).to_have_attribute('open','')
            key=lambda s:panel.locator('#local-text-'+s)
            mode,a_field,b=key('mode'),key('a'),key('b')
            result,out,status=key('result'),key('output'),key('status')
            run,copy=key('run'),key('copy')
            mode.select_option('ordered')
            a_field.fill('短袖\n羽绒服\n围巾\n')
            b.fill('围巾\n短袖\n羽绒服')
            run.click()
            expect(status).to_contain_text('新增 1 行、减少 1 行')
            expect(out).to_have_value(re.compile('末尾换行：A 有，B 无。'))
            expect(out).to_have_value(re.compile(r'− A3 "围巾"'))
            expect(out).to_have_value(re.compile(r'\+ B1 "围巾"'))
            checks.append("positioned minimal edits including reorder and trailing newline")
            mode.select_option('count');expect(result).to_be_hidden();expect(b).to_be_hidden()
            expect(status).to_contain_text('草稿')
            run.click();expect(out).to_have_value(re.compile('逻辑行数：3'))
            mode.select_option('compare');expect(b).to_have_value('围巾\n短袖\n羽绒服')
            run.click();expect(status).to_contain_text('新增 0 行、减少 0 行')
            a_field.fill('');mode.select_option('count')
            run.click();expect(status).to_have_text('请先输入文本。')
            # While B is hidden but non-empty, a local handoff must not replace A.
            filepanel=page.locator('#local-files')
            if filepanel.get_attribute('open') is None: filepanel.locator('summary').click()
            chooser_button=filepanel.locator('[data-local-pick-list]')
            with page.expect_file_chooser() as chooser:chooser_button.click()
            chooser.value.set_files({"name":"测试文本.txt","mimeType":"text/plain","buffer":"不能覆盖".encode()})
            filepanel.locator('[data-local-results]').get_by_role('button').click()
            filepanel.locator('[data-local-send]').click()
            expect(a_field).to_have_value('')
            mode.select_option('ordered');expect(b).to_have_value('围巾\n短袖\n羽绒服')
            checks.append("B draft retained but ignored while hidden; handoff blocked")
            mode.select_option('jsonformat')
            raw=r'{"2":1e999,"x":"<svg>","2":9007199254740993,"a":["\u0041",-0]}'
            a_field.fill(raw);run.click()
            expected='''{
  "2": 1e999,
  "x": "<svg>",
  "2": 9007199254740993,
  "a": [
    "\\u0041",
    -0
  ]
}'''
            expect(out).to_have_value(expected)
            assert panel.locator('svg').count()==0
            assert page.evaluate('textWrites')==[]
            copy.click();expect(status).to_contain_text('已复制结果')
            assert page.evaluate('textWrites')==[expected]
            checks.append("lossless JSON, inert markup and explicit mocked clipboard")
            a_field.fill('{"secretMarker":1,}')
            expect(result).to_be_hidden()
            run.click();expect(status).to_contain_text('不是有效 JSON')
            assert 'secretMarker' not in status.text_content()
            expect(out).to_have_value('');expect(copy).to_be_disabled()
            deep='['*65+'null'+']'*65;a_field.fill(deep);run.click()
            expect(status).to_contain_text('64 层')
            mode.select_option('ordered')
            many=['x'+str(i) for i in range(1200)]
            a_field.fill('\n'.join(many));b.fill('\n'.join(reversed(many)));run.click()
            expect(status).to_contain_text('超出计算上限');expect(out).to_have_value('')
            assert not calls and not external
            checks.append("invalid/nesting/budget refusals; no partial output or requests")
            mode.select_option('count')
            key('clear').click()
            mode.select_option('ordered');expect(b).to_have_value('')
            b.fill('folded');panel.locator('summary').click();expect(b).to_have_value('')
            panel.locator('summary').click();b.fill('stopped')
            page.locator('#stop').click()
            expect(b).to_have_value('');expect(page.locator('#status')).to_contain_text('已停止')
            assert calls==[('POST','api/stop')],calls
            assert not external and not errors,(external,errors)
            assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
            checks.append("clear, collapse and stop erase drafts; only stop sends a request")
            print(json.dumps({'browser':browser.version,'checks':checks},ensure_ascii=False))
        finally:browser.close()
if __name__=='__main__':main()
