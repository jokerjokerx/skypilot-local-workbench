#!/usr/bin/env python3
"""Black-box Linux API check. Pass the published executable (or dotnet + absolute DLL).
No external service is contacted: remote mode is checked by status only.
"""
import argparse
from contextlib import contextmanager
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

KEY = "synthetic-placeholder-value-not-a-credential"
STATUS = "/api/ai/status"
SUGGEST = "/api/ai/suggest"
count = 0

def verify(condition, label):
    global count
    if not condition:
        raise AssertionError(label)
    count += 1

class Meta(HTMLParser):
    session = ""
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "skypilot-session":
            self.session = a.get("content", "")

class Service:
    def __init__(self, url):
        self.url = url
        self.port = urlsplit(url).port
        self.session = ""
        code, _, body = self.request("/", method="GET")
        verify(code == 200, "index opens")
        meta = Meta()
        meta.feed(body.decode("utf-8"))
        verify(bool(meta.session), "page has session")
        self.session = meta.session

    def request(self, path, data=None, method="POST", omit=(), headers=None):
        h = {"Origin": self.url, "X-SkyPilot-Session": self.session,
             "Content-Type": "application/json"}
        for k in omit:
            h.pop(k)
        h.update(headers or {})
        body = data if isinstance(data,bytes) else (None if data is None else json.dumps(data,ensure_ascii=False).encode("utf-8"))
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body, h)
            r = conn.getresponse()
            raw = r.read(1024*1024+1)
            verify(len(raw)<=1024*1024, "bounded response")
            verify(KEY.encode() not in raw, "no fixture secret in response")
            return r.status, r.getheader("Content-Type",""), raw
        finally:
            conn.close()

    def api(self, path, data, expected=200, **opts):
        code, mime, body = self.request(path,data,**opts)
        choices = expected if isinstance(expected,tuple) else (expected,)
        verify(code in choices, f"{path}: expected {choices} but got HTTP {code}")
        verify(mime.split(";")[0]=="application/json", f"{path}: JSON response, not HTML")
        obj=json.loads(body)
        verify(isinstance(obj,dict) and obj.get("ok") is (code==200), f"{path}: success flag agrees with status")
        if code!=200:
            verify("suggestion" not in obj and isinstance(obj.get("error"),str), "failed request has no suggestion")
        return obj

