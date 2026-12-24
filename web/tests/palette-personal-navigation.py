#!/usr/bin/env python3
"""Actual loopback UI keyboard shortcuts: compare old and reviewed daily navigation.
No model suggestion, user files, OS actions or external requests."""
import json,os,sys
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,str(Path(os.environ['SKYPILOT_TEST_HELPERS']).resolve()))
from ai_acceptance import running
BINARY=os.environ['SKYPILOT_TEST_BIN'];CHROMIUM=os.environ['SKYPILOT_CHROMIUM']
BASELINE='--baseline' in sys.argv
daily=[
 ('AI 工作助手','ai-assistant',None),
 ('今天的事项','core-checklist',None),
 ('读一份工作文档','core-document-wrap','summary'),
 ('识读截图','core-vision-wrap','summary'),
 ('记一段话','core-voice-wrap','summary'),
 ('设置模型与 API Key','model-settings','summary'),
]
legacy=[('查找文件','local-files','summary'),('处理文本','local-text','summary'),('打开应用','desktop-apps','summary'),('查看窗口','window-preview','summary'),('核对库存','stock-workbench','summary'),('比对工作簿','stock-compare','summary')]
with running([BINARY],{'SKYPILOT_AI_MODE':'mock'}) as server,sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=CHROMIUM,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx=browser.new_context(locale='zh-CN',viewport={'width':320,'height':640},service_workers='block',reduced_motion='reduce')
    page=ctx.new_page();page.set_default_timeout(4500)
    posts=[];foreign=[];errors=[];chooser=[];downloads=[]
    def guard(rt):
        u=rt.request.url
        if not u.startswith(server.url+'/'):foreign.append(u);return rt.abort()
        if rt.request.method!='GET':
            path=urlsplit(u).path;posts.append(path)
            if path!='/api/ai/status':return rt.abort()
        rt.continue_()
    ctx.route('**/*',guard)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('filechooser',lambda _:chooser.append(True))
    page.on('download',lambda _:downloads.append(True))
    page.add_init_script("""(()=>{
      window.actions={read:0,camera:0,mic:0,screen:0};
      for(const key of ['readAsDataURL','readAsArrayBuffer','readAsText']){
        const fn=FileReader.prototype[key];
        FileReader.prototype[key]=function(...args){++actions.read;return fn.apply(this,args)}
      }
      if(navigator.mediaDevices){
        for(const [key,k] of [['getUserMedia','mic'],['getDisplayMedia','screen']]){
          const fn=navigator.mediaDevices[key];
          if(fn) navigator.mediaDevices[key]=function(...xs){++actions[k];return Promise.reject(Error('must not request'))}
        }
      }
    })()""")
    page.goto(server.url,wait_until='networkidle')
    expect(page.locator('#ai-status')).to_contain_text('本机模拟')
    modal=page.locator('#task-palette');q=page.locator('#task-palette-query');listbox=page.locator('#task-palette-results')
    def open_():
        page.keyboard.press('Control+k')
        expect(q).to_be_focused();expect(modal).to_be_visible()
    def escape():
        q.press('Escape');expect(modal).to_be_hidden()
    open_();labels=listbox.locator('strong').all_text_contents()
    found={}
    for key,id,sub in daily:
        q.fill(key);found[key]=modal.get_by_role('option').count()
    escape()
    checks=[]
    for w,h in [(320,640),(375,812),(740,350),(1280,800)]:
        page.set_viewport_size({'width':w,'height':h})
        open_();q.fill('')
        for _ in range(len(labels)):q.press('ArrowDown')
        page.wait_for_timeout(50)
        geo=q.evaluate("""e=>{
          const r=e.getBoundingClientRect(),m=document.querySelector('#task-palette').getBoundingClientRect();
          return {visible:r.top>=m.top&&r.bottom<=m.bottom&&r.top>=0&&r.bottom<=innerHeight,
            query:[r.top,r.bottom],dialog:[m.top,m.bottom],scrollTop:document.querySelector('#task-palette').scrollTop,overflow:document.documentElement.scrollWidth>innerWidth}
        }""")
        checks.append(dict(viewport=[w,h],**geo))
        if not BASELINE:
            assert geo['visible'] and not geo['overflow'],(w,h,geo)
            selected=listbox.locator('[aria-selected=true]')
            assert selected.count()==1
            assert selected.evaluate("""e=>{const r=e.getBoundingClientRect(),a=e.parentElement.getBoundingClientRect();
               return r.bottom<=a.bottom+1 && r.top>=a.top-1}"""),(w,h,'selected item clipped')
        escape()
    initial=dict(labels=labels,dailyCounts=found,keyboardAfterLast=checks)
    if BASELINE:
        assert len(labels)==6,initial
        assert all(n==0 for n in found.values()),initial
        print(json.dumps(dict(version='0.9.9 baseline',**initial,externalRequests=foreign,posts=posts),ensure_ascii=False,indent=2));browser.close();sys.exit(0)
    assert len(labels)==12 and all(n==1 for n in found.values()),initial
    # preserve already present draft, list and note selection while moving around.
    page.set_viewport_size({'width':320,'height':640})
    page.locator('#ai-task').fill('已有合成任务，不覆盖');page.locator('#ai-source').fill('已有合成原文，不发送')
    page.locator('#dc-input').fill('已有合成事项，未添加')
    for key,id,sub in daily+legacy:
        open_();q.fill(key);expect(modal.get_by_role('option')).to_have_count(1)
        q.press('Enter');expect(modal).to_be_hidden()
        t=page.locator('#'+id)
        if sub:
            expect(t).to_have_attribute('open','')
            t=t.locator(':scope > '+sub)
        expect(t).to_be_focused()
        rect=t.evaluate("""e=>{const r=e.getBoundingClientRect(), bar=document.querySelector('.topbar');
          return [r.top,r.bottom,innerHeight,getComputedStyle(bar).position==='sticky'?bar.getBoundingClientRect().bottom:0]}""")
        # For tall sections, the leading heading and visible focus outline must start below topbar.
        assert rect[0]>=rect[3]-1 and rect[0]<rect[2]-16,(key,rect)
        assert page.locator('#ai-task').input_value()=='已有合成任务，不覆盖'
        assert page.locator('#ai-source').input_value()=='已有合成原文，不发送'
        assert page.locator('#dc-input').input_value()=='已有合成事项，未添加'
    open_()
    for s in ['自动发邮件','不要识读截图','读一份工作文档后删除原文件','查看窗口后打开应用','打开 AI 工作助手并发送','/home/example.txt','识读截图\u200b']:
        q.fill(s);expect(modal.get_by_role('option')).to_have_count(0);q.press('Enter');expect(modal).to_be_visible()
    q.fill('记一段');expect(modal.get_by_role('option')).to_have_count(1);q.press('Enter');expect(modal).to_be_visible()
    q.press('ArrowDown');q.press('Enter');expect(modal).to_be_hidden();expect(page.locator('#core-voice-wrap > summary')).to_be_focused()
    # Native Enter/Tab after navigating must land in target, not elsewhere.
    page.keyboard.press('Tab');assert page.locator('#core-voice-wrap').evaluate('e=>e.contains(document.activeElement)')
    assert page.evaluate('actions')=={'read':0,'camera':0,'mic':0,'screen':0}
    assert not chooser and not downloads and not foreign and not errors and all(x=='/api/ai/status' for x in posts),(chooser,downloads,foreign,errors,posts)
    assert page.evaluate('localStorage.length===0&&sessionStorage.length===0')
    print(json.dumps(dict(version='candidate',**initial,exactRoutes=len(daily+legacy),negativeInputs=7,prefixExplicit=True,
      usedDraftPreserved=True,usedChecklistPreserved=True,keyboardTargetTab=True,chooserOpened=0,fileReads=0,mediaPermissionRequests=0,
      externalRequests=0,nonStatusPosts=0,jsPageErrors=0,downloads=0,localPersistentState=0,chromium=browser.version),ensure_ascii=False,indent=2))
    browser.close()

