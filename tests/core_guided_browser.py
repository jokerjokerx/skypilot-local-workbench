"""Synthetic, offline UI contract for the real SkyPilot route planner and existing workbenches.
SKYPILOT_CHROMIUM=/path/to/chrome python3 tests/core_guided_browser.py [optional-evidence-dir]
This fixture intercepts all HTTP and serves the release page/assets; it never calls a provider.
"""
import json, os, sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
WEB = Path(__file__).resolve().parents[1] / 'web'
HOST = 'http://127.0.0.1:38002'
actions=[]; checks=[]; foreign=[]; errors=[]; requested=[]
evidence=Path(sys.argv[1]) if len(sys.argv)>1 else None
if evidence:evidence.mkdir(parents=True,exist_ok=True)
def route(r):
    if not r.request.url.startswith(HOST+'/'):
        foreign.append(r.request.url); r.abort();return
    path=urlsplit(r.request.url).path
    if path=='/':
        r.fulfill(content_type='text/html; charset=utf-8',body=(WEB/'index.html').read_text().replace('__SKYPILOT_SESSION__','synthetic-local-token'));return
    if path.startswith('/api/'):
        actions.append((r.request.method,path))
        if path=='/api/ai/status':
            r.fulfill(json={'ok':True,'provider':'none','configured':False,'configurationRevision':1,'protocol':'','inferenceUrl':'','audioUrl':'','model':'','destination':'','visionSupported':False,'audioSupported':False});return
        r.fulfill(json={'ok':True});return
    fn=(WEB/path.lstrip('/')).resolve()
    if WEB.resolve() not in fn.parents or not fn.is_file():
        r.fulfill(status=404);return
    r.fulfill(content_type='text/css' if fn.suffix=='.css' else 'text/javascript',body=fn.read_bytes())
