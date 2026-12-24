#!/usr/bin/env python3
"""Synthetic-only real service acceptance for session configuration and revision sealing.

No provider inference with active remote config: stale/absent-revision probes use
invalid empty user payloads or an explicitly disconnected adapter. Uses one reused
disposable HOME to expose persistence across restarts. No real keys or business data.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from ai_acceptance import running, KEY
from core_acceptance import VISION, VOICE, STATUS, img, clip

CHAT="/api/ai/suggest"
CONFIG="/api/ai/configure"
DISCONNECT="/api/ai/disconnect"
REV="X-SkyPilot-AI-Revision"
REMOTE={"baseUrl":"https://sample.invalid:444/fixture/v1","model":"synthetic-chat",
        "audioModel":"synthetic-audio","key":KEY}
OTHER="unusable-test-string-second"
N=0


def check(label,yes):
    global N
    if not yes: raise AssertionError(label)
    N+=1


def rev(n): return {REV:str(n)}


def api(s,path,data,expected=200,**kw):
    out=s.api(path,data,expected,**kw)
    flattened=json.dumps(out,ensure_ascii=False)
    check("no fixture credentials in any response", KEY not in flattened and OTHER not in flattened)
    return out


def snapshot(s,expected_mode=None):
    st=api(s,STATUS,{})
    check("revision is a positive JSON number (not bool)",type(st["configurationRevision"]) is int and 1<=st["configurationRevision"]<2**53)
    check("snapshot contains only named public metadata; no key, raw base URL, source, or path outside display endpoints",
          set(st)=={"ok","provider","configured","model","destination","visionSupported","audioSupported","audioModel","configurationRevision","protocol","inferenceUrl","audioUrl"} and
          "fixture/v1" not in json.dumps({k:v for k,v in st.items() if k not in ("inferenceUrl","audioUrl")}))
    if st["provider"]=="remote":
        check("legacy remote config reports exact approved operation URLs",st["protocol"]=="chat-completions" and
              st["inferenceUrl"]==REMOTE["baseUrl"]+"/chat/completions" and st["audioUrl"]==REMOTE["baseUrl"]+"/audio/transcriptions")
    else:
        check("no public operation URLs in offline or mock mode",st["protocol"]==st["inferenceUrl"]==st["audioUrl"]=="")
    if expected_mode is not None: check("provider label matches mode",st["provider"]==expected_mode)
    return st["configurationRevision"]


def run(cmd):
    global N
    N=0
    with tempfile.TemporaryDirectory(prefix="skypilot-config-restart-fixture-") as base:
        home=Path(base)
        isolated={k:base for k in ("HOME","DOTNET_CLI_HOME","XDG_DATA_HOME","XDG_CONFIG_HOME","XDG_CACHE_HOME","TMPDIR")}
        with running(cmd,isolated) as s:
            start=snapshot(s,"none")
            for path,payload in [(CONFIG,REMOTE),(DISCONNECT,{})]:
                for missing in ("Origin","X-SkyPilot-Session"):
                    api(s,path,payload,403,omit=(missing,),headers=rev(start))
                for header in ({"Origin":"https://sample.invalid"},{"X-SkyPilot-Session":"different-local-session"},{"Sec-Fetch-Site":"cross-site"}):
                    api(s,path,payload,403,headers={**rev(start),**header})
                api(s,path+"?n=1",payload,403,headers=rev(start))
                api(s,path,None,403,method="GET",headers=rev(start))
                api(s,path,payload,409)
                for bad in (str(start+1),"0","-1","1.0","01","999999999999999999999999"):
                    api(s,path,payload,409,headers={REV:bad})
            for payload in ({**REMOTE,"key":""},{**REMOTE,"key":" "},{**REMOTE,"baseUrl":"https://user@sample.invalid/v1"},
                    {**REMOTE,"baseUrl":"http://sample.invalid/v1"},{**REMOTE,"baseUrl":"https://sample.invalid/v1?extra=c"},
                    {**REMOTE,"baseUrl":"https://sample.invalid/"+KEY+"/v1"},
                    {**REMOTE,"baseUrl":"https://sample.invalid/v1/chat/completions"},{**REMOTE,"key":KEY,"model":KEY},{**REMOTE,"audioModel":"invalid model"},
                    {**REMOTE,"key":1},{**REMOTE,"alsoSaveToDisk":True},{}):
                api(s,CONFIG,payload,400,headers=rev(start))
            check("failed writes did not advance version",snapshot(s,"none")==start)
            saved=api(s,CONFIG,REMOTE,headers=rev(start));active=saved["configurationRevision"]
            check("one atomic version bump and no validation-of-provider claim",
                  active==start+1 and saved["destination"]=="sample.invalid:444" and saved["audioModel"]=="synthetic-audio")
            # Empty bodies cannot ever be relayed for inference, even in a regression.
            for route in (CHAT,VISION,VOICE):
                for h in ({},rev(start),{REV:"00"}):
                    api(s,route,{},409,headers=h)
            api(s,CONFIG,{**REMOTE,"key":""},400,headers=rev(active));api(s,DISCONNECT,{},409,headers=rev(start))
            check("bad key/stale disconnect do not silently remove active settings",snapshot(s,"remote")==active)
            # Two tabs Save with identical version: exactly one writer, not last-writer-wins.
            with ThreadPoolExecutor(max_workers=2) as pool:
                def writer(i):
                    payload={**REMOTE,"model":"candidate"+str(i),"key":OTHER if i else KEY}
                    return s.request(CONFIG,payload,headers=rev(active))
                results=list(pool.map(writer,(0,1)))
            check("exactly one of two same-version writers accepted",sorted(x[0] for x in results)==[200,409])
            check("race responses disclose no fixture key",all(KEY.encode() not in raw and OTHER.encode() not in raw for _,_,raw in results))
            current=snapshot(s,"remote")
            check("one new revision after race",current==active+1)
            off=api(s,DISCONNECT,{},headers=rev(current))
            check("explicit disconnect removes private settings and all capabilities",
                  off["provider"]=="none" and not off["configured"] and off["model"]==off["audioModel"]==off["destination"]==""
                  and not off["visionSupported"] and not off["audioSupported"])
            detached=off["configurationRevision"]
            for route,payload in ((CHAT,{"task":"summary","text":"合成"}),(VISION,img()),(VOICE,clip())):
                api(s,route,payload,409,headers=rev(current))
                api(s,route,payload,503,headers=rev(detached))
            check("readiness+failed endpoint work cannot reconnect",snapshot(s,"none")==detached)
            # Confirm no implicit on-disk store: leave last config deliberately active when process exits.
            api(s,CONFIG,{**REMOTE,"audioModel":""},headers=rev(detached))
        files=[p for p in home.rglob("*") if p.is_file() and not p.is_symlink()]
        check("fixture credentials absent from regular files in isolated config/data/temp tree",
              all(all(v.encode() not in data for v in (KEY,OTHER,REMOTE["baseUrl"],REMOTE["model"])) for data in (p.read_bytes() for p in files)))
        with running(cmd,isolated) as s:
            check("same HOME and settings after restart returns to unconfigured generation 1",snapshot(s,"none")==1)
            api(s,CHAT,{"task":"summary","text":"已断开合成文本"},503,headers=rev(1))
    print(f"PASS {N} session API assertions: atomic two-writer race, stale guards on three modalities, "
          "shared HOME restart, no credentials in status/errors or retained fixture files; zero live model calls.")


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("command",nargs="+");run(a.parse_args().command)
