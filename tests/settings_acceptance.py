#!/usr/bin/env python3
"""Session-only model settings through the production loopback HTTP boundary.
Pass the executable, or dotnet plus an absolute DLL. No remote inference is made.
"""
import sys
import hashlib
import os
import stat
import subprocess
import tempfile
import threading
import queue
import re
from pathlib import Path
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor

import ai_acceptance as base

SET = "/api/ai/configure"
DROP = "/api/ai/disconnect"
STATUS = "/api/ai/status"
REV = "X-SkyPilot-AI-Revision"
fixture = dict(baseUrl="https://example.invalid:8443/company/demo", model="test-text",
               audioModel="test-speech", key=base.KEY)
shape = {"ok", "configured", "provider", "model", "destination", "visionSupported",
         "audioSupported", "audioModel", "configurationRevision", "protocol", "inferenceUrl", "audioUrl"}

@contextmanager
def same_home(cmd,home,tmp):
    env={k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TZ","DOTNET_ROOT","LD_LIBRARY_PATH"}}
    env.update(HOME=str(home),DOTNET_CLI_HOME=str(home),TMPDIR=str(tmp),XDG_DATA_HOME=str(home),
               XDG_CONFIG_HOME=str(home),XDG_CACHE_HOME=str(home),DOTNET_EnableDiagnostics="0",
               DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1",DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1")
    proc=subprocess.Popen(cmd,env=env,cwd=tmp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL,text=True,encoding="utf-8",errors="replace")
    result=queue.Queue();leak=threading.Event()
    def monitor():
        for line in proc.stdout:
            if base.KEY in line: leak.set()
            m=re.fullmatch(r"SKYPILOT_READY (http://127\.0\.0\.1:[0-9]{1,5})/\s*",line)
            if m:result.put(m[1])
        result.put(None)
    runner=threading.Thread(target=monitor,daemon=True);runner.start()
    try:
        url=result.get(timeout=18)
        base.verify(bool(url),"same-profile service ready")
        yield base.Service(url),proc.pid
    finally:
        proc.terminate()
        try:proc.wait(5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
        runner.join(3);proc.stdout.close()
        base.verify(not leak.is_set(),"no setup key in process stdout/stderr")

def files_in(root):
    found={}
    for p in root.rglob("*"):
        if stat.S_ISREG(p.lstat().st_mode):
            data=p.read_bytes()
            base.verify(base.KEY.encode() not in data,"no synthetic key written to profile or staging")
            found[str(p.relative_to(root))]=hashlib.sha256(data).hexdigest()
    return found

def run(cmd):
    with base.running(cmd,{}) as s:
        initial=s.api(STATUS,{})
        base.verify(set(initial)==shape and initial["configurationRevision"]==1 and not initial["configured"] and all(initial[k]=="" for k in ("protocol","inferenceUrl","audioUrl")), "offline status, no credentials or full URL")
        for path,body in ((SET,fixture),(DROP,{})):
            for omit in ("Origin","X-SkyPilot-Session"):
                s.api(path,body,403,headers={REV:"1"},omit=(omit,))
            for denied in ({"Origin":"https://synthetic.invalid"},{"Sec-Fetch-Site":"cross-site"},{"Host":"wrong.invalid"}):
                s.api(path,body,403,headers={REV:"1",**denied})
            s.api(path+"?query=not-accepted",body,403,headers={REV:"1"})
            s.api(path,body,403,method="GET",headers={REV:"1"})
            for rv in (None,"","2","0","00","01","1,1","1.0","-1","123456789012345678901234"):
                s.api(path,body,409,headers={} if rv is None else {REV:rv})
            s.api(path,body,400,headers={REV:"1","Content-Type":"text/plain"})
        for field,val in (("model",None),("audioModel",None),("key",True),("baseUrl","https://u:pw@example.invalid"),("baseUrl","https://127.0.0.1"),("baseUrl","https://example.invalid?x"),("model",base.KEY),("key","x"*2049),("key","x"*33000),("audioModel","a b")):
            s.api(SET,{**fixture,field:val},400,headers={REV:"1"})
        for body in ({}, {k:v for k,v in fixture.items() if k!="key"}, {**fixture,"provider":"remote"},
                     b'{"baseUrl":"https://x.invalid","model":"x","model":"y","audioModel":"","key":"fixture"}', []):
            s.api(SET,body,400,headers={REV:"1"})
        s.api(DROP,{"extra":True},400,headers={REV:"1"})
        base.verify(s.api(STATUS,{})==initial,"invalid requests leave initial state intact")
        chosen=s.api(SET,fixture,headers={REV:"1"})
        base.verify(set(chosen)==shape and chosen==s.api(STATUS,{}) and chosen["configurationRevision"]==2 and
                    chosen["protocol"]=="chat-completions" and chosen["inferenceUrl"]==fixture["baseUrl"]+"/chat/completions" and chosen["audioUrl"]==fixture["baseUrl"]+"/audio/transcriptions" and
                    chosen["destination"]=="example.invalid:8443" and chosen["model"]=="test-text" and chosen["audioModel"]=="test-speech" and chosen["configured"] and chosen["visionSupported"] and chosen["audioSupported"],"legacy 4-field setup defaults to chat; only approved public operation URLs, without a live probe")
        # Never supply real source, image, or audio to a remote adapter. Field checking with {}
        # also distinguishes rejected stale generations (409), before any transport can be touched.
        for path in ("/api/ai/suggest","/api/ai/vision","/api/ai/transcribe"):
            for rv in (None,"1","02","2,2"):
                s.api(path,{},409,headers={} if rv is None else {REV:rv})
            s.api(path,{},400,headers={REV:"2"})
        # Lost-update protection works even when multiple local tabs race.
        with ThreadPoolExecutor(max_workers=5) as pool:
            replies=list(pool.map(lambda _:s.request(SET,{**fixture,"audioModel":""},headers={REV:"2"})[0],range(8)))
        base.verify(replies.count(200)==1 and replies.count(409)==7, "eight tabs: one replacement wins")
        st=s.api(STATUS,{})
        base.verify(st["configurationRevision"]==3 and not st["audioSupported"] and st["audioModel"]==st["audioUrl"]=="","only one change; audio optional")
        s.api(DROP,{},409,headers={REV:"2"})
        off=s.api(DROP,{},headers={REV:"3"})
        base.verify(off=={**initial,"configurationRevision":4},"disconnect forgets endpoint, key and models")
        s.api("/api/ai/suggest",{"task":"summary","text":"synthetic"},503,headers={REV:"4"})
        before_restart=s.api(SET,fixture,headers={REV:"4"})
        base.verify(before_restart["configurationRevision"]==5 and before_restart["configured"],"reconnect explicitly")
    with base.running(cmd,{}) as s:
        base.verify(s.api(STATUS,{})==initial,"fresh launch with no environment config is offline")
    with tempfile.TemporaryDirectory(prefix="skypilot-settings-restart-") as root:
        home=Path(root)/"home";tmp=Path(root)/"tmp";home.mkdir();tmp.mkdir()
        with same_home(cmd,home,tmp) as (s,pid):
            before_home=files_in(home);before_staging=files_in(tmp)
            s.api(SET,fixture,headers={REV:"1"})
            base.verify(files_in(home)==before_home and files_in(tmp)==before_staging,"setup changes no files in profile or staging")
            for name in ("cmdline","environ"):
                data=(Path("/proc")/str(pid)/name).read_bytes()
                base.verify(base.KEY.encode() not in data,"session key not in process "+name)
        files_in(home);files_in(tmp)
        with same_home(cmd,home,tmp) as (s,_):
            base.verify(s.api(STATUS,{})==initial,"restart with IDENTICAL profile starts offline")
    print(f"{base.count} loopback HTTP assertions passed; no AI provider calls.")

if __name__=="__main__":
    if not sys.argv[1:]:raise SystemExit("usage: python3 settings_acceptance.py EXECUTABLE [arguments ...]")
    run(sys.argv[1:])