with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True,executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
        args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
    c=b.new_context(service_workers='block',viewport={'width':1280,'height':800},locale='zh-CN')
    c.route('**/*',route); p=c.new_page();p.on('pageerror',lambda ex:errors.append(str(ex)))
    p.on('filechooser',lambda f:requested.append('filechooser'))
    p.goto(HOST);p.locator('[data-core-version="0.9.0"][data-guided-mounted="true"]').wait_for()
    def check(name,result):
        assert result,name
        checks.append(name)
    goal=p.locator('#core-goal');go=p.locator('#core-suggest');title=p.locator('#core-plan-title')
    def steps():return p.locator('#core-steps [data-core-open]').evaluate_all('(xs)=>xs.map(x=>x.dataset.coreOpen)')
    def make(text):goal.fill(text);goal.press('Enter');expect(title).to_be_focused()
    # Browser UI is the full product, with separate same-origin voice and vision scripts.
    check('unique mounts',p.locator('#core-vision #cv-task').count()==1 and p.locator('#core-voice #voice-transcript').count()==1)
    expect(p.locator('#core-plan')).to_be_hidden()
    for w,h in [(320,640),(360,640),(740,420),(1280,800)]:
        p.set_viewport_size({'width':w,'height':h})
        check(f'{w}px: no page overflow',p.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
    go.press('Enter');expect(goal).to_be_focused();expect(p.locator('#core-status')).to_contain_text('一句话')
    make('从截图梳理待办')
    check('screenshot route',steps()==['vision','draft'])
    expect(p.locator('#core-vision-wrap')).not_to_have_attribute('open','')
    p.locator('[data-core-open="vision"]').press('Enter')
    expect(p.locator('#core-vision-wrap > summary')).to_be_focused()
    expect(p.locator('#core-vision-wrap')).to_have_attribute('open','')
    expect(p.locator('#cv-approval')).to_be_hidden()
    expect(p.locator('.core-follow')).to_contain_text('下一步：写一份 AI 草稿')
    p.locator('.core-follow').get_by_role('button',name='下一步：写一份 AI 草稿').press('Enter')
    expect(p.locator('#ai-assistant')).to_be_focused()
    expect(p.locator('#ai-source')).to_have_value('');expect(p.locator('#ai-task')).to_have_value('')
    p.locator('#ai-task').fill('已有任务应保留')
    p.locator('[data-core-fill-goal]').press('Enter')
    expect(p.locator('#ai-task')).to_have_value('已有任务应保留')
    expect(p.locator('.core-goal-handoff [role=status]')).to_contain_text('未写入')
    p.locator('#ai-task').fill('');p.locator('[data-core-fill-goal]').press('Enter')
    expect(p.locator('#ai-task')).to_have_value('从截图梳理待办')
    expect(p.locator('#ai-task')).to_be_focused()
    expect(p.locator('#ai-review')).to_be_hidden()
    p.locator('#ai-clear').click()
    p.locator('.core-follow').get_by_role('button',name='返回我的步骤').press('Enter')
    expect(title).to_be_focused()
    p.locator('#core-vision-wrap > summary').press('Enter')
    # A route may focus another panel without overwriting or automatically sending any local draft.
    p.locator('#ai-source').fill('仅用于验证保留的虚构初稿')
    make('把会议录音整理成纪要')
    check('voice note route',steps()==['voice','draft'])
    p.locator('[data-core-open="voice"]').press('Enter')
    expect(p.locator('#core-voice-wrap > summary')).to_be_focused()
    expect(p.locator('#voice-stop')).to_be_disabled()
    p.locator('#voice-transcript').fill('人工输入的演示记录：明天准备两份展台示意图。')
    p.locator('.core-follow').get_by_role('button',name='下一步：写一份 AI 草稿').press('Enter')
    expect(p.locator('#ai-source')).to_have_value('仅用于验证保留的虚构初稿')
    expect(p.locator('#voice-transcript')).to_have_value('人工输入的演示记录：明天准备两份展台示意图。')
    # User explicitly transfers from voice into the empty AI draft. No automatic model request.
    p.locator('#ai-source').fill('');p.locator('#voice-handoff').click()
    expect(p.locator('#ai-source')).to_have_value('人工输入的演示记录：明天准备两份展台示意图。')
    expect(p.locator('#ai-review')).to_be_hidden()
    expect(p.locator('#core-reset')).to_be_visible()
    p.locator('#core-reset').click()
    expect(goal).to_have_value('');expect(p.locator('#ai-source')).not_to_have_value('')
    make('整理重复附件并列交接清单')
    check('dedupe + handoff route',steps()==['duplicates','manifest'])
    p.locator('[data-core-open="duplicates"]').press('Enter')
    expect(p.locator('#local-files > summary')).to_be_focused()
    expect(p.locator('[data-local-duplicates-run]')).to_be_disabled()
    # Browser-managed fixtures, no actual user files.
    fixture=[dict(name=n,mimeType='text/plain',buffer=data) for n,data in
        [('合成说明A.txt',b'draft A'),('合成说明B.txt',b'draft A'),('合成说明C.txt',b'draft C')]]
    check('no implicit picker while navigating',not requested)
    with p.expect_file_chooser() as picker:p.locator('[data-local-pick-list]').click()
    picker.value.set_files(fixture)
    p.locator('[data-local-duplicates-run]').click()
    expect(p.locator('[data-local-duplicates-results]')).to_contain_text('合成说明A.txt')
    expect(p.locator('[data-local-duplicates-results]')).to_contain_text('合成说明B.txt')
    expect(p.locator('[data-local-duplicates-results]')).not_to_contain_text('合成说明C.txt')
    p.locator('.core-follow').get_by_role('button',name='下一步：留下交接文件清单').press('Enter')
    expect(p.locator('#local-files > summary')).to_be_focused()
    p.locator('[data-local-manifest-open]').click()
    expect(p.locator('[data-local-manifest-rows] li')).to_have_count(3)
    p.locator('[data-local-manifest-cancel]').click()
    # State invalidation, unknown-action fallback, mutable controls, no DOM interpolation.
    make('自动发送邮件给所有人')
    check('non-execution route',steps()==[] and p.locator('#core-choices').get_attribute('open')=='')
    p.locator('[data-core-option="text"]').press('Enter')
    expect(p.locator('#local-text > summary')).to_be_focused()
    goal.fill('<script>unchanged</script>');expect(p.locator('#core-plan')).to_be_hidden()
    go.click();check('unmatched conservative route',steps()==[])
    check('no markup injection',p.locator('#core-plan script').count()==0)
    p.locator('[data-core-example="meeting"]').click()
    expect(goal).to_have_value('<script>unchanged</script>')
    p.locator('#core-reset').click();p.locator('[data-core-example="meeting"]').click()
    check('synthetic example route',steps()==['voice','draft'])
    for w,h in [(320,640),(360,640),(740,420),(1280,800)]:
        p.set_viewport_size({'width':w,'height':h})
        check(f'{w}px: expanded route fits',p.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
        for btn in p.locator('#core-steps button').all():check(f'{w}px: 44px keyboard/touch target',btn.bounding_box()['height']>=44)
    if evidence:
        p.set_viewport_size({'width':1100,'height':800});p.locator('#core-guided').screenshot(path=str(evidence/'core-guided-desktop.png'))
        p.set_viewport_size({'width':360,'height':740});p.locator('#core-guided').screenshot(path=str(evidence/'core-guided-mobile.png'))
    # Stop is real global button; service response is mocked. No model requests happened.
    p.locator('#stop').click()
    expect(goal).to_have_value('');expect(p.locator('#core-plan')).to_be_hidden();expect(p.locator('#voice-transcript')).to_have_value('')
    expect(p.locator('#ai-source')).to_have_value('');expect(p.locator('.core-follow')).to_have_count(0)
    check('no external requests',not foreign)
    check('exactly one explicit file-picker',requested==['filechooser'])
    check('no model requests',not any(path in ('/api/ai/suggest','/api/ai/transcribe','/api/ai/vision') for _,path in actions))
    check('no persistent web storage',p.evaluate('!localStorage.length && !sessionStorage.length'))
    check('no page errors',not errors)
    print(json.dumps({'browser':b.version,'pass':len(checks),'routes':checks,'mockedHttp':actions,'externalCalls':len(foreign),'pageErrors':errors},ensure_ascii=False))
    b.close()
