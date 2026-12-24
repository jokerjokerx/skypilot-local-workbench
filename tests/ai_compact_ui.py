"""Synthetic narrow-screen/keyboard acceptance using the real assets; mocked target API only.
Run: SKYPILOT_CHROMIUM=/path/to/chromium python3 tests/ai_compact_ui.py
Requires Python Playwright. No network, model or real business data is needed.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
import os
root=Path(__file__).resolve().parents[1] / 'web'
base='http://127.0.0.1:38127'
calls=[]; foreign=[]
def handle(route):
    url=route.request.url
    if not url.startswith(base+'/'):
        foreign.append(url); route.abort(); return
    path=url[len(base):]
    if path=='/':
        route.fulfill(content_type='text/html',body=(root/'index.html').read_text().replace('__SKYPILOT_SESSION__','synthetic-token'));return
    if path == '/api/ai/status':
        route.fulfill(json={'configurationRevision':1,'ok':True,'provider':'remote','configured':True,'model':'synthetic-model','destination':'synthetic-relay.invalid:8443','protocol':'chat-completions','inferenceUrl':'https://synthetic-relay.invalid:8443/v1/chat/completions','audioUrl':''});return
    if path == '/api/ai/suggest':
        calls.append(route.request.post_data_json)
        route.fulfill(json={'ok':True,'provider':'remote','suggestion':{'kind':'rewrite','text':'<a href="local">文本，不是链接</a>\n第二行。'}});return
    if path.startswith('/api/'):
        route.fulfill(json={'ok':True});return
    f=root/path[1:]
    if f.is_file() and f.parent==root:
        route.fulfill(content_type='text/javascript' if f.suffix in ['.mjs','.js'] else 'text/css',body=f.read_text());return
    route.fulfill(status=404)
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ.get('SKYPILOT_CHROMIUM') or None,headless=True,args=['--disable-background-networking','--no-proxy-server','--disable-dev-shm-usage'])
    c=b.new_context(service_workers='block',viewport={'width':360,'height':640});c.route('**/*',handle)
    p=c.new_page();p.goto(base+'/');p.locator('a[href="#ai-assistant"]').click()
    expect(p.locator('#ai-status')).to_contain_text('synthetic-relay.invalid:8443')
    p.locator('#ai-sample').click()
    expect(p.locator('#ai-preview')).to_be_focused()
    p.keyboard.press('Enter');expect(p.locator('#ai-review-title')).to_be_focused()
    expect(p.locator('#ai-destination')).to_contain_text('synthetic-relay.invalid:8443')
    assert not calls
    p.keyboard.press('Tab');expect(p.locator('#ai-confirm')).to_be_focused()
    p.keyboard.press('Enter');expect(p.locator('#ai-result-title')).to_be_focused()
    assert len(calls)==1 and p.locator('#ai-output a').count()==0
    pos=p.locator('#ai-assistant').bounding_box();assert pos['x']>=0 and pos['x']+pos['width']<=361
    assert p.evaluate("document.querySelector('#ai-assistant').scrollWidth<=document.querySelector('#ai-assistant').clientWidth+1")
    assert not foreign
    print('PASS Chromium',b.version,'360x640; keyboard review → exact destination → send → result heading; markup remained literal; 0 external calls; API mocked, 1 synthetic suggestion.')
    b.close()
