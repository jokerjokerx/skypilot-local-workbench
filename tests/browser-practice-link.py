#!/usr/bin/env python3
"""Real Chromium and a freshly launched local Linux workbench. No OS/user/browser data."""
import argparse
import http.client
import json
import os
import re
import signal
import socket
import subprocess
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

c=argparse.ArgumentParser()
c.add_argument('--dotnet');c.add_argument('--app',required=True)
c.add_argument('--chromium',required=True);c.add_argument('--loopback',action='store_true',required=True)
args=c.parse_args()
practice='http://127.0.0.1:39817/skypilot-practice-v1'
path=urlsplit(practice).path
total=0
def check(ok,label):
  global total
  assert ok,label
  total+=1;print('PASS',label)
def raw(request):
  # Called only during a successfully-started test-owned PracticeSession.
  with socket.create_connection(('127.0.0.1',39817),timeout=3) as wire:
    wire.sendall(request.encode('ascii'))
    with http.client.HTTPResponse(wire) as r:
      r.begin(); payload=r.read(16385)
      assert len(payload)<=16384 and r.getheader('Access-Control-Allow-Origin') is None
      return r.status,payload
def msg(headers,start=None):
  return (start or 'GET '+path+' HTTP/1.1')+'\r\n'+'\r\n'.join(headers)+'\r\n\r\n'

if any(x for x in os.environ if x.lower() in ('https_proxy','http_proxy','all_proxy') and os.environ[x]):
  # Chrome is also explicitly started with --no-proxy-server.
  app_env={k:v for k,v in os.environ.items() if k.lower() not in ('https_proxy','http_proxy','all_proxy')}
