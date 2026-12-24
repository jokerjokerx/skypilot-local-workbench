"""Actual first-start guided route and settings keyboard visibility probe."""
import os,sys,json
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from urllib.parse import urlsplit
sys.path.insert(0,os.environ['SKYPILOT_TEST_HELPERS'])
from ai_acceptance import running
EXE=os.environ['SKYPILOT_TEST_BIN'];CHROME=os.environ['SKYPILOT_CHROMIUM'];BASELINE='--baseline' in sys.argv
long_goal='把会议录音整理成纪要，先按时间顺序还原讨论事项，再明确已经达成的决定和需要核实的细节。负责人尚未确定时注明待确认，截止日期不明确时保留原话，不要猜测。项目下周要提交一版参加方确认稿，每项决定单写一句简洁的话。我会认真阅读后自行调整措辞，把不能公开的内部思路留在我的个人备忘里，把交班记录写清楚。请保留会议中涉及的样品名称和版本号，按讨论顺序写下未解决的问题和等待的反馈。若提到多个建议，要分别记录各自的优缺点，整理为下次讨论的参考内容。'
assert len(long_goal)<=240,len(long_goal)
measure=[]
with running([EXE],{}) as s,sync_playwright() as pw:
 b=pw.chromium.launch(headless=True,executable_path=CHROME,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
 for w,h in [(320,640),(320,480),(320,350),(740,350),(1280,800)]:
    c=b.new_context(viewport={'width':w,'height':h},locale='zh-CN',service_workers='block',reduced_motion='reduce')
    page=c.new_page();page.set_default_timeout(5000);foreign=[];posts=[];errors=[];choosers=[]
    def guard(rt):
      u=rt.request.url
      if not u.startswith(s.url+'/'):foreign.append(u);return rt.abort()
      if rt.request.method=='POST':
        path=urlsplit(u).path;posts.append(path)
        if path!='/api/ai/status':return rt.abort()
      rt.continue_()
    c.route('**/*',guard);page.on('pageerror',lambda e:errors.append(str(e)));page.on('filechooser',lambda _:choosers.append(True))
    def inspect(label,selector):
        loc=page.locator(selector);expect(loc).to_be_focused()
        g=loc.evaluate("""e=>{const r=e.getBoundingClientRect(),h=document.querySelector('.topbar'),limit=getComputedStyle(h).position==='sticky'?h.getBoundingClientRect().bottom:0;
          return {target:e.id||e.parentElement.id,top:r.top,bottom:r.bottom,header:limit,visible:r.top>=limit-1&&r.top+Math.min(r.height,e.id==="ai-assistant"?160:r.height)<=innerHeight-4,
           view:[innerWidth,innerHeight],scrollWidth:document.documentElement.scrollWidth}
        }""")
        measure.append(dict(test=label,**g))
        if not BASELINE:assert g['visible'] and g['scrollWidth']<=w,(label,g)
    page.goto(s.url,wait_until='networkidle')
    expect(page.locator('#ai-status')).to_contain_text('未配置在线模型')
    page.locator('[data-open-model-settings]').first.press('Enter')
    inspect('First-run settings intro link','#ms-base')
    page.locator('#model-settings > summary').press('Enter') # close; scope is no user data
    page.locator('#core-goal').fill(long_goal);page.locator('#core-goal').press('Enter')
    inspect('Generated plan title','#core-plan-title')
    page.locator('[data-core-open=voice]').press('Enter')
    inspect('Open voice step from generated route','#core-voice-wrap > summary')
    page.locator('.core-follow').get_by_role('button',name='下一步：写一份 AI 草稿').press('Enter')
    inspect('Advance to AI work assistant after long guided goal','#ai-assistant')
    page.keyboard.press('Tab')
    assert page.locator('#ai-assistant').evaluate('e=>e.contains(document.activeElement)')
    page.locator('.core-follow').get_by_role('button',name='返回我的步骤').press('Enter')
    inspect('Return to my steps','#core-plan-title')
    assert not posts or all(k=='/api/ai/status' for k in posts),posts
    assert not foreign and not errors and not choosers,(foreign,errors,choosers)
    c.close()
 print(json.dumps(dict(baseline=BASELINE,checks=measure,failedVisible=sum(not x['visible'] for x in measure),chromium=b.version,externalRequests=0,modelRequests=0),ensure_ascii=False,indent=2))
 b.close()

