"""Smoke the exact home page with the host's default Fontconfig, no CSS/DOM injection.
Synthetic-only local service. The real settings link is activated but no credentials
are entered, no model is configured, no model calls or downloads are made.
Usage: SKYPILOT_CHROMIUM=/path/to/headless_shell python tests/packaged_home_font_ui.py RUNTIME_EXE
"""
import argparse,json,os
from playwright.sync_api import expect,sync_playwright
from ai_acceptance import running
def run(cmd):
    measured=[];counters={'external':0,'inference':0,'mutations':0,'downloads':0,'errors':0}
    with running(cmd,{}) as service,sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        for w,h in [(465,765),(1280,720)]:
            c=b.new_context(viewport={'width':w,'height':h},locale='zh-CN',service_workers='block')
            with c:
                p=c.new_page();p.set_default_timeout(6000)
                def guarded(r):
                    q=r.request
                    if not q.url.startswith(service.url+'/'):
                        counters['external']+=1;r.abort();return
                    if q.method=='POST' and not(q.url==service.url+'/api/ai/status' and q.post_data_json=={}):
                        counters['mutations']+=1
                        if q.url.rsplit('/',1)[-1] in ('suggest','vision','transcribe'):counters['inference']+=1
                        r.abort();return
                    r.continue_()
                c.route('**/*',guarded)
                p.on('pageerror',lambda e:counters.__setitem__('errors',counters['errors']+1))
                p.on('download',lambda e:counters.__setitem__('downloads',counters['downloads']+1))
                p.goto(service.url,wait_until='networkidle')
                link=p.locator('[data-open-model-settings]').first
                expect(link).to_be_visible()
                rect=link.bounding_box();assert rect and rect['width']>=32 and rect['height']>=12
                # A CSS layout box alone could still be empty when the host font fails.
                ink=link.evaluate("""e=>{const r=document.createRange();r.selectNodeContents(e);const b=r.getBoundingClientRect();return [b.width,b.height]}""")
                assert ink[0]>=32 and ink[1]>=12
                link.click();assert p.locator('#model-settings').evaluate('e=>e.open')
                expect(p.locator('#ms-base')).to_be_visible()
                assert not p.locator('#ms-base').input_value() and not p.locator('#ms-key').input_value()
                measured.append({'width':w,'height':h,'linkWidth':round(rect['width'],2),'linkHeight':round(rect['height'],2),'textRange':list(map(lambda v:round(v,2),ink)),'settingsOpened':True})
        version=b.version;b.close()
    assert not any(counters.values()),counters
    print(json.dumps({'browser':version,'fontconfigOverride':bool(os.getenv('FONTCONFIG_FILE')),'breakpoints':measured,'network':counters,'data':'empty local fixture; no provider'},ensure_ascii=False))
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('command',nargs='+');run(a.parse_args().command)