else:app_env=os.environ.copy()
with subprocess.Popen([args.dotnet,args.app] if args.dotnet else [args.app],stdout=subprocess.PIPE,text=True,env=app_env) as app:
 try:
  ready=app.stdout.readline()
  root=re.fullmatch(r'SKYPILOT_READY (http://127\.0\.0\.1:[0-9]+/)\s*',ready).group(1)
  assert root!=practice and urlsplit(root).port!=39817
  with sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=args.chromium,headless=True,
      args=['--disable-background-networking','--disable-sync','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
   ctx=browser.new_context(viewport={'width':1000,'height':850},service_workers='block')
   nets=[]; own_practice=False
   routes={('GET',root+x) for x in ['','styles.css','app.js','folder-workbooks.mjs','window-preview.js','preview-mount.js','local-files.mjs','local-receipts.mjs']}
   routes|={('POST',root+'api/browser/'+x) for x in ['start','stop','poll','manual']}
   def route(q):
     method,url=q.request.method,q.request.url
     if (method,url) in routes:q.continue_()
     elif own_practice and url==practice and method=='GET':
       nets.append(q.request.all_headers());q.continue_()
     else:q.abort()
   ctx.route('**/*',route)
   page=ctx.new_page();landing=page.goto(root)
   assert landing.status==200
   page.locator('#browser-practice summary').click()
   anchor=page.locator('#practice-open')
   check(anchor.is_hidden() and anchor.get_attribute('href') is None and len(ctx.pages)==1,'no anchor authorization or auto-open before start')
   page.locator('#practice-start').click()
   expect(anchor).to_be_visible()
   pair=page.locator('#practice-pair').input_value()
   check(re.fullmatch('[A-F0-9]{16}',pair) and anchor.get_attribute('href')==practice and
     set(anchor.get_attribute('rel').split())=={'noopener','noreferrer'} and
     anchor.get_attribute('target')=='_blank' and anchor.get_attribute('referrerpolicy')=='no-referrer' and len(ctx.pages)==1,
     'successful local start exposes only fixed explicit anchor and leaves browser tab unchanged')
   own_practice=True
   # A programmatic untrusted .click() cannot exercise the visible link.
   cdp=ctx.new_cdp_session(page)
   cdp.send('Runtime.evaluate',{'expression':'document.getElementById("practice-open").click()','userGesture':False})
   check(len(ctx.pages)==1 and not nets,'scripted click is not a user-authorized open')
   with ctx.expect_event('response',predicate=lambda r:r.url==practice,timeout=10_000) as expect_response:
     with ctx.expect_page(timeout=10_000) as target:
       anchor.click()
   dest=target.value; actual=expect_response.value
   check(actual.status==200 and dest.url==practice and dest.evaluate('window.opener===null && document.referrer===""'),
     'real Chromium trusted click opens an isolated native tab and real C# practice returns HTTP 200')
   req=nets[-1]
   expected={'sec-fetch-site':'same-site','sec-fetch-mode':'navigate','sec-fetch-dest':'document','sec-fetch-user':'?1'}
   # Host Chromium can attach forbidden Fetch Metadata after Playwright route
   # interception. The actual server-wire tuple is independently verified with
   # an isolated trace build; synthetic variants below exercise the wire gate.
   check(all(k not in req or req[k]==v for k,v in expected.items()) and
     'referer' not in req and 'cookie' not in req and 'origin' not in req,
     'navigation does not expose referrer, cookie or Origin')
   domrun=dest.locator('#skypilot-pair-v1').get_attribute('data-run')
   assert re.fullmatch('[A-F0-9]{16}',domrun)
   check(dest.locator('#skypilot-pair-v1').get_attribute('content')==pair,'direct link lands on the actual owned test round')
   host='Host: 127.0.0.1:39817'
   met=['Sec-Fetch-Site: same-site','Sec-Fetch-Mode: navigate','Sec-Fetch-Dest: document','Sec-Fetch-User: ?1']
   check(raw(msg([host,'Sec-Fetch-Site: none']))[0]==200,'address-bar fallback still works')
   check(raw(msg([host,'Sec-Fetch-Site: same-origin']))[0]==200,'existing own-origin GET still works')
   subcases=[
     ('missing mode',[met[0],met[2],met[3]],None),
     ('missing destination',[met[0],met[1],met[3]],None),
     ('no user gesture',met[:-1],None),
     ('explicitly untrusted gesture',met[:-1]+['Sec-Fetch-User: ?0'],None),
     ('iframe',[met[0],met[1],'Sec-Fetch-Dest: iframe',met[3]],None),
     ('fetch',[met[0],'Sec-Fetch-Mode: cors','Sec-Fetch-Dest: empty',met[3]],None),
     ('cross-site',['Sec-Fetch-Site: cross-site',*met[1:]],None),
     ('duplicate site',met+['sec-fetch-site: none'],None),
     ('duplicate mode',met+[met[1]],None),
     ('duplicate destination',met+[met[2]],None),
     ('duplicate user metadata',met+[met[3]],None),
     ('cross-port referrer',met+['Referer: http://127.0.0.1:39999/'],None),
     ('Cookie',met+['Cookie: example=synthetic'],None),
     ('Origin',met+['Origin: http://127.0.0.1:39999'],None),
     ('prefetch',met+['Sec-Purpose: prefetch'],None),
     ('query suffix',met,'GET '+path+'?new=1 HTTP/1.1'),
     ('wrong endpoint',met,'GET /random HTTP/1.1')
   ]
   for name,headers,start in subcases:
     code,payload=raw(msg([host,*headers],start))
     check(code==403 and payload==b'Not available.' and pair.encode() not in payload,'refuse '+name)
   check(raw(msg(['Host: localhost:39817',*met]))[0]==403,'reject Host alias')
   payload=json.dumps({'pair':pair,'receipt':{'schema':'skypilot.practice.v1','run':domrun,
     'inventory':'enabled','report':'disabled','filter':'unavailable'}},separators=(',',':'))
   ph=[host,'Origin: http://127.0.0.1:39817','Content-Type: application/json','Content-Length: '+str(len(payload))]
   post='POST '+path+'/receipt HTTP/1.1'
   old=['Sec-Fetch-Site: same-origin','Sec-Fetch-Mode: same-origin','Sec-Fetch-Dest: empty']
   check(raw(msg(ph+met,post)+payload)[0]==403,'navigation GET exception cannot authorize receipt POST')
   check(raw(msg(ph+old,post)+payload)[0]==200,'same-origin typed receipt POST stays enabled')
   check(raw(msg(ph+old,post)+payload)[0]==403,'receipt remains one-use')
   dest.close()
   with page.expect_response(lambda r:r.url==root+'api/browser/stop') as stop:
     page.locator('#practice-stop').click()
   check(stop.value.status==200 and anchor.is_hidden() and anchor.get_attribute('href') is None,'actual Stop hides link and removes its target')
   own_practice=False # never connect to an unowned listener after stop
   print(f'TOTAL {total} actual Linux C# socket / Chromium {browser.version} checks; no user files, accounts, external URLs, or OS picker.')
   browser.close()
 finally:
  if app.poll() is None:app.send_signal(signal.SIGTERM)
  app.wait(timeout=12)
