"""Real Chromium selected PNG/WAV flow and recovery. Fixtures only, no actual
mic or third-party provider. Baseline reports measured defects without claiming pass."""
import io,json,os,sys,wave
from PIL import Image
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
sys.path.insert(0,os.environ['SKYPILOT_TEST_HELPERS'])
from ai_acceptance import running,KEY
EXE=os.environ['SKYPILOT_TEST_BIN'];CHROME=os.environ['SKYPILOT_CHROMIUM'];BASELINE='--baseline' in sys.argv
raw=io.BytesIO()
with wave.open(raw,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(bytes(3200))
WAV=raw.getvalue();raw=io.BytesIO();Image.new('RGB',(160,120),(31,110,220)).save(raw,'PNG');PNG=raw.getvalue()
def report(x):print(json.dumps(x,ensure_ascii=False),flush=True)
def recording(p,scope):
  return dict(focus=p.evaluate('document.activeElement.id || document.activeElement.tagName'),inside=p.locator(scope).evaluate('e=>e.contains(document.activeElement)'))
def browser_scope(pw,s):
 b=pw.chromium.launch(headless=True,executable_path=CHROME,args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
 return b
with sync_playwright() as pw:
 # Voice failure when offline; invalid selection and status check must not
 # throw the keyboard user back to the page body.
 with running([EXE],{}) as server:
    b=browser_scope(pw,server)
    for width,height in [(320,640),(740,350),(1280,800)]:
      ctx=b.new_context(locale='zh-CN',viewport={'width':width,'height':height},service_workers='block')
      p=ctx.new_page();p.set_default_timeout(5500);errors=[];posts=[];foreign=[]
      def guard(rt):
        if not rt.request.url.startswith(server.url+'/'):foreign.append(rt.request.url);return rt.abort()
        if rt.request.method=='POST':
          k=urlsplit(rt.request.url).path;posts.append(k)
          if k!='/api/ai/status':return rt.abort()
        rt.continue_()
      ctx.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)));p.goto(server.url,wait_until='networkidle')
      p.locator('#core-voice-wrap > summary').press('Enter')
      f=lambda k:p.locator('#voice-'+k)
      # File chooser transfer is synthetic; focus and activation use Chromium's trusted keyboard.
      with p.expect_file_chooser() as picker:f('file').press('Enter')
      picker.value.set_files({'name':'invalid.wav','mimeType':'audio/wav','buffer':b'not a recording'})
      expect(f('status')).to_contain_text('未使用这个文件');expect(f('preview')).to_be_disabled()
      expect(f('file')).to_be_enabled();state=recording(p,'#core-voice-wrap')
      report(dict(case='invalid selected WAV returns keyboard to file',width=width,**state))
      if not BASELINE:assert state['focus']=='voice-file',state
      with p.expect_file_chooser() as picker:f('file').press('Enter')
      picker.value.set_files({'name':'synthetic.wav','mimeType':'audio/wav','buffer':WAV})
      expect(f('status')).to_contain_text('短音频已在本机准备好');expect(f('preview')).to_be_enabled()
      f('preview').press('Enter')
      expect(f('status')).to_contain_text('没有可用的语音转写模型');expect(f('preview')).to_be_enabled()
      state=recording(p,'#core-voice-wrap')
      report(dict(case='offline audio review failure recovers local keyboard focus',width=width,**state))
      if not BASELINE:assert state['focus']=='voice-preview',state
      expect(f('audio')).to_be_visible()
      f('transcript').fill('合成文字，不覆写');expect(f('handoff')).to_be_enabled()
      assert not foreign and not errors and all(k=='/api/ai/status' for k in posts),(foreign,errors,posts)
      ctx.close()
    b.close()
 with running([EXE],{'SKYPILOT_AI_MODE':'mock'}) as server:
    b=browser_scope(pw,server)
    ctx=b.new_context(locale='zh-CN',viewport={'width':320,'height':640},service_workers='block')
    p=ctx.new_page();p.set_default_timeout(6500);errors=[];posts=[];foreign=[]
    def guard(rt):
      if not rt.request.url.startswith(server.url+'/'):foreign.append(rt.request.url);return rt.abort()
      if rt.request.method=='POST':
        k=urlsplit(rt.request.url).path;posts.append(k)
        if k not in ['/api/ai/status','/api/ai/transcribe','/api/ai/vision']:return rt.abort()
        if k in ['/api/ai/transcribe','/api/ai/vision']:assert server.api('/api/ai/status',{})['provider']=='mock'
      rt.continue_()
    ctx.route('**/*',guard);p.on('pageerror',lambda e:errors.append(str(e)))
    p.add_init_script("""(()=>{
       const old=fetch.bind(window);window.deferStatus=false;window.statusGate=null;
       window.fetch=async function(url,...rest){
         const hold=window.deferStatus&&url==='/api/ai/status';if(hold)window.deferStatus=false;
         const r=await old(url,...rest);
         if(hold){const permit=await new Promise(ok=>window.statusGate=ok);window.statusGate=null;if(permit===false)throw Error('synthetic status delivery failure');}
         return r;
       }
    })()""")
    p.goto(server.url,wait_until='networkidle');expect(p.locator('#ai-status')).to_contain_text('本机模拟')
    p.locator('#core-voice-wrap > summary').press('Enter');f=lambda k:p.locator('#voice-'+k)
    with p.expect_file_chooser() as picker:f('file').press('Enter')
    picker.value.set_files({'name':'synthetic.wav','mimeType':'audio/wav','buffer':WAV})
    expect(f('preview')).to_be_enabled();f('preview').press('Enter');expect(f('confirm')).to_be_focused()
    f('confirm').press('Enter');expect(f('transcript')).not_to_have_value('')
    state=recording(p,'#core-voice-wrap');report(dict(case='mock transcribe confirmation moves keyboard to editable text',**state))
    if not BASELINE:assert state['focus']=='voice-transcript',state
    assert posts.count('/api/ai/transcribe')==1
    if not BASELINE:
        # If the user deliberately moved to another control during the pending
        # check, do not steal focus when the verified status returns.
        previous=f('transcript').input_value()
        p.evaluate('window.deferStatus=true');f('preview').press('Enter')
        for _ in range(100):
          if p.evaluate('typeof window.statusGate === "function"'):break
          p.wait_for_timeout(50)
        else:raise AssertionError('voice status gate missing')
        f('transcript').focus();p.evaluate('window.statusGate(true)')
        expect(f('confirm')).to_be_enabled();expect(f('transcript')).to_be_focused()
        f('confirm').press('Enter');expect(f('pending')).to_be_visible();expect(f('result')).to_be_focused()
        expect(f('transcript')).to_have_value(previous);expect(f('result')).not_to_have_value('')
        assert posts.count('/api/ai/transcribe')==2
        report(dict(case='user-selected focus during status is preserved; second result separate, no overwrite; keyboard to readonly result'))
    p.locator('#core-vision-wrap > summary').press('Enter');v=lambda k:p.locator('#cv-'+k)
    with p.expect_file_chooser() as picker:v('file').press('Enter')
    picker.value.set_files({'name':'synthetic.png','mimeType':'image/png','buffer':PNG})
    expect(v('image')).to_be_visible();v('task').fill('合成图片：只输出说明');v('review').press('Enter')
    expect(v('confirm')).to_be_focused();v('confirm').press('Enter');expect(v('result')).to_be_visible()
    output=v('output').text_content();assert output
    v('checked').check();expect(v('copy')).to_be_enabled()
    image=v('image').get_attribute('src');task=v('task').input_value()
    # Stage a second approval, then refresh; approval must be invalidated.
    v('review').press('Enter');expect(v('approval')).to_be_visible()
    p.evaluate('window.deferStatus=true');v('refresh').press('Enter')
    expect(v('approval')).to_be_hidden();expect(v('copy')).to_be_disabled();expect(v('download')).to_be_disabled();expect(v('draft')).to_be_disabled();expect(v('result')).to_be_hidden()
    for _ in range(100):
      if p.evaluate('typeof window.statusGate === "function"'):break
      p.wait_for_timeout(50)
    else:raise AssertionError('status gate missing')
    assert posts.count('/api/ai/vision')==1
    p.evaluate('window.statusGate()')
    expect(v('refresh')).to_be_enabled();expect(v('approval')).to_be_hidden()
    state=dict(case='same revision status refresh restores reviewed image result',visible=v('result').is_visible(),
        exactResult=v('output').text_content()==output,stillImage=v('image').get_attribute('src')==image,stillTask=v('task').input_value()==task,
        reviewedCopyEnabled=v('copy').is_enabled(),requests=posts.count('/api/ai/vision'))
    report(state)
    if not BASELINE:
        assert state['visible'] and state['exactResult'] and state['reviewedCopyEnabled'] and state['requests']==1,state
        v('task').fill('新问题，旧结果不能保留');expect(v('result')).to_be_hidden();expect(v('copy')).to_be_disabled()
        v('review').press('Enter');expect(v('confirm')).to_be_focused();expect(v('confirm')).to_be_enabled();v('confirm').press('Enter');expect(v('result')).to_be_visible()
        with p.expect_file_chooser() as picker:v('file').press('Enter')
        different=io.BytesIO();Image.new('RGB',(96,64),(220,30,40)).save(different,'PNG')
        picker.value.set_files({'name':'other.png','mimeType':'image/png','buffer':different.getvalue()})
        expect(v('meta')).to_contain_text('96 × 64');expect(v('result')).to_be_hidden();expect(v('copy')).to_be_disabled()
        report(dict(case='changed question and changed image each destroy previous completed result safely'))
        v('review').press('Enter');expect(v('confirm')).to_be_focused();expect(v('confirm')).to_be_enabled();v('confirm').press('Enter');expect(v('result')).to_be_visible()
        p.evaluate('window.deferStatus=true');v('refresh').press('Enter')
        expect(v('result')).to_be_hidden();expect(v('copy')).to_be_disabled()
        for _ in range(100):
          if p.evaluate('typeof window.statusGate === "function"'):break
          p.wait_for_timeout(50)
        else:raise AssertionError('failure status gate missing')
        p.evaluate('window.statusGate(false)');expect(v('refresh')).to_be_enabled()
        expect(v('result')).to_be_hidden();expect(v('copy')).to_be_disabled()
        assert v('output').text_content()=='' and v('image').is_visible()
        report(dict(case='failed status verification drops answer; no retained checked copy'))
    # Real local revision change, no model request after changing the route.
    st=server.api('/api/ai/status',{})
    server.api('/api/ai/disconnect',{},headers={'X-SkyPilot-AI-Revision':str(st['configurationRevision'])})
    v('refresh').press('Enter');expect(v('state')).to_contain_text('模型设置已改变')
    expect(v('image')).to_be_hidden();expect(v('task')).to_have_value('');expect(v('result')).to_be_hidden();expect(v('approval')).to_be_hidden()
    assert posts.count('/api/ai/vision')==(1 if BASELINE else 3) and not foreign and not errors
    report(dict(case='real local revision change clears old picture, request, result and approval',external=0,visionMock=posts.count('/api/ai/vision'),audioMock=posts.count('/api/ai/transcribe'),errors=0))
    ctx.close();b.close()

