"""Independent local verification: side-by-side exact extracted releases, synthetic drafts only."""
import argparse, os, pathlib, shutil, subprocess, tempfile, time, signal, select, re, json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

p=argparse.ArgumentParser(); p.add_argument('old',type=pathlib.Path);p.add_argument('new',type=pathlib.Path);p.add_argument('oldversion');p.add_argument('newversion');p.add_argument('chromium');args=p.parse_args()
def start(path,home):
    home.mkdir(); env=dict(os.environ, HOME=str(home),XDG_CONFIG_HOME=str(home/'config'),XDG_DATA_HOME=str(home/'data'), XDG_CACHE_HOME=str(home/'cache'))
    # No local graphical session or opening external programs.
    env.pop('DISPLAY',None);env.pop('WAYLAND_DISPLAY',None)
    proc=subprocess.Popen([str(path/'run-skypilot'),'--no-open'],cwd=path,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True)
    try:
        assert select.select([proc.stdout],[],[],12)[0], "launcher readiness timeout"
        url=proc.stdout.readline().decode().strip();assert re.fullmatch(r'http://127\.0\.0\.1:\d+/',url),url
        return proc,url
    except BaseException:
        proc.terminate();proc.wait(timeout=5);raise
def stop(proc):
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=10)
    return proc.returncode

with tempfile.TemporaryDirectory(prefix='sky-upgrade-') as t:
    temp=pathlib.Path(t);old=temp/'旧版 工作台';new=temp/'新版 工作台'
    # Hard links avoid duplicate runtime bytes; source package files are never modified.
    for src,dst in [(args.old,old),(args.new,new)]:
        assert src.is_dir() and not src.is_symlink()
        assert all(not n.is_symlink() for n in src.rglob('*'))
        shutil.copytree(src,dst,copy_function=os.link)
    a=b=None
    try:
        a,u=start(old,temp/'old-home');b,v=start(new,temp/'new-home')
        assert u!=v
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=args.chromium,args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            context=browser.new_context(locale='zh-CN'); outside=[]; errors=[]
            def route(r):
                if not any(r.request.url.startswith(w) for w in (u,v)):
                    outside.append(r.request.url);r.abort()
                else:r.continue_()
            context.route('**/*',route)
            pages=[]
            for base,version,draft in [(u,args.oldversion,'旧版合成稿'),(v,args.newversion,'新版合成稿')]:
                pg=context.new_page();pg.on('pageerror',lambda err:errors.append(str(err)))
                assert pg.goto(base+'guide/status').ok
                expect(pg.locator('#running-version')).to_have_text(version)
                assert pg.goto(base+'#local-text').ok
                pg.locator('#local-text-a').fill(draft)
                pages.append(pg)
            assert pages[0].locator('#local-text-a').input_value()=='旧版合成稿'
            assert pages[1].locator('#local-text-a').input_value()=='新版合成稿'
            assert stop(a)==130
            assert b.poll() is None
            assert pages[1].locator('#local-text-a').input_value()=='新版合成稿'
            extra=context.new_page();assert extra.goto(v+'guide/status').ok
            expect(extra.locator('#running-version')).to_have_text(args.newversion)
            assert not outside and not errors
            assert stop(b)==130
            browser.close()
        print(json.dumps({'old':args.oldversion,'new':args.newversion,'unicodeSpaceExtractDirectories':True,'distinctLoopbackPorts':True,'distinctDrafts':True,'oldStopDoesNotStopNew':True,'exitCodes':[130,130],'outsideRequests':0,'pageErrors':0,'physicalDesktop':'NOT_TESTED'},ensure_ascii=False))
    finally:
        for proc in (a,b):
            if proc is not None and proc.poll() is None: stop(proc)