@contextmanager
def running(cmd, config):
    with tempfile.TemporaryDirectory(prefix="skypilot-synthetic-ai-") as tmp:
        env={k:v for k,v in os.environ.items() if k in {
            "PATH","LANG","LC_ALL","TZ","DOTNET_ROOT","DOTNET_ROOT_X64","LD_LIBRARY_PATH"}}
        env.update(HOME=tmp,DOTNET_CLI_HOME=tmp,TMPDIR=tmp,XDG_DATA_HOME=tmp,XDG_CONFIG_HOME=tmp,
            XDG_CACHE_HOME=tmp,DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1",
            DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1",DOTNET_GENERATE_ASPNET_CERTIFICATE="false")
        env.update(config)
        p=subprocess.Popen(cmd,env=env,cwd=tmp,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,encoding="utf-8",errors="replace")
        ready=queue.Queue()
        saw_secret=threading.Event()
        def collect():
            for line in p.stdout:
                if KEY in line:
                    saw_secret.set()
                m=re.fullmatch(r"SKYPILOT_READY (http://127\.0\.0\.1:[0-9]{1,5})/\s*",line)
                if m:
                    ready.put(m[1])
            ready.put(None)
        t=threading.Thread(target=collect,daemon=True)
        t.start()
        try:
            url=ready.get(timeout=18)
            verify(bool(url), "server gave loopback readiness")
            yield Service(url)
        finally:
            if p.poll() is None:
                p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            t.join(3)
            p.stdout.close()
            verify(not saw_secret.is_set(), "no fixture secret in process logs")

def status(s, provider):
    obj=s.api(STATUS,{})
    verify(obj["configured"] is (provider!="none") and obj["provider"]==provider
           and isinstance(obj.get("model"),str), f"correct {provider} mode")

def run(cmd):
    sample="整理合成会议记录。\n发送说明草案。\n发送说明草案。"
    with running(cmd,{}) as s:
        status(s,"none")
        s.api(SUGGEST,{"task":"summary","text":sample},503)
    with running(cmd,{"SKYPILOT_AI_MODE":"mock"}) as s:
        status(s,"mock")
        for route,data in ((STATUS,{}),(SUGGEST,{"task":"summary","text":sample})):
            s.api(route,data,403,omit=("Origin",))
            s.api(route,data,403,omit=("X-SkyPilot-Session",))
            s.api(route,data,403,headers={"Origin":"https://example.invalid"})
            s.api(route,data,403,headers={"X-SkyPilot-Session":"other-synthetic-session"})
            s.api(route,None,403,method="GET")
        s.api(STATUS,{"extra":1},400)
        for invalid in ({},{"task":"summary"},{"text":sample},{"task":" ","text":sample},
                        {"task":"summary","text":"\t\n"}, {"task":24,"text":sample},
                        {"task":"summary","text":["abc"]},{"task":"summary","text":sample,"extra":True},
                        {"task":"t"*241,"text":sample},{"task":"summary","text":"x"*8001},
                        b'{"task":"summary","text":"First","text":"Second"}'):
            s.api(SUGGEST,invalid,400)
        s.api(SUGGEST,b'{"task":"summary","text":"'+b"x"*70000+b'"}',(400,413))
        s.api(SUGGEST,b'{"task":"summary","text":"fixture"}',400,headers={"Content-Type":"text/plain"})
        # Exactly 8,000 UTF-16 code units, but only 4,000 Unicode code points.
        boundary = "🍄"*4000
        verify(s.api(SUGGEST,{"task":"dedupe","text":boundary})["suggestion"]["text"]==boundary,
               "UTF-16 input boundary preserves all accepted characters")
        s.api(SUGGEST,{"task":"dedupe","text":boundary+"x"},400)
        for task in ("summary","rewrite","checklist","dedupe"):
            payload={"task":task,"text":sample}
            obj=s.api(SUGGEST,payload)
            verify(obj.get("provider")=="mock", "mock result explicitly labeled")
            item=obj.get("suggestion",{})
            verify(item.get("kind")==task and isinstance(item.get("text"),str) and item["text"].strip(),
                   f"usable {task} text")
            verify("发送说明草案" in item["text"] or "整理合成会议记录" in item["text"], f"{task} derived from synthetic notes")
            verify(item==s.api(SUGGEST,payload).get("suggestion"),f"deterministic {task} fixture")
            if task=="dedupe":
                verify(item["text"].count("发送说明草案")==1,"duplicate removed without losing unique line")
        obj=s.api(SUGGEST,{"task":"整理成待办清单","text":"明天准备合成演示。"})
        verify(obj["suggestion"]["kind"] in ("checklist","summary","rewrite","dedupe"),
               "natural-language task yields a supported suggestion")
        for path in ("/api/ai/execute","/api/ai/command"):
            verify(s.request(path,{})[0] in (404,405), "AI has no command-execution route")
    remote={"SKYPILOT_AI_MODE":"remote","SKYPILOT_AI_BASE_URL":"https://example.invalid/v1",
            "SKYPILOT_AI_MODEL":"synthetic-model","SKYPILOT_AI_API_KEY":KEY}
    # Status reads configuration only; never call suggest in a remote-mode run.
    with running(cmd,remote) as s:
        status(s,"remote")
        obj=s.api(STATUS,{})
        verify(obj["model"]=="synthetic-model","configured model label")
        verify(obj["destination"]=="example.invalid", "disclosure shows host, not path or key")
    for override in ({"SKYPILOT_AI_API_KEY":""},{"SKYPILOT_AI_BASE_URL":"http://example.invalid/v1"}):
        with running(cmd,{**remote,**override}) as s:
            status(s,"none")
    print(f"PASS: {count} assertions; mock, default off, 3 remote configuration checks (zero live model calls).")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",nargs="+",help="Published SkyPilot executable, or dotnet and absolute app DLL")
    run(parser.parse_args().command)
