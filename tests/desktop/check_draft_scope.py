"""Hosted workbench status vs two ordinary isolated browser profiles sharing one service; no external calls."""
import argparse, json, os, re, select, subprocess, tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ap=argparse.ArgumentParser();ap.add_argument('bundle',type=Path);ap.add_argument('chromium',type=Path);args=ap.parse_args()
with tempfile.TemporaryDirectory(prefix='sky-qa-draft-scope-') as td:
    env={'HOME':td,'LANG':'C.UTF-8','PATH':'/usr/bin:/bin'}
    proc=subprocess.Popen([str((args.bundle/'run-skypilot').resolve()),'--no-open'],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        assert select.select([proc.stdout],[],[],15)[0];base=proc.stdout.readline().strip()
        assert re.fullmatch(r'http://127\.0\.0\.1:\d{4,5}/',base)
        with sync_playwright() as pw:
            ch=pw.chromium.launch(executable_path=str(args.chromium.resolve()),env=env|({ 'FONTCONFIG_FILE': os.environ['FONTCONFIG_FILE'] } if 'FONTCONFIG_FILE' in os.environ else {}),args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            calls=[];errors=[];denied=[]
            def guard(route):
                r=route.request
                if not r.url.startswith(base):denied.append(r.url);return route.abort()
                if r.method=='POST':calls.append(r.url.removeprefix(base))
                route.continue_()
            profiles=[ch.new_context(),ch.new_context()]
            for profile in profiles:profile.route('**/*',guard)
            tabs=[]
            for profile,n in [(0,1),(0,2),(1,3)]:
                tab=profiles[profile].new_page();tab.on('pageerror',lambda e:errors.append(str(e)));tab.goto(base)
                tab.locator('nav a[href="#local-text"]').click()
                field=tab.locator('#local-text-a');field.fill('合成草稿'+str(n));tabs.append((tab,field))
            pg=tabs[0][0]
            # Observe POST return and same-profile acknowledgement before reading independent-profile state.
            with pg.expect_response(lambda r:r.url==base+'api/stop') as response:pg.locator('#stop').click()
            assert response.value.ok;expect(tabs[0][1]).to_have_value('');expect(tabs[1][1]).to_have_value('')
            expect(tabs[2][1]).to_have_value('合成草稿3')
            # Ordinary interaction after server Stop; pure client-side data may still be acted on locally.
            tabs[2][0].locator('#local-text-run').click()
            expect(tabs[2][0].locator('#local-text-output')).to_have_value('合成草稿3')
            assert calls==['api/stop'] and not denied and not errors,(calls,denied,errors)
            print(json.dumps(dict(browser=ch.version,serverStopStatus=response.value.status,openTabs=3,browserContexts=2,sameContextPeerCleared=True,separateContextLocalDraftIntact=True,canStillProcessOwnLocalDraft=True,externalRequests=len(denied)),ensure_ascii=False))
            ch.close()
    finally:proc.terminate();proc.communicate(timeout=8)
