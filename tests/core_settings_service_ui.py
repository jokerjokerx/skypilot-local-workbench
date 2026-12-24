"""Black-box Chromium roundtrip through the actual built SkyPilot executable.
Pass executable as positional argument; use only fictitious .invalid provider,
a manufactured value, no model inference. A fresh service has no configuration.
"""
import argparse
import json
import os
from urllib.parse import urlsplit
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from ai_acceptance import running, KEY

def run(cmd):
    checks=[]
    def check(name, ok):
        if not ok: raise AssertionError(name)
        checks.append(name)
    with sync_playwright() as pw:
        b=pw.chromium.launch(headless=True,executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,
                             args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server'])
        with running(cmd,{}) as service:
            context=b.new_context(locale='zh-CN',service_workers='block')
            calls=[];outside=[];errors=[]
            def filter(r):
                if not r.request.url.startswith(service.url+'/'):
                    outside.append(True);r.abort();return
                url=urlsplit(r.request.url).path
                if url.startswith('/api/ai/'):calls.append(url)
                r.continue_()
            context.route('**/*',filter);p=context.new_page()
            p.on('pageerror',lambda _:errors.append(True));p.goto(service.url)
            p.locator('[data-open-model-settings]').first.click()
            expect(p.locator('#ms-current')).to_contain_text('尚未配置')
            check('first run unconfigured',not service.api('/api/ai/status',{})['configured'])
            def put(i,val):p.locator('#ms-'+i).fill(val)
            put('base','https://synthetic-provider.invalid');put('model','synthetic-review');put('key',KEY)
            p.locator('#ms-review').click()
            expect(p.locator('#ms-chat-destination')).to_have_text('https://synthetic-provider.invalid/v1/chat/completions')
            expect(p.locator('#ms-audio-destination')).to_contain_text('未启用')
            check('local preview did not write',not service.api('/api/ai/status',{})['configured'])
            with p.expect_response(lambda res:res.url.endswith('/api/ai/configure')) as pending:
                p.locator('#ms-confirm').click()
            check('guarded first-run configure accepted',pending.value.status==200 and KEY not in pending.value.text())
            expect(p.locator('#ms-key')).to_have_value('');expect(p.locator('#ms-current')).to_contain_text('已配置')
            s=service.api('/api/ai/status',{})
            check('server reports only configured metadata',s['provider']=='remote' and s['model']=='synthetic-review' and s['destination']=='synthetic-provider.invalid' and s['audioSupported'] is False and s['configurationRevision']>1 and KEY not in json.dumps(s))
            p.reload();p.locator('[data-open-model-settings]').first.click();expect(p.locator('#ms-disconnect')).to_be_enabled();expect(p.locator('#ms-key')).to_have_value('')
            with p.expect_response(lambda res:res.url.endswith('/api/ai/disconnect')) as pending:
                p.locator('#ms-disconnect').click()
            check('disconnect accepted by service',pending.value.status==200 and KEY not in pending.value.text())
            expect(p.locator('#ms-current')).to_contain_text('尚未配置')
            after=service.api('/api/ai/status',{})
            check('service metadata cleared and revision advanced',not after['configured'] and not after['destination'] and after['configurationRevision']>s['configurationRevision'])
            # Set it again and end the process with active configuration to distinguish
            # "service restart forgets a key" from "disconnect already removed it".
            put('base','https://synthetic-provider.invalid/v1');put('model','synthetic-review');put('audio','synthetic-audio');put('key',KEY)
            p.locator('#ms-review').click();p.locator('#ms-confirm').click();expect(p.locator('#ms-current')).to_contain_text('已配置')
            check('optional audio model recorded without provider test',service.api('/api/ai/status',{})['audioModel']=='synthetic-audio')
            check('UI generated no inference or off-origin request',not errors and not outside and set(calls)=={'/api/ai/status','/api/ai/configure','/api/ai/disconnect'} and calls.count('/api/ai/configure')==2)
            context.close()
        with running(cmd,{}) as clean:
            check('fresh service does not retain prior configuration',not clean.api('/api/ai/status',{})['configured'])
        b.close()
    print(json.dumps({'passed':checks,'count':len(checks),'liveProviderTest':False,'syntheticOnly':True},ensure_ascii=False))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',nargs='+');run(parser.parse_args().command)
