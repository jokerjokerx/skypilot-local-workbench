#!/usr/bin/env python3
"""Private Linux x86_64 package build: pinned offline .NET inputs, verified tar and local process smoke."""
from __future__ import annotations
import argparse
import gzip
import hashlib
from html.parser import HTMLParser
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import platform
import queue
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from xml.etree import ElementTree as ET
import base64
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
SDK=Path(os.environ.get("SKYPILOT_SDK_DIR", str(HERE.parents[1]/"skypilot-verify-tools/dotnet"))).resolve()
PINS={
    "microsoft.netcore.app.runtime.linux-x64.10.0.16.nupkg":"6a811607ee89e2927046bf0786cf8c8d0acbb884dbd2a6606cac3ad6f0ba234d",
    "microsoft.aspnetcore.app.runtime.linux-x64.10.0.16.nupkg":"644130a97cbfdd3994d37c8bd5fa692200ffb700c72e26093ea94d45a246fd99",
}
APP_PACKAGE_PINS={
    "documentformat.openxml.3.5.1.nupkg":"71375a11a53eeb554005477ce6ca127909aebed474900e92298360b49a68307f",
    "documentformat.openxml.framework.3.5.1.nupkg":"d317d974986a90d8f6de1832a48fb1052d771ea475a37a2f4e3be85c497fa9c5",
    "system.io.packaging.10.0.16.nupkg":"234bb27393fdb480bd6bb7c4a8b50f35f1c7d1f6d7c035a6923919fbbde2869c",
}
OPENXML_LICENSE="ed03ba352313a4ba7019d5bed4bd3218ac17f3e44442a3bb1aaff54dcca9a2bc"
OPENXML_NOTICE="ThirdParty/Office/OpenXML-SDK-LICENSE.txt"
WEB_FILES_BASE=frozenset({"index.html","styles.css","app.js","window-preview.js","preview-mount.js"})
NEW_FOLDER_MODULE="folder-workbooks.mjs"
CORE_WEB_FILES=frozenset({"core-hub.css","core-vision.mjs","core-voice.mjs","core-guided.mjs"})
SESSION_WEB_FILES=frozenset({"core-settings.mjs","core-speak.mjs"})
# Canonical release registry: approved versions only. Never compare strings or
# treat unreviewed future / patch versions as implicitly supported.
RELEASE_ORDER=(
    "0.4.0","0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4",
    "0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9",
    "0.7.0","0.7.1","0.8.0","0.9.0","0.9.1","0.9.2","0.9.3","0.9.4",
    "0.9.5","0.9.6","0.9.7","0.9.8","0.9.9","0.9.10","0.9.11","0.9.12","0.9.13","0.9.14",
)
def release_index(version):
    require(version in RELEASE_ORDER,"unsupported exact workspace release version")
    return RELEASE_ORDER.index(version)

def has_feature(version,introduced):
    """The named release must be reviewed, as must the first release with this capability."""
    return release_index(version)>=release_index(introduced)

def starter_name(version):
    if has_feature(version,"0.9.8"): return "start-skypilot.sh"
    if has_feature(version,"0.9.0"): return "start-skypilot-v090-v097.sh"
    if has_feature(version,"0.8.0"): return "start-skypilot-v080.sh"
    return "start-skypilot-legacy.sh"

# Each capability retains its exact, finite reviewed UI inventory. Future release
# registrations inherit previous gates and must declare additions explicitly.
WEB_ADDITIONS={
    "0.4.1":frozenset({NEW_FOLDER_MODULE}),
    "0.5.0":frozenset({"stock-compare.mjs","local-files.mjs","local-text.mjs","local-text.css","desktop-nav.mjs","desktop-launch.mjs"}),
    "0.5.1":frozenset({"task-palette.mjs","task-palette.css"}),
    "0.5.4":frozenset({"local-receipts.mjs"}),
    "0.8.0":frozenset({"ai-assistant.mjs","ai-assistant.css"}),
    "0.9.0":CORE_WEB_FILES,
    "0.9.1":SESSION_WEB_FILES,
    "0.9.2":frozenset({"core-native-draft.mjs"}),
    "0.9.5":frozenset({"core-document.mjs"}),
    "0.9.6":frozenset({"vision-mask.mjs","quote-locator.mjs"}),
    "0.9.7":frozenset({"core-checklist.mjs","core-checklist-state.mjs"}),
    "0.9.8":frozenset({"provider-route.mjs"}),
    "0.9.13":frozenset({"local-file-label.mjs"}),
}
def web_files(version):
    release_index(version)
    return WEB_FILES_BASE.union(*(names for first,names in WEB_ADDITIONS.items() if has_feature(version,first)))

EXAMPLE="examples/SKYPILOT-合成库存-仅演示.xlsx"
EXAMPLE_PIN="f474178f54b3414307b7e69171a5a883ca0d230a36587757eeae0195eef0ffb5"
NATIVE_DOC="docs/NATIVE-DRAFT.zh-CN.md"
OCR_DOC="docs/LOCAL-OCR.zh-CN.md"
DICTATION_DOC="docs/DICTATION-AND-MODEL-CHECK.zh-CN.md"
DOCUMENT_DOC="docs/DOCX-HANDOFF.zh-CN.md"
DOCUMENT_FIXTURE="examples/assistant-demo/synthetic-meeting-minutes.docx"
DOCUMENT_PIN="15c402366c464f14c7b716dbcf253e88bc576eabffffb20be9ec58390cc5c1c1"
MASK_QUOTE_DOC="docs/IMAGE-MASK-AND-QUOTES.zh-CN.md"
ROUTE_DOC="docs/PROVIDER-PROTOCOLS.zh-CN.md"
PRESENTATION_DOC="docs/PRESENTATION-AND-CHECKLIST.zh-CN.md"
PRESENTATION_FIXTURE="examples/assistant-demo/synthetic-weekly-handoff.pptx"
PRESENTATION_PIN="be9c285985c44d0c238e38ffb9c3a2fa5901d24e57f841ceca0afd66d60362ac"
PRESENTATION_EXPECTED="本周待办\n周五上午核对封面。\n周一整理交班记录。\n\n本周交班记录\n蓝色便签只作演示。"
RELEASE_DOCS={"0.9.2":(NATIVE_DOC,), "0.9.3":(NATIVE_DOC,OCR_DOC,"CHANGELOG.md"),
              "0.9.4":(NATIVE_DOC,OCR_DOC,DICTATION_DOC,"CHANGELOG.md"),
              "0.9.5":(NATIVE_DOC,OCR_DOC,DICTATION_DOC,DOCUMENT_DOC,"CHANGELOG.md"),
              "0.9.6":(NATIVE_DOC,OCR_DOC,DICTATION_DOC,DOCUMENT_DOC,MASK_QUOTE_DOC,"CHANGELOG.md"),
              "0.9.7":(NATIVE_DOC,OCR_DOC,DICTATION_DOC,DOCUMENT_DOC,MASK_QUOTE_DOC,PRESENTATION_DOC,"CHANGELOG.md"),
              "0.9.8":(NATIVE_DOC,OCR_DOC,DICTATION_DOC,DOCUMENT_DOC,MASK_QUOTE_DOC,PRESENTATION_DOC,ROUTE_DOC,"CHANGELOG.md")}
NOTES_DOC="docs/NOTES-HANDOFF.zh-CN.md"
RELEASE_DOCS["0.9.9"]=RELEASE_DOCS["0.9.8"]+(NOTES_DOC,)
CHECKLIST_RESUME_DOC="docs/CHECKLIST-RESUME.zh-CN.md"
RELEASE_ENGINEERING_DOC="docs/RELEASE-ENGINEERING.zh-CN.md"
RELEASE_DOCS["0.9.10"]=RELEASE_DOCS["0.9.9"]+(CHECKLIST_RESUME_DOC,RELEASE_ENGINEERING_DOC)
HANDOVER_DOC="docs/HANDOVER-TXT.zh-CN.md"
RELEASE_DOCS["0.9.11"]=RELEASE_DOCS["0.9.10"]+(HANDOVER_DOC,)
EXCERPT_CHECKLIST_DOC="docs/EXCERPT-TO-CHECKLIST.zh-CN.md"
AI_DRAFT_RESUME_DOC="docs/AI-DRAFT-RESUME.zh-CN.md"
RELEASE_DOCS["0.9.12"]=RELEASE_DOCS["0.9.11"]+(EXCERPT_CHECKLIST_DOC,AI_DRAFT_RESUME_DOC,)
BUILD_INPUTS_DOC="docs/BUILD-INPUTS.zh-CN.md"
RELEASE_DOCS["0.9.13"]=RELEASE_DOCS["0.9.12"]+(BUILD_INPUTS_DOC,)
CONTRIBUTING_DOC="CONTRIBUTING.md"
RELEASE_DOCS["0.9.14"]=RELEASE_DOCS["0.9.13"]+(CONTRIBUTING_DOC,)
CORE_DOCS=("docs/CORE-WORKFLOWS.zh-CN.md","docs/DEMO.md","docs/BETA-VERIFICATION.md","docs/linux-runtime-guide.zh-CN.md","THIRD-PARTY.md")
CORE_FIXTURES={
    "examples/assistant-demo/cover-handoff.png":"84135871252ad5effcba1b7c0e4d986413ba38037e79513c55f15a43d7660602",
    "examples/assistant-demo/voice-note.wav":"8a36a04198f93176b7209ed073e1bcd28a5e93cf3fb7cd95f142650781608ba7",
    "examples/personal-desk-demo/cover-ideas.txt":"e2177b63f72807e71e0319850c58a6522e70a85af73c4468324de7e147edf559",
    "examples/personal-desk-demo/meeting-notes-copy.txt":"0f7341bea61a6e4dd48399c3e6d4a0ee6675c3ab22b1f6ff5abbb9b900c90cfa",
    "examples/personal-desk-demo/meeting-notes.txt":"0f7341bea61a6e4dd48399c3e6d4a0ee6675c3ab22b1f6ff5abbb9b900c90cfa",
    "docs/media/personal-assistant/01-find-duplicate-attachments.png":"c47ed20fd18eb6d9643f07bb38b7b1bfbae621ac87a443037df33da6db995bcc",
    "docs/media/personal-assistant/02-tidy-meeting-notes.png":"141d90e0b3a9696a208e34022cc5da131d1e64c14aad420572bc0b297e3d9e74",
}
LANDING_FIXTURES={
    "docs/media/personal-work/03-reviewed-excerpts-v0.9.12.png":"a718655782c2d600cb2e930d152a7ca099a553ea1473ca8d7ba8baa43be3112c",
    "docs/media/personal-work/04-old-filename.png":"8bacf8a5bea726a92bc028c20099cc26c8df3fc834036ae78e8b806f03bcedd6",
    "docs/media/personal-work/04-new-filename.png":"f6b80059d1004214d2b49295ae0a77f53acf5d9f6b65b40df5c5874391e44743",
}
def release_fixtures(version):
    return {**CORE_FIXTURES, **({DOCUMENT_FIXTURE:DOCUMENT_PIN} if has_feature(version,"0.9.5") else {}),
            **({PRESENTATION_FIXTURE:PRESENTATION_PIN} if has_feature(version,"0.9.7") else {}),
            **(LANDING_FIXTURES if has_feature(version,"0.9.14") else {})}

BROWSER_MEMBERS={"adapter.mjs","manifest.json","observe.mjs","popup.css","popup.html","popup.mjs","session.mjs"}
FRAMEWORK={
    "netcore": "Microsoft.NETCore.App",
    "aspnetcore": "Microsoft.AspNetCore.App",
}
NOTICES={
    "netcore": {"LICENSE.TXT":"cfc21f5e8bd655ae997eec916138b707b1d290b83272c02a95c9f821b8c87310",
                "THIRD-PARTY-NOTICES.TXT":"3f444ebe8821cd7f1ed6c574ac29fff8c5b13424da97f9b72894812b5c390d46"},
    "aspnetcore": {"LICENSE.txt":"cfc21f5e8bd655ae997eec916138b707b1d290b83272c02a95c9f821b8c87310",
                  "THIRD-PARTY-NOTICES.TXT":"52af3d603b6d069e635f8afd08ec44ec01559255b5f3afd161ae9e6fe7e7aa54"},
}
RUNTIME_KEYS={"runtimepack."+name+".Runtime.linux-x64/10.0.16" for name in FRAMEWORK.values()}
ASSEMBLY="SkyPilot.LinuxDesk"
PACKAGE="SkyPilot-Linux-x64"
READY=re.compile(rb"SKYPILOT_READY http://127\.0\.0\.1:([0-9]{1,5})/\r?\n?$")
H=re.compile(r"[0-9a-f]{64}")
STAGE_FILES={".cs",".csproj",".props",".targets",".resx",".json",".css",".js",".mjs",".html",".svg",".txt",".md",".ico",".png",".woff2",".manifest",".xml",".cshtml",".razor"}
SKIPS={".git",".tools",".sandbox",".vs","bin","obj","artifacts","testresults","node_modules","release","dist-tools","__pycache__"}

class Error(Exception): pass
def require(condition,message):
    if not condition: raise Error(message)
def check_registry():
    """Reject incomplete or inconsistent release metadata *before any build*.
    Ordered membership gates are not intended to infer future support.
    """
    require(RELEASE_ORDER and len(set(RELEASE_ORDER))==len(RELEASE_ORDER)
            and all(type(v) is str and re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)",v) for v in RELEASE_ORDER)
            and tuple(sorted(RELEASE_ORDER,key=lambda v:tuple(map(int,v.split(".")))))==RELEASE_ORDER,
            "invalid exact release registry")
    require(set(WEB_ADDITIONS)<=set(RELEASE_ORDER),"web addition has unreviewed version")
    seen=set(WEB_FILES_BASE)
    for version in RELEASE_ORDER:
        new=WEB_ADDITIONS.get(version,frozenset())
        require(not (seen & set(new)) and all(type(n) is str and n==PurePosixPath(n).name and n not in ("",".","..") for n in new),
                "duplicate or invalid web addition")
        seen.update(new)
    # As of 0.9.2 each explicitly supported version must name its release docs;
    # a registry entry without any docs would omit the previous reviewed guides.
    require(set(RELEASE_DOCS)==set(RELEASE_ORDER[release_index("0.9.2"):]),"missing or unreviewed release guide entry")
    prior=set()
    for version in RELEASE_ORDER[release_index("0.9.2"):]:
        docs=RELEASE_DOCS[version]
        require(len(set(docs))==len(docs) and prior<=set(docs),"release guide set dropped historical guide or contains duplicates")
        prior=set(docs)
def sha(b): return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest() if hasattr(hashlib,"file_digest") else sha(f.read())
def strict_json(path):
    def unique(pairs):
        result={}
        for k,v in pairs:
            require(k not in result,"duplicate JSON declaration")
            result[k]=v
        return result
    def finite(value): raise Error("non-finite JSON value")
    return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique,parse_constant=finite)
def save(path, content):
    with path.open("x",encoding="utf-8",newline="\n") as f: f.write(content)
def save_json(p,content): save(p,json.dumps(content,sort_keys=True,ensure_ascii=False,indent=2)+"\n")
def doctor():
    require(platform.system()=="Linux" and platform.machine()=="x86_64","build verification requires glibc Linux x86_64")
    require(platform.libc_ver()[0]=="glibc","musl and other C libraries are not in scope")
    require(os.geteuid()!=0,"build/launch does not require root")
    require(shutil.which("readelf") is not None,"readelf required for build verification")

def relative(s):
    require(isinstance(s,str) and 0<len(s)<=512 and "\\" not in s and all(x not in ("",".","..") for x in s.split("/"))
            and not any(ord(c)<32 or ord(c)==127 for c in s),"unsafe payload path")
    return s
def regular(p,dir=False):
    p=p.absolute()
    for sub in [*reversed(p.parents),p]:
        md=sub.lstat().st_mode
        require(not stat.S_ISLNK(md),"unexpected symlink")
    require((p.is_dir() if dir else p.is_file()),"not a regular "+("directory" if dir else "file"))
    return p.resolve(strict=True)
def inventory(root):
    root=regular(root,True); found={}; folded=set()
    for d,ds,fs in os.walk(root,followlinks=False):
        for n in ds+fs:
            p=Path(d)/n;r=relative(p.relative_to(root).as_posix())
            require(r.casefold() not in folded,"ambiguous file path"); folded.add(r.casefold())
            regular(p,n in ds)
            if n in fs: found[r]=p
            require(len(folded)<=8192,"too many files")
    return found
def write_hashes(dest,hashes):
    save(dest,"".join(f"{hashes[n]}  {n}\n" for n in sorted(hashes)))
def read_hashes(p):
    require(p.stat().st_size<2<<20,"oversized manifest")
    return parse_hashes(p.read_bytes())
def parse_hashes(data):
    result={}; folded=set()
    require(len(data)<2<<20,"oversized manifest")
    for row in data.decode("utf-8").splitlines():
        k,sep,n=row.partition("  ")
        require(H.fullmatch(k) and sep and relative(n).casefold() not in folded,"bad manifest row")
        result[n]=k;folded.add(n.casefold())
    require(0<len(result)<=8192,"empty or excessive manifest")
    return result
def input_feed():
    # A local, fully pinned flat directory, never a URL or an extra restore source.
    p=Path(os.environ.get("SKYPILOT_OFFLINE_INPUT_DIR",str(HERE/"input")))
    require(p.is_absolute(),"offline input directory must be absolute")
    return regular(p,True)

def runtime_input(*,license_dir=None):
    feed=input_feed()
    require({p.name for p in feed.iterdir()}==set(PINS)|set(APP_PACKAGE_PINS),"offline source inventory differs")
    for p,h in APP_PACKAGE_PINS.items():
        require(digest(regular(feed/p))==h,"offline application dependency digest differs")
    info={}
    for pack,expected in PINS.items():
        p=regular(feed/pack)
        require(digest(p)==expected,"Microsoft package pin mismatch")
        short="aspnetcore" if ".aspnetcore." in pack else "netcore";fw=FRAMEWORK[short]
        with ZipFile(p) as z:
            all_entries=z.namelist(); require(len(set(all_entries))==len(all_entries) and ".signature.p7s" in all_entries,
                                            "unexpected Microsoft nupkg layout")
            nuspec=[n for n in all_entries if n.lower().endswith(".nuspec") and "/" not in n]
            require(len(nuspec)==1,"missing package metadata")
            xml=ET.fromstring(z.read(nuspec[0]))
            require(xml.findtext("{*}metadata/{*}id")==fw+".Runtime.linux-x64" and xml.findtext("{*}metadata/{*}version")=="10.0.16",
                    "Microsoft nupkg identity differs")
            count=0
            for entry in all_entries:
                if not entry.startswith(("runtimes/linux-x64/native/","runtimes/linux-x64/lib/net10.0/")):continue
                name=PurePosixPath(entry).name
                p=SDK/"host/fxr/10.0.16"/name if name=="libhostfxr.so" else SDK/"shared"/fw/"10.0.16"/name
                require(p.is_file() and sha(z.read(entry))==digest(p),"runtime differs from independently installed SDK: "+fw+"/"+name)
                count+=1
            require(count==(189 if short=="netcore" else 143),"unexpected runtime asset count")
            notices={}
            for n,h in NOTICES[short].items():
                b=z.read(n);require(sha(b)==h,"original license/notice digest differs")
                notices[n]=h
                if license_dir is not None:
                    out=license_dir/f"{fw}-{n}"
                    with out.open("xb") as f: f.write(b)
            info[fw]={"package":pack,"sha256":expected,"sdkAssetsByteMatched":count,"notices":notices}
    return info

def buildenv(work):
    env={k:os.environ[k] for k in ("PATH","LANG","LC_ALL") if k in os.environ}
    for name,sub in (("HOME","home"),("XDG_DATA_HOME","xdg-data"),("XDG_CACHE_HOME","xdg-cache"),("XDG_CONFIG_HOME","xdg-config"),("DOTNET_CLI_HOME","dotnet-home"),("NUGET_PACKAGES","nuget"),("NUGET_HTTP_CACHE_PATH","nuget-http"),("TMPDIR","temp")):
        d=work/sub;d.mkdir(parents=True,exist_ok=True);env[name]=str(d)
    env.update(DOTNET_GENERATE_ASPNET_CERTIFICATE="false",DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1",
               DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1",MSBUILDDISABLENODEREUSE="1",NUGET_CERT_REVOCATION_MODE="offline")
    return env
MIN_BUILD_FREE_BYTES=1<<30
MIN_DELIVERY_FREE_BYTES=128<<20
def loopback_only():
    """Observe the current interface namespace alone; never alter host networking."""
    try:
        lines=Path("/proc/net/dev").read_text(encoding="ascii").splitlines()[2:]
        interfaces={line.split(":",1)[0].strip() for line in lines if ":" in line}
        return interfaces=={"lo"}
    except (OSError,UnicodeError):
        return False

def loopback_usable():
    """Use one ephemeral 127.0.0.1 socket pair owned entirely by this check."""
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
            server.settimeout(2)
            server.bind(("127.0.0.1",0));server.listen(1)
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as client:
                client.settimeout(2);client.connect(server.getsockname());client.sendall(b"X")
                conn,_=server.accept()
                with conn:
                    conn.settimeout(2)
                    return conn.recv(1)==b"X"
    except OSError:
        return False

def preflight(*,release_tests=True,external=False):
    """Check pinned local inputs and prerequisites before a build stage exists.
    No package is downloaded or installed. A green result is not a build,
    runtime, browser or provider test.
    """
    doctor()
    exe=SDK/"dotnet"
    require(exe.is_file() and os.access(exe,os.X_OK),"configured .NET SDK dotnet is missing or not executable; set SKYPILOT_SDK_DIR")
    elf=shutil.which("readelf")
    require(elf is not None,"GNU readelf is required before build")
    node=shutil.which("node") if release_tests else None
    if release_tests:
        require(node is not None,"node 20+ is required for release fixture tests")
        require(loopback_only(),"release fixture checks require an existing namespace with only loopback; no networking changed")
        require(loopback_usable(),"loopback IPv4 TCP fixture connection failed; no networking changed")
    parent=regular(Path("/tmp") if external else HERE,True)
    free=shutil.disk_usage(parent).free
    require(free>=MIN_BUILD_FREE_BYTES,"insufficient free space for local build (need at least 1 GiB in selected scratch filesystem)")
    delivery_free=shutil.disk_usage(regular(HERE,True)).free if external else free
    require(delivery_free>=MIN_DELIVERY_FREE_BYTES,"delivery filesystem has insufficient free space (need at least 128 MiB for output copy)")
    with tempfile.TemporaryDirectory(prefix=".preflight-",dir=parent) as name:
        scratch=Path(name)
        pinned=scratch/"global.json"
        save_json(pinned,{"sdk":{"version":"10.0.405","rollForward":"disable","allowPrerelease":False}})
        env=buildenv(scratch)
        def version_of(command,label):
            try:
                result=subprocess.run([str(command),"--version"],cwd=scratch,env=env,capture_output=True,check=True,timeout=20)
                return result.stdout.decode("utf-8",errors="strict").strip()
            except (OSError,UnicodeError,subprocess.SubprocessError):
                raise Error(label+" version check failed") from None
        sdk_version=version_of(exe,".NET SDK")
        require(sdk_version=="10.0.405","configured .NET SDK version differs; expected exact 10.0.405")
        elf_version=version_of(elf,"readelf")
        require(elf_version.startswith("GNU readelf"),"configured readelf is not GNU readelf")
        node_version="NOT_REQUIRED"
        if release_tests:
            reported=version_of(node,"node")
            match=re.fullmatch(r"v([0-9]+)\.([0-9]+)\.([0-9]+)",reported)
            require(match and int(match[1])>=20,"node 20+ stable version required for release fixtures")
            node_version=reported[1:]
    # Check exact feed inventory, each fixed digest and runtime assets byte-
    # matched to the SDK just as the later package phase does. Keep that
    # independent second gate (including original notices).
    runtime=runtime_input()
    return {"scope":"PREREQUISITES_ONLY","sdk":sdk_version,"node":node_version,
            "gnuReadelf":True,"loopbackOnly":True if release_tests else "NOT_REQUIRED",
            "loopbackUsable":True if release_tests else "NOT_REQUIRED",
            "minimumScratchFreeBytes":MIN_BUILD_FREE_BYTES,"scratchFreeBytes":free,
            "minimumDeliveryFreeBytes":MIN_DELIVERY_FREE_BYTES,"deliveryFreeBytes":delivery_free,
            "runtimeInputs":runtime,"build":"NOT_RUN","browser":"NOT_RUN","remoteModelCalls":0}

def copy_source(root,staged,version,web_pins=None):
    root=regular(root,True)
    required=root/"app"/(ASSEMBLY+".csproj"); require(required.is_file(),"waiting for authored LinuxDesk project")
    require(not (root/"Directory.Build.rsp").exists() and not (root/"NuGet.Config").exists(),"unreviewed source default build/config settings")
    in_files={}
    scopes=("app","src/Office","src/Browser","src/Compare","web") if has_feature(version,"0.5.0") else ("app","src/Office","src/Browser","web")
    for base in scopes:
        regular(root/base,True)
        for parent,ds,fs in os.walk(root/base,followlinks=False):
            keep=[n for n in ds if not n.startswith(".") and n.lower() not in SKIPS|{"work","evidence","tests"}]
            for n in keep:regular(Path(parent)/n,True)
            ds[:]=keep
            for n in fs:
                p=Path(parent)/n
                if n.startswith(".") or n=="packages.rid.lock.json":continue
                r=relative(p.relative_to(root).as_posix())
                require(p.suffix.lower() in STAGE_FILES,"unexpected authored app extension: "+r)
                in_files[r]=regular(p)
    if has_feature(version,"0.9.0"):
        require({n for n in in_files if n.startswith("web/")}=={"web/"+f for f in web_files(version)},
                f"unexpected source web asset outside exact {version} release inventory")
    for n in ("README.md",EXAMPLE,*("web/"+f for f in web_files(version)),"src/Office/notices/OpenXML-SDK-LICENSE.txt",
              "launcher/run-skypilot","launcher/SkyPilot.desktop","launcher/CAPABILITIES.zh-CN.md","browser/README.md",*("browser/extension/"+q for q in BROWSER_MEMBERS)):
        in_files[n]=regular(root/n)
    if has_feature(version,"0.5.2"):
        n="launcher/menu-registration.py";in_files[n]=regular(root/n)
    if has_feature(version,"0.8.0"):
        n="docs/AI-ASSISTANT.zh-CN.md";in_files[n]=regular(root/n)
    if has_feature(version,"0.9.0"):
        for n in (*CORE_DOCS,*RELEASE_DOCS.get(version,()),*release_fixtures(version)):
            in_files[n]=regular(root/n)
        require(all(digest(in_files[n])==h for n,h in release_fixtures(version).items()),"unapproved core demo material")
    require(digest(in_files[EXAMPLE])==EXAMPLE_PIN,"unexpected example workbook digest")
    require(digest(in_files["src/Office/notices/OpenXML-SDK-LICENSE.txt"])==OPENXML_LICENSE,"authored OpenXML license differs")
    for n in ("global.json","Directory.Build.props","Directory.Packages.props","Directory.Build.targets"):
        if (root/n).exists(): in_files[n]=regular(root/n)
    require(len(in_files)>2,"incomplete application sources")
    hashes={}
    for n,p in sorted(in_files.items()):
        require(p.stat().st_size<=8<<20,"unexpectedly large authored file")
        q=staged/n;q.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,q); hashes[n]=digest(q)
    project=ET.parse(staged/"app"/(ASSEMBLY+".csproj"))
    require({n.text for n in project.findall(".//Version")}=={version},"authored assembly release version differs")
    if web_pins is not None:
        require(set(web_pins)=={"web/"+f for f in web_files(version)},"web manifest does not cover exact version assets")
        require(all(hashes[n]==digest(in_files[n])==h for n,h in web_pins.items()),"final web pins differ from copied source; no build")
    sdk_file=staged/"global.json"
    if not sdk_file.exists():save_json(sdk_file,{"sdk":{"version":"10.0.405","rollForward":"disable","allowPrerelease":False}})
    else:
        sdkinfo=json.loads(sdk_file.read_text())["sdk"]
        require(sdkinfo["version"]=="10.0.405" and sdkinfo.get("rollForward")=="disable","SDK source pin differs")
    return hashes
def publish(work,staged,folder):
    exe=SDK/"dotnet"; env=buildenv(work)
    cfg=work/"NuGet.Config"; root=ET.Element("configuration")
    for k in ("packageSources","auditSources","fallbackPackageFolders"):
        part=ET.SubElement(root,k);ET.SubElement(part,"clear")
        if k=="packageSources": ET.SubElement(part,"add",key="pinned-linux-packages",value=str(input_feed()))
    ET.ElementTree(root).write(cfg,encoding="utf-8",xml_declaration=True)
    sdk=subprocess.run([str(exe),"--version"],cwd=staged,env=env,capture_output=True,check=True,timeout=20)
    require(sdk.stdout.strip()==b"10.0.405","installed official SDK pin differs")
    argv=[str(exe),"publish",str(staged/"app"/(ASSEMBLY+".csproj")),"--configuration","Release","--runtime","linux-x64","--self-contained","true","--output",str(folder),
          "--nologo","--disable-build-servers","-m:1","-nodeReuse:false","-p:UseSharedCompilation=false","-p:TargetLatestRuntimePatch=true",
          "-p:DebugSymbols=false","-p:DebugType=None","-p:PublishTrimmed=false","-p:PublishSingleFile=false","-p:PublishReadyToRun=false",
          "-p:ContinuousIntegrationBuild=true","-p:NuGetLockFilePath=packages.rid.lock.json","-p:NuGetAudit=false","-p:RestoreIgnoreFailedSources=false",
          "-p:RestoreDisableParallel=true",f"-p:RestoreConfigFile={cfg}",f"-p:PathMap={staged}=/_/SkyPilot"]
    with (work/"publish.log").open("xb") as f:
        check=subprocess.run(argv,cwd=staged,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=300)
    require(check.returncode==0,"offline publish failed; see this run's publish.log")

def static_html(path,version="0.4.0"):
    """Check the shipped page contract, never evaluate JS or start a browser."""
    class Inventory(HTMLParser):
        ids=set()
        session=0
        scripts=set()
        documentGoals=0
        styles=set()
        routeSelect=False
        routeOptions=[]
        checklistSections=0
        checklistLinks=0
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            require(len(a)==len(attrs),"duplicate attribute in shipped page")
            if tag=="button" and a.get("data-core-example")=="document":self.documentGoals+=1
            if tag=="select":self.routeSelect=a.get("id")=="ms-protocol"
            if self.routeSelect and tag=="option":self.routeOptions.append((a.get("value"),"selected" in a))
            if tag=="section" and a.get("id")=="core-checklist":self.checklistSections+=1
            if tag=="a" and a.get("href")=="#core-checklist":self.checklistLinks+=1
            if "id" in a:
                require(a["id"] not in self.ids,"duplicate shipped UI id")
                self.ids.add(a["id"])
            if tag=="meta" and a.get("name")=="skypilot-session":
                self.session+=1
                require(a.get("content")=="__SKYPILOT_SESSION__","HTML bootstrap placeholder differs")
            if tag=="script" and "src" in a:
                q=a["src"];require(q.startswith("/") and q[1:] in web_files(version),"non-bundled script reference")
                require(q not in self.scripts,"duplicate script import");self.scripts.add(q)
            if tag=="link" and a.get("rel")=="stylesheet":
                q=a.get("href","");require(q.startswith("/") and q[1:] in web_files(version),"non-bundled stylesheet reference")
                require(q not in self.styles,"duplicate stylesheet import");self.styles.add(q)
        def handle_endtag(self,tag):
            if tag=="select":self.routeSelect=False
    parser=Inventory();parser.feed(path.read_text(encoding="utf-8"));parser.close()
    require(parser.session==1 and "/app.js" in parser.scripts and "/styles.css" in parser.styles,
            "missing unique session bootstrap or packaged UI resource")
    if has_feature(version,"0.4.1"):
        require("folder-workbooks" in parser.ids and len(parser.ids)>53,"new folder panel missing")
    if has_feature(version,"0.5.0"):
        require({"desktop-apps","local-files","local-text","stock-compare","window-preview"}<=parser.ids,"workbench panels missing")
    if has_feature(version,"0.8.0"):
        require({"ai-assistant","ai-review","ai-confirm","ai-output"}<=parser.ids and "/ai-assistant.mjs" in parser.scripts and "/ai-assistant.css" in parser.styles,"missing AI workflow or bundled AI transport UI")
    if has_feature(version,"0.9.0"):
        require({"core-guided","core-goal","core-plan","core-vision","core-voice"}<=parser.ids and
                {"/core-vision.mjs","/core-voice.mjs","/core-guided.mjs"}<=parser.scripts
                and "/core-hub.css" in parser.styles,"missing core task/vision/voice workflow or resources")
    if has_feature(version,"0.9.1"):
        require({"/core-settings.mjs","/core-speak.mjs"}<=parser.scripts,
                "missing session configuration or local read-aloud resource")
    if has_feature(version,"0.9.2"):
        require("/core-native-draft.mjs" in parser.scripts,"missing native draft handoff resource")
    if has_feature(version,"0.9.5"):
        require({"core-document-wrap","core-document"}<=parser.ids and parser.documentGoals==1
                and "/core-document.mjs" in parser.scripts,"missing or ambiguous DOCX goal, panel or document workflow script")
    if has_feature(version,"0.9.6"):
        require({"ai-evidence","ai-evidence-origin","ai-evidence-query","ai-evidence-selection","ai-evidence-check","ai-evidence-state",
                 "ai-evidence-options","ai-evidence-source"}<=parser.ids,"missing quote verification controls")
    if has_feature(version,"0.9.7"):
        require(parser.checklistSections==1 and parser.checklistLinks>=1 and "/core-checklist.mjs" in parser.scripts,
                "missing checklist panel, navigation or module")
    if has_feature(version,"0.9.8"):
        require({"ms-protocol","ms-protocol-preview"}<=parser.ids and parser.routeOptions==[("chat-completions",True),("responses",False)],"missing explicit provider protocol selector or review")
    return {"uniqueHtmlIds":len(parser.ids),"localScriptUrls":sorted(parser.scripts),"localCssUrls":sorted(parser.styles)}

def reviewed_helper_imports(folder,version="0.9.6"):
    # The new helpers must be referenced by the relevant shipped module, not just listed in the archive.
    # These static checks are separate from the packaged JS helper tests and full UI acceptance.
    specs=(("core-vision.mjs","vision-mask.mjs",r"\bimport\s*\(\s*['\"]\./vision-mask\.mjs['\"]\s*\)"),
           ("ai-assistant.mjs","quote-locator.mjs",r"(?m)^\s*import\s*\{[^;{}]+\}\s*from\s*['\"]\./quote-locator\.mjs['\"]"))
    if has_feature(version,"0.9.7"):
        specs+=(("core-checklist.mjs","core-checklist-state.mjs",r"""(?m)^\s*import\s*\{[^;{}]+\}\s*from\s*['"]\./core-checklist-state\.mjs['"]"""),)
        check=regular(folder/"core-checklist.mjs").read_text(encoding="utf-8")
        require(re.search(r"""\bmountChecklist\(document\.getElementById\(['"]core-checklist['"]\)\)""",check),
                "checklist module does not mount its local panel")
    result={}
    for parent,helper,pattern in specs:
        src=regular(folder/parent).read_text(encoding="utf-8")
        require(regular(folder/helper).stat().st_size>0 and re.search(pattern,src) is not None,
                "missing local helper import: "+parent+" -> "+helper)
        result[parent]=helper
    return result

def check_route_imports(folder):
    require(regular(folder/"provider-route.mjs").stat().st_size>0,"missing reviewed provider route module")
    parents=("core-settings.mjs","ai-assistant.mjs","core-vision.mjs","core-voice.mjs")
    for parent in parents:
        require(re.search(r"""(?m)^\s*import\s*\{[^;{}]+\}\s*from\s*['"]\./provider-route\.mjs['"]""",regular(folder/parent).read_text()),
                "missing reviewed provider route import: "+parent)
    return list(parents)

def check_snapshot_imports(folder):
    """Verify explicitly mounted snapshot helpers (byte-level gate, not GUI certification)."""
    ui=regular(folder/"core-checklist.mjs").read_text(encoding="utf-8")
    state=regular(folder/"core-checklist-state.mjs").read_text(encoding="utf-8")
    imports=re.findall(r"""(?m)^\s*import\s*\{([^;{}]+)\}\s*from\s*['"]\./core-checklist-state\.mjs['"]""",ui)
    require(len(imports)==1,"missing exact checklist snapshot state import")
    names={n.strip() for n in imports[0].split(",")}
    expected=("exportChecklistSnapshot","previewChecklistRestore","confirmChecklistRestore")
    for name in expected:
        require(name in names and re.search(r"\bexport\s+function\s+"+name+r"\s*\(",state)
                and re.search(r"\b"+name+r"\s*\(",ui),"missing checklist snapshot function: "+name)
    return list(expected)

def check_handover_download(folder):
    module=regular(folder/"core-document.mjs").read_text(encoding="utf-8")
    require(re.search(r"\bexport\s+function\s+reviewedHandoverDownload\s*\(",module)
            and re.search(r"""\bbtn\(\s*clipReview\s*,\s*['"]clips-download['"]""",module)
            and len(re.findall(r"\breviewedHandoverDownload\s*\(",module))>=2,
            "missing reviewed handover download helper or control")
    return "reviewedHandoverDownload"

def check_excerpt_handoff(folder):
    state=regular(folder/"core-checklist-state.mjs").read_text(encoding="utf-8")
    doc=regular(folder/"core-document.mjs").read_text(encoding="utf-8")
    checklist=regular(folder/"core-checklist.mjs").read_text(encoding="utf-8")
    for module,name in ((doc,"selectedExcerptDraft"),(checklist,"previewExcerptInput")):
        imports=re.findall(r"""(?m)^\s*import\s*\{([^;{}]+)\}\s*from\s*['"]\./core-checklist-state\.mjs['"]""",module)
        require(len(imports)==1 and name in {n.strip() for n in imports[0].split(",")}
                and re.search(r"\bexport\s+function\s+"+name+r"\s*\(",state),"missing excerpt checklist helper: "+name)
    require(re.search(r"""\bbtn\(\s*taskReview\s*,\s*['"]tasks-handoff['"]""",doc)
            and re.search(r"""\bCustomEvent\(\s*['"]skypilot:checklist-input['"]""",doc)
            and re.search(r"""\bon\(\s*doc\s*,\s*['"]skypilot:checklist-input['"]""",checklist),
            "missing excerpt checklist handoff control or explicit local event")
    return ["selectedExcerptDraft","previewExcerptInput"]

def check_ai_draft_backup(folder):
    module=regular(folder/"ai-assistant.mjs").read_text(encoding="utf-8")
    expected=("prepareDraftBackup","readDraftBackup")
    for name in expected:
        require(re.search(r"\bexport\s+function\s+"+name+r"\s*\(",module)
                and len(re.findall(r"\b"+name+r"\s*\(",module))>=2,"missing AI draft backup helper: "+name)
    require(re.search(r"""\broot\.id\s*=\s*['"]adb-panel['"]""",module)
            and re.search(r"""\bbtn\(\s*rr\.box\s*,\s*['"]restore-confirm['"]""",module)
            and re.search(r"\bconst\s+backupUi\s*=\s*installDraftBackup\(",module),
            "missing AI draft backup mounting or confirmation control")
    return list(expected)

def check_file_label_imports(folder):
    helper=regular(folder/"local-file-label.mjs").read_text(encoding="utf-8")
    require(re.search(r"\bexport\s+function\s+localFileLabel\s*\(",helper),"missing local file label helper")
    parents=("core-document.mjs","core-checklist.mjs","ai-assistant.mjs")
    for name in parents:
        module=regular(folder/name).read_text(encoding="utf-8")
        require(re.search(r"""(?m)^\s*import\s*\{\s*localFileLabel\s*\}\s*from\s*['"]\./local-file-label\.mjs['"]""",module)
                and re.search(r"\blocalFileLabel\s*\(",module),"missing shared local file label import or invocation: "+name)
    return list(parents)

def expected_route_status(record,provider,protocol,prefix="https://provider.invalid:8443/teams/demo/v1",audio=True):
    remote=provider=="remote"
    require(not remote or protocol in ("chat-completions","responses"),"unsupported test protocol")
    expected={"protocol":protocol if remote else "",
              "inferenceUrl":prefix+("/responses" if protocol=="responses" else "/chat/completions") if remote else "",
              "audioUrl":prefix+"/audio/transcriptions" if remote and audio else ""}
    require(all(k in record and record[k]==v for k,v in expected.items()),
            "public status does not match exact prefix, protocol, operation or closed state")
    return expected

def static_app(folder,*,require_web,version="0.4.0"):
    release_index(version)
    fs=inventory(folder)
    needed={ASSEMBLY,ASSEMBLY+".dll",ASSEMBLY+".deps.json",ASSEMBLY+".runtimeconfig.json",
            "libcoreclr.so","libhostfxr.so","libhostpolicy.so","System.Private.CoreLib.dll","Microsoft.AspNetCore.Hosting.dll","Microsoft.AspNetCore.Server.Kestrel.Core.dll"}
    require(needed<=fs.keys() and all(fs[n].stat().st_size>0 for n in needed),"incomplete self-contained app")
    require(not any(n.lower().endswith(".pdb") for n in fs),"unplanned debug files")
    html=None
    if require_web:
        require(set(n.split("/",1)[1] for n in fs if n.startswith("web/"))==web_files(version) and OPENXML_NOTICE in fs,"packaged browser UI assets/license absent")
        require(digest(fs[OPENXML_NOTICE])==OPENXML_LICENSE,"packaged OpenXML license differs")
        html=static_html(fs["web/index.html"],version)
        if has_feature(version,"0.9.6"): html["reviewedHelperImports"]=reviewed_helper_imports(folder/"web",version)
        if has_feature(version,"0.9.8"):html["approvedProviderRouteImports"]=check_route_imports(folder/"web")
        if has_feature(version,"0.9.10"):html["approvedChecklistSnapshotImports"]=check_snapshot_imports(folder/"web")
        if has_feature(version,"0.9.11"):html["approvedHandoverDownload"]=check_handover_download(folder/"web")
        if has_feature(version,"0.9.12"):
            html["approvedExcerptChecklist"]=check_excerpt_handoff(folder/"web")
            html["approvedAiDraftBackup"]=check_ai_draft_backup(folder/"web")
        if has_feature(version,"0.9.13"):html["approvedLocalFileLabels"]=check_file_label_imports(folder/"web")
    runtime=strict_json(fs[ASSEMBLY+".runtimeconfig.json"])["runtimeOptions"]
    require(runtime.get("tfm")=="net10.0" and "frameworks" not in runtime and "framework" not in runtime
            and {x["name"]:x["version"] for x in runtime["includedFrameworks"]}=={n:"10.0.16" for n in FRAMEWORK.values()},"external or incorrect runtime configuration")
    deps=strict_json(fs[ASSEMBLY+".deps.json"])
    rid=deps["runtimeTarget"]["name"]; targets=deps["targets"][rid]
    require(rid==".NETCoreApp,Version=v10.0/linux-x64" and RUNTIME_KEYS<=targets.keys(),"runtime pack dependencies absent")
    if require_web:
        identity=ASSEMBLY+"/"+version
        require(identity in targets and identity in deps["libraries"] and
                (ASSEMBLY+".dll") in targets[identity]["runtime"],"compiled product version/assembly metadata differs")
    for mod in targets.values():
        for kind in ("runtime","native","resources"):
            for name in mod.get(kind,{}):
                rel=relative(name); parts=rel.split("/")
                candidates={rel,parts[-1],"/".join(parts[-2:])}
                require(any(n in fs and fs[n].stat().st_size>0 for n in candidates),"declared dependency file absent: "+name)
    def info(p,*flags):
        env={"PATH":"/usr/bin:/bin","LANG":"C"}
        r=subprocess.run(["readelf",*flags,str(p)],env=env,text=True,capture_output=True,timeout=10)
        require(r.returncode==0,"invalid packaged ELF")
        return r.stdout
    native=[n for n in fs if n==ASSEMBLY or n.endswith(".so")]
    glibc=set(); system_needed=set();interpreter=None
    for n in sorted(native):
        details=info(fs[n],"-h","-l","-d","-V")
        require("ELF64" in details and "Advanced Micro Devices X86-64" in details,"ELF architecture differs: "+n)
        require("RPATH" not in details and not re.search(r"RUNPATH.*\[(?!\$ORIGIN(?:/[^\]]*)?\])",details),"unexpected ELF runtime search path")
        if n==ASSEMBLY:
            m=re.search(r"Requesting program interpreter: ([^\]]+)",details)
            require(m and m[1]=="/lib64/ld-linux-x86-64.so.2","unexpected apphost interpreter")
            interpreter=m[1]
        for x in re.findall(r"Shared library: \[([^\]]+)\]",details):
            if x not in fs:system_needed.add(x)
        glibc.update(tuple(map(int,x.split("."))) for x in re.findall(r"GLIBC_([0-9]+(?:\.[0-9]+)+)",details))
    return {"apphost":"ELF64 x86-64","interpreter":interpreter,"nativeELFCount":len(native),"frameworks":runtime["includedFrameworks"],
            "html":html,"nativeSystemDtNeeded":sorted(system_needed),"maxImportedGlibcSymbolVersion":".".join(map(str,max(glibc))),"appFiles":len(fs)}

def static_extension(folder):
    f=inventory(folder)
    require(set(f)==BROWSER_MEMBERS,"extension layout differs")
    m=strict_json(f["manifest.json"])
    require(m["manifest_version"]==3 and m.get("minimum_chrome_version")=="106"
            and type(m["permissions"]) is list and sorted(m["permissions"])==["activeTab","scripting"]
            and m["action"]["default_popup"]=="popup.html"
            and not any(k in m for k in ("host_permissions","optional_host_permissions","optional_permissions","content_scripts",
                                          "background","externally_connectable","web_accessible_resources","update_url")),
            "extension broader than reviewed scope")
    csp=m["content_security_policy"]["extension_pages"]
    need={}
    for section in csp.split(";"):
        if not section.strip():continue
        k,*values=section.split()
        require(k not in need,"duplicate extension CSP directive")
        need[k]=values
    require(need=={"default-src":["'none'"],"script-src":["'self'"],"style-src":["'self'"],
                   "object-src":["'none'"],"base-uri":["'none'"],"connect-src":["'none'"]},
            "extension CSP differs from reviewed scope")
    return {n:digest(p) for n,p in sorted(f.items())}

def tar_dist(root,dest):
    files=inventory(root)
    with dest.open("xb") as raw,gzip.GzipFile(filename="",mode="wb",mtime=0,fileobj=raw,compresslevel=9) as zipped,tarfile.open(fileobj=zipped,mode="w",format=tarfile.PAX_FORMAT) as tf:
        dirs={PACKAGE}
        for r in files:
            for p in PurePosixPath(r).parents:
                if str(p)!=".":dirs.add(PACKAGE+"/"+str(p))
        for d in sorted(dirs):
            info=tarfile.TarInfo(d);info.type=tarfile.DIRTYPE;info.mode=0o755;tf.addfile(info)
        exe={"start-skypilot.sh","run-skypilot","app/"+ASSEMBLY}
        for r,p in sorted(files.items()):
            info=tarfile.TarInfo(PACKAGE+"/"+r);info.mode=0o755 if r in exe else 0o644
            info.size=p.stat().st_size
            with p.open("rb") as f: tf.addfile(info,f)

def unpack_verify(archive,dest,inner_pin):
    dest.mkdir()
    with tarfile.open(archive,"r:gz") as tf:
        members=tf.getmembers(); names=set()
        require(0<len(members)<=8192,"invalid archive inventory")
        for m in members:
            n=relative(m.name); require(n not in names,"duplicate archive path");names.add(n)
            require((n==PACKAGE or n.startswith(PACKAGE+"/")) and (m.isfile() or m.isdir()),"unsafe archive member")
            require(0<=m.size<=512<<20 and m.mode in (0o644,0o755),"unsafe tar entry mode or size")
        for m in members:
            p=dest/m.name
            if m.isdir():p.mkdir(exist_ok=True,parents=True);continue
            p.parent.mkdir(parents=True,exist_ok=True)
            with tf.extractfile(m) as f,p.open("xb") as to:shutil.copyfileobj(f,to)
            p.chmod(m.mode)
    root=dest/PACKAGE; check_manifest(root,inner_pin)
    require(stat.S_IMODE((root/"start-skypilot.sh").stat().st_mode)==0o755 and stat.S_IMODE((root/"app"/ASSEMBLY).stat().st_mode)==0o755,
            "launcher/ELF permissions lost on extraction")
    return root
def check_manifest(root,inner_pin):
    files=inventory(root); mf=files.pop("SHA256SUMS.txt")
    require(digest(mf)==inner_pin,"inner integrity manifest changed")
    expected=read_hashes(mf)
    require(set(files)==set(expected),"sealed package inventory differs")
    for r,p in files.items(): require(digest(p)==expected[r],"sealed payload bytes differ: "+r)

def owned_listeners(pid):
    """Read Linux kernel TCP evidence only for this harness's directly owned PID."""
    me=Path("/proc")/str(pid)
    own=set()
    for fd in (me/"fd").iterdir():
        try:link=os.readlink(fd)
        except FileNotFoundError:continue
        m=re.fullmatch(r"socket:\[([0-9]+)\]",link)
        if m:own.add(m[1])
    bound=[]
    for kind in ("tcp","tcp6"):
        for row in (me/"net"/kind).read_text(encoding="ascii").splitlines()[1:]:
            details=row.split()
            if len(details)>9 and details[3]=="0A" and details[9] in own:
                bound.append((kind,details[1].upper()))
    return sorted(bound)

def verify_system_ocr_not_bundled(paths):
    for path in paths:
        leaf=PurePosixPath(path).name.lower()
        require(not (leaf.endswith(".traineddata") or leaf in ("tesseract","tesseract.exe","prlimit") or
                     leaf.startswith(("libtesseract.so","libleptonica.so","liblept.so"))),
                "unexpected bundled system OCR component")

def check_dictation_policy(policy, main):
    """Check the actual shipped header; this is not a microphone or recognizer test."""
    pairs=[part.strip().split("=",1) for part in policy.split(",")]
    require(all(len(pair)==2 for pair in pairs), "malformed Permissions-Policy")
    settings={key.strip():value.strip() for key,value in pairs}
    require(len(settings)==len(pairs), "duplicate Permissions-Policy directive")
    want="(self)" if main else "()"
    require(all(settings.get(key)==want for key in ("on-device-speech-recognition","microphone","display-capture"))
            and all(settings.get(key)=="()" for key in ("camera","geolocation")),
            "local dictation permission scope differs")

def check_local_ocr_status(state, version="0.9.3"):
    require(isinstance(state,dict) and state.get("ok") is True,"local OCR status did not succeed")
    available=state.get("available")
    require(type(available) is bool and type(state.get("languages")) is list,
            "local OCR capability response is missing explicit availability or languages")
    languages=state["languages"]
    if has_feature(version,"0.9.4"):
        require(all(type(item) is str and item in ("eng","chi_sim","chi_tra") for item in languages)
                and len(set(languages))==len(languages) and bool(languages)==available,
                "OCR capability language list must be a unique supported subset consistent with availability")
    else:
        require(version=="0.9.3" and languages==(["eng"] if available else []),"English-only OCR capability differs")
    reason=state.get("reason")
    require(isinstance(reason,str) and (not reason if available else bool(reason.strip())),
            "unexpected OCR capability reason")
    return available

def ocr_status_smoke(port,session,version):
    """Ask the extracted service for local capability status only. Never submit image bytes."""
    path="/api/ocr/status"
    session_headers={"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"}
    observed=[]
    for authorized in (False,True):
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
        try:
            headers={**session_headers,**({"X-SkyPilot-Session":session} if authorized else {})}
            c.request("POST",path,body=b"{}",headers=headers);response=c.getresponse();data=response.read(4097)
            require(len(data)<=4096 and session.encode("ascii") not in data,"unexpected OCR status body")
            require(response.status==(200 if authorized else 403),"local OCR status session gate differs")
            observed.append(response.status)
            if authorized: state=json.loads(data)
        finally:c.close()
    available=check_local_ocr_status(state,version)
    return {"scope":"EXTRACTED_LOOPBACK_CAPABILITY_ONLY","http":observed,"available":available,
            "languages":state["languages"],"imagesSubmitted":0,"recognitionTest":"NOT_RUN"}

def document_smoke(port,session,fixture):
    """Read only the hash-pinned fictional document on the extracted binary via loopback."""
    require(digest(fixture)==DOCUMENT_PIN,"unapproved DOCX demo fixture for local smoke")
    body=json.dumps({"base64":base64.b64encode(fixture.read_bytes()).decode("ascii")}).encode()
    expected="\n".join(("【虚构会议纪要】演示用品整理会","仅作范围标记：紫色风筝停留在仓外，勿带入待办。",
                    "行动项（只选括号之间的正文）：〔周五上午十点，把蓝色笔记本放到书架上。〕。","补充说明：纸飞机的存放位置尚未确定。"))
    for authorized in (False,True):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=8)
        try:
            headers={"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"}
            if authorized:headers["X-SkyPilot-Session"]=session
            conn.request("POST","/api/docx/read",body=body,headers=headers)
            response=conn.getresponse();data=response.read(8193)
            require(response.status==(200 if authorized else 403) and len(data)<=8192 and session.encode() not in data,
                    "extracted DOCX read authorization/response differs")
            if not authorized:
                require("周五".encode() not in data,"denied DOCX read returned fixture content")
                continue
            record=json.loads(data)
            require(record.get("ok") is True and record.get("provider")=="local-docx" and record.get("text")==expected
                    and record.get("paragraphs")==4 and record.get("tableRows")==0
                    and isinstance(record.get("limitations"),list) and record["limitations"],"extracted synthetic DOCX result differs")
        finally:conn.close()
    return {"scope":"EXTRACTED_LOOPBACK_SYNTHETIC_DOCX","http":[403,200],"selectedFixtureSha256":DOCUMENT_PIN,
            "exactParagraphs":4,"modelRequests":0,"originalUnchanged":digest(fixture)==DOCUMENT_PIN}

def presentation_smoke(port,session,fixture):
    """Read the authored, exact-byte, template-free demo via the extracted loopback server."""
    require(digest(fixture)==PRESENTATION_PIN and fixture.stat().st_size==14805,"unapproved synthetic PPTX fixture")
    body=json.dumps({"base64":base64.b64encode(fixture.read_bytes()).decode("ascii")}).encode()
    for authorized in (False,True):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=8)
        try:
            headers={"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"}
            if authorized:headers["X-SkyPilot-Session"]=session
            conn.request("POST","/api/pptx/read",body=body,headers=headers);response=conn.getresponse();data=response.read(8193)
            require(response.status==(200 if authorized else 403) and len(data)<=8192 and session.encode() not in data,
                    "extracted PPTX authorization/response differs")
            if not authorized:
                require("周五".encode() not in data,"forbidden PPTX content disclosed");continue
            j=json.loads(data)
            require(type(j) is dict and set(j)=={"ok","provider","text","slides","hiddenSlides","paragraphs","limitations"} and
                    j["ok"] is True and j["provider"]=="local-pptx" and j["text"]==PRESENTATION_EXPECTED and
                    all(type(j[k]) is int and j[k]==n for k,n in (("slides",2),("hiddenSlides",1),("paragraphs",5))) and
                    type(j["limitations"]) is list and j["limitations"] and all(isinstance(x,str) and x.strip() for x in j["limitations"]),
                    "extracted synthetic PPTX visible order, omission, counts, limits or exact text differs")
        finally:conn.close()
    require(digest(fixture)==PRESENTATION_PIN,"original PPTX fixture changed during read")
    return {"scope":"EXTRACTED_LOOPBACK_AUTHORED_TEMPLATE_FREE_PPTX","http":[403,200],"selectedFixtureSha256":PRESENTATION_PIN,
            "exactVisibleSlides":2,"exactHiddenSlides":1,"exactParagraphs":5,"checkedHiddenPageAndHiddenShapeExclusion":True,
            "modelRequests":0,"originalUnchanged":True,"slideshowRendering":"NOT_TESTED"}

def native_draft_disabled_smoke(port,session,home):
    """Non-graphical launch only; no editor, provider or real home. Never commit a valid review."""
    checks={}
    headers={"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"}
    def call(name,payload,authorized=True):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
        try:
            hdr={**headers,**({"X-SkyPilot-Session":session} if authorized else {})}
            conn.request("POST","/api/desktop/draft/"+name,body=json.dumps(payload).encode("ascii"),headers=hdr)
            response=conn.getresponse();data=response.read(4097)
            require(len(data)<=4096 and session.encode("ascii") not in data,"unexpected native status body")
            return response.status,data
        finally:conn.close()
    require(call("status",{},False)[0]==403,"native status without session was not denied")
    status,data=call("status",{});state=json.loads(data)
    require(status==200 and state.get("ok") is True and state.get("available") is False
            and isinstance(state.get("reason"),str) and bool(state["reason"]) and
            state.get("destination")=="Mousepad · ~/SkyPilot-Drafts/（新建 .txt）","native editor was enabled or destination/reason missing on ordinary launch")
    checks["status"]=status
    status,data=call("prepare",{"text":"SkyPilot synthetic editor handoff"});refusal=json.loads(data)
    require(status==503 and refusal.get("ok") is False and all(refusal.get(k) is False for k in
            ("fileCreated","dispatchRequested","windowVerified")) and "reviewId" not in refusal,
            "ordinary launch prepared or dispatched a native editor handoff")
    checks["prepare"]=status
    # Not a review handle: no retry of any real create. This disposable process has no authorized draft.
    for action in ("commit","cancel"):
        status,data=call(action,{"reviewId":"0"*32})
        require(status==409,"ordinary launch accepted an unknown draft review")
        checks[action]=status
    require(not os.path.lexists(home/"SkyPilot-Drafts"),"desktop draft created in synthetic launch HOME")
    return {"scope":"EXTRACTED_LOOPBACK_DEFAULT_DISABLED","http":checks,"unauthorizedStatus":403,
            "fileInHarnessHome":False,"mousepadWindow":"NOT_TESTED"}

def smoke(root,work,*,expected_marker=None,packed_launcher=False,version="0.4.0",ai_mode=None,protocol=None):
    run_suffix=("-"+ai_mode) if ai_mode else ""
    if protocol is not None:
        require(has_feature(version,"0.9.8") and protocol in ("responses","invalid-protocol"),"invalid route smoke fixture")
        run_suffix+="-"+protocol
    home=work/(("launcher-disposable-home" if packed_launcher else "smoke-disposable-home")+run_suffix);home.mkdir()
    temp=home/"tmp";temp.mkdir()
    launcher=root/("run-skypilot" if packed_launcher else "start-skypilot.sh")
    app_http_requirements=(root/"app/web/index.html").is_file()
    # The launcher must independently strip these sentinels. They do not name a real account or host.
    env={"PATH":"/usr/bin:/bin","HOME":str(home),"TMPDIR":str(temp),"LANG":"C.UTF-8",
         "ASPNETCORE_URLS":"http://0.0.0.0:26663","DOTNET_STARTUP_HOOKS":"/synthetic-not-a-startup-hook.dll",
         "OPENAI_API_KEY":"synthetic-no-network-sentinel","DOTNET_ROOT":"/nonexistent-sdk"}
    logs=queue.Queue()
    argv=[str(launcher),"--no-open"] if packed_launcher else [str(launcher)]
    if packed_launcher:
        env={k:v for k,v in env.items() if k in ("PATH","HOME","TMPDIR","LANG")}
    if has_feature(version,"0.8.0"):
        # Even if three credentials are present, default must remain offline.
        env.update(SKYPILOT_AI_BASE_URL="https://provider.invalid/v1",SKYPILOT_AI_API_KEY="synthetic-provider-secret-for-isolation",
                   SKYPILOT_AI_MODEL="synthetic-model")
        if has_feature(version,"0.9.0"):env["SKYPILOT_AI_AUDIO_MODEL"]="synthetic-audio"
        if ai_mode is not None:env["SKYPILOT_AI_MODE"]=ai_mode
        if has_feature(version,"0.9.8"):
            env["SKYPILOT_AI_BASE_URL"]="https://provider.invalid:8443/teams/demo/v1/"
            if protocol is not None:env["SKYPILOT_AI_PROTOCOL"]=protocol
    with subprocess.Popen(argv,cwd=home,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,start_new_session=True) as child:
        def capture():
            path=work/(("packed-launcher-smoke" if packed_launcher else "smoke")+run_suffix+".log")
            with path.open("xb") as f:
                for line in iter(child.stdout.readline,b""):
                    f.write(line);f.flush()
                    if not logs.full():logs.put(line[:4096])
        logs=queue.Queue(maxsize=512)
        observer=threading.Thread(target=capture,daemon=True);observer.start()
        try:
            until=time.monotonic()+25; match=None
            while time.monotonic()<until and child.poll() is None:
                try: datum=logs.get(timeout=.25)
                except queue.Empty:continue
                match=(re.compile(rb"http://127\.0\.0\.1:([0-9]{1,5})/\r?\n?$") if packed_launcher else READY).fullmatch(datum)
                if match:break
            require(match,"no verified loopback-ready line; see smoke.log")
            port=int(match[1]); require(0<port<65536,"invalid ready port")
            listener=None
            if not packed_launcher:
                listener=owned_listeners(child.pid)
                require(listener==[("tcp",f"0100007F:{port:04X}")],"kernel listener does not match sole IPv4 loopback port")
            c=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
            try:
                c.request("GET","/",headers={"Host":f"127.0.0.1:{port}","Connection":"close"})
                r=c.getresponse(); body=r.read(1<<20);ctype=r.getheader("Content-Type","")
                if has_feature(version,"0.9.4"):check_dictation_policy(r.getheader("Permissions-Policy",""),True)
                require((r.status==200 and "text/html" in ctype and len(body)>16) and
                        (expected_marker is None or expected_marker.encode() in body),"local workbench page did not return known successful HTML")
            finally:c.close()
            ai_kind=None; native_disabled=None; local_ocr=None; local_docx=None; local_pptx=None
            if has_feature(version,"0.8.0"):
                # Read status over loopback only; no completion / external request.
                m=re.search(rb'<meta name="skypilot-session" content="([^"]+)">',body)
                require(m and 16<=len(m[1])<=256,"AI launcher smoke missing session bootstrap")
                c=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    c.request("POST","/api/ai/status",body=b"{}",headers={"Origin":f"http://127.0.0.1:{port}",
                        "X-SkyPilot-Session":m[1].decode("ascii"),"Content-Type":"application/json"})
                    resp=c.getresponse();raw=resp.read(2048)
                    require(resp.status==200 and b"synthetic-provider-secret-for-isolation" not in raw,"unexpected/leaky AI status")
                    stat=json.loads(raw)
                    ai_kind=ai_mode if ai_mode in ("remote","mock") else "none"
                    if has_feature(version,"0.9.8") and ai_kind=="remote" and protocol=="invalid-protocol":ai_kind="none"
                    if has_feature(version,"0.9.8"):public_status=expected_route_status(stat,ai_kind,protocol or "chat-completions")
                    expected_model={"remote":"synthetic-model","mock":"local-mock","none":""}[ai_kind]
                    require(stat.get("provider")==ai_kind and stat.get("model")==expected_model and stat.get("ok") is True
                            and stat.get("configured") is (ai_kind!="none")
                            and stat.get("destination")==(("provider.invalid:8443" if has_feature(version,"0.9.8") else "provider.invalid") if ai_kind=="remote" else ""),
                            "launcher opt-in did not match AI status contract")
                    if has_feature(version,"0.9.1"):
                        require(type(stat.get("configurationRevision")) is int and stat["configurationRevision"]==1,
                                "session settings revision missing from local status")
                    if has_feature(version,"0.9.0"):
                        require(stat.get("visionSupported") is (ai_kind!="none") and
                                stat.get("audioSupported") is (ai_kind!="none") and
                                ((ai_kind!="remote" or stat.get("audioModel")=="synthetic-audio") and
                                 (ai_kind!="none" or stat.get("audioModel")=="")),
                                "launcher audio model not forwarded or offline capabilities differ")
                finally:c.close()
                if has_feature(version,"0.9.2"):
                    native_disabled=native_draft_disabled_smoke(port,m[1].decode("ascii"),home)
                if has_feature(version,"0.9.3"):
                    local_ocr=ocr_status_smoke(port,m[1].decode("ascii"),version)
                if has_feature(version,"0.9.5") and not packed_launcher and ai_mode is None:
                    local_docx=document_smoke(port,m[1].decode("ascii"),root/DOCUMENT_FIXTURE)
                if has_feature(version,"0.9.7") and not packed_launcher and ai_mode is None:
                    local_pptx=presentation_smoke(port,m[1].decode("ascii"),root/PRESENTATION_FIXTURE)
            matched_web_assets={}
            if app_http_requirements:
                html=(root/"app/web/index.html").read_text(encoding="utf-8")
                expected_assets=set(web_files(version))-{"index.html"}
                expected_assets.update(re.findall(r'(?:src|href)="/([a-zA-Z0-9._-]+\.(?:mjs|js|css))"',html))
                pending=set(expected_assets)
                while pending:
                    a=min(pending);pending.remove(a)
                    module=(root/"app/web"/a).read_text(encoding="utf-8")
                    for cap in re.findall(r"""(?:from\s+|import\s+|import\(\s*)["'](?:\./|/)([a-zA-Z0-9._-]+\.(?:mjs|js))["']""",module):
                        if cap not in expected_assets: expected_assets.add(cap);pending.add(cap)
                for asset in sorted(expected_assets):
                    static_file=(root/"app/web"/asset).read_bytes()
                    c=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
                    try:
                        c.request("GET","/"+asset,headers={"Host":f"127.0.0.1:{port}","Connection":"close"})
                        static=c.getresponse(); retrieved=static.read(1<<20)
                        if has_feature(version,"0.9.4"):check_dictation_policy(static.getheader("Permissions-Policy",""),False)
                        mime=static.getheader("Content-Type","")
                        require(static.status==200 and retrieved==static_file and static.getheader("Cache-Control")=="no-store" and
                                (("javascript" in mime) if asset.endswith((".js",".mjs")) else ("text/css" in mime)),
                                "active Linux UI asset differs from package: "+asset)
                        matched_web_assets[asset]=sha(retrieved)
                    finally:c.close()
                c=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
                try:
                    c.request("GET","/api/stop",headers={"Host":f"127.0.0.1:{port}","Connection":"close"})
                    unauth=c.getresponse();unauth.read(1<<16);require(unauth.status==403,"unapproved API GET not refused")
                finally:c.close()
            c=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
            try:
                c.request("GET","/",headers={"Host":"example.invalid","Connection":"close"})
                bad=c.getresponse();bad.read(1<<16);require(400<=bad.status<=499,"foreign Host header not rejected")
            finally:c.close()
            require(child.poll() is None,"workbench exited before requested shutdown")
            os.killpg(child.pid,signal.SIGTERM)
            code=child.wait(timeout=10)
            require(code==(143 if packed_launcher else 0),"workbench/launcher exit after SIGTERM differs")
            # Confirm the same local service became unreachable, so wrapper exit alone isn't credited.
            after=http.client.HTTPConnection("127.0.0.1",port,timeout=1)
            try:
                try:after.connect()
                except (ConnectionError,TimeoutError):pass
                else:raise Error("loopback listener survived termination")
            finally:after.close()
            observer.join(timeout=1)
            return {"status":"PASS_LINUX_LOOPBACK_ONLY","appExited":code,"shutdown":"SIGTERM","bound":"127.0.0.1:ephemeral",
                    "listenerClosed":True,"ownedKernelListeners":len(listener) if listener is not None else None,"rootHttp":r.status,"contentType":ctype,"bodySha256":sha(body),"foreignHostHttp":bad.status,"actualWebAssets":matched_web_assets,
                    **({"protocolStatus":public_status} if has_feature(version,"0.9.8") else {}),**({"localPptx":local_pptx} if local_pptx is not None else {}),**({"localDocx":local_docx} if local_docx is not None else {}),**({"aiProvider":ai_kind} if ai_kind is not None else {}),**({"nativeDraft":native_disabled} if native_disabled is not None else {}),**({"localOcr":local_ocr} if local_ocr is not None else {}),"userDataReadByHarness":False,"modelRequests":0,"browserUI":"HTML_RESPONSE_ONLY_NOT_REAL_BROWSER"}
        finally:
            if child.poll() is None:
                try:os.killpg(child.pid,signal.SIGTERM); child.wait(timeout=3)
                except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=3)
            observer.join(timeout=1)

MIN_CSPROJ="""<Project Sdk="Microsoft.NET.Sdk.Web">
<PropertyGroup><TargetFramework>net10.0</TargetFramework><ImplicitUsings>enable</ImplicitUsings>
<AssemblyName>SkyPilot.LinuxDesk</AssemblyName></PropertyGroup></Project>
"""
MIN_CODE="""using System.Net;
var b=WebApplication.CreateBuilder(args);
b.WebHost.ConfigureKestrel(k=>k.Listen(IPAddress.Loopback,0));
var app=b.Build();
app.MapGet("/",(HttpContext ctx)=>ctx.Request.Host.Host=="127.0.0.1"
    ? Results.Content("<html><body>SDK_RUNTIME_PROBE_ONLY</body></html>","text/html")
    : Results.BadRequest());
await app.StartAsync();
Console.WriteLine("SKYPILOT_READY "+app.Urls.Single()+"/");
await app.WaitForShutdownAsync();
"""
README="""# SkyPilot Linux x86_64 便携工程包

无需预装 .NET 或安装程序。只需要 **glibc Linux x86_64** 和发行版正常的运行库（如 libicu、OpenSSL、zlib、libgcc/stdc++）；macOS、Windows、Alpine/musl 和 ARM 不在这个包的范围内。不要用 sudo。

1. 完整解包，在 `SkyPilot-Linux-x64/` 目录运行 `./start-skypilot.sh`。
2. 复制终端中 `SKYPILOT_READY` 提示的 **http://127.0.0.1:…/** 地址，在同一台电脑的浏览器打开。启动器不自动打开浏览器，也不允许通过额外参数改为局域网监听。
3. 回到终端按 Ctrl+C 退出。另有随包的 `./run-skypilot --no-open` 启动器，适合只显示地址。这个便携工程包不安装系统服务，不改系统设置。
4. 解包后可运行 `sha256sum -c SHA256SUMS.txt` 核对内容；外层压缩包另有独立给出的 SHA-256。

何时可以说“通过”，应以随包的静态核对和另附的本机运行记录为准。可移植构建不等于在所有发行版、桌面或浏览器实测。运行时原始许可与第三方通知在 `licenses/`。
"""

def verify_extracted_release(source,unpacked,work,version):
    """Replay existing authored suites against this extracted binary and exact JS bytes."""
    src=regular(source,True)
    node=shutil.which("node")
    require(node is not None,"Node runner required by the audited local fixture suites")
    root=work/"release-tests";tests=root/"tests";tests.mkdir(parents=True)
    web=root/"web";web.mkdir()
    output=work/"extracted-package-http.log"; temporary=work/"release-tests-tmp";temporary.mkdir()
    inputs={}
    for n in ("http_integration.py",*(("folder-workbooks.test.mjs","http_lifecycle.py") if has_feature(version,"0.4.1") else ())):
        source_file=regular(src/"tests"/n)
        shutil.copyfile(source_file,tests/n);inputs[n]=digest(tests/n)
    for name in sorted(web_files(version)):
        asset=unpacked/"app/web"/name
        shutil.copyfile(asset,web/name);require(digest(asset)==digest(web/name),"tested UI bytes differ from unpacked deliverable")
    env={"PATH":"/usr/bin:/usr/local/bin:/bin","HOME":str(root),"TMPDIR":str(temporary),"LANG":"C.UTF-8",
         "PYTHONDONTWRITEBYTECODE":"1","DOTNET_CLI_TELEMETRY_OPTOUT":"1"}
    with output.open("xb") as f:
        r=subprocess.run([sys.executable,"-B",str(tests/"http_integration.py"),"--require-network-isolation","--node",node,"--",
                          str(unpacked/"app"/ASSEMBLY)],cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=100)
    require(r.returncode==0,"extracted product XLSX HTTP suite rejected the release")
    log=output.read_text(encoding="utf-8")
    proof=re.search(r"(?m)^SkyPilot Linux HTTP: ([0-9]+) checks PASS; interface isolation VERIFIED; GUI NOT_RUN\.$",log)
    require(proof and int(proof[1])>=232,"extracted XLSX suite did not prove expected scope")
    result={"httpChecks":int(proof[1]),"httpScope":"EXTRACTED_APP_LINUX_LOOPBACK_ONLY","isolation":"ONLY_LOOPBACK_VERIFIED","gui":"NOT_RUN",
            "testFileHashes":inputs,"httpLogSha256":digest(output)}
    if has_feature(version,"0.4.1"):
        output=work/"extracted-folder-workbooks.log"
        with output.open("xb") as f:
            r=subprocess.run([node,"--test","--test-reporter=tap",str(tests/"folder-workbooks.test.mjs")],cwd=root,env=env,
                             stdout=f,stderr=subprocess.STDOUT,timeout=60)
        require(r.returncode==0,"extracted folder-workbooks ownership/revoke suite rejected the release")
        log=output.read_text(encoding="utf-8")
        counts={k:int(v) for k,v in re.findall(r"(?m)^# (tests|pass|fail|skipped) ([0-9]+)$",log)}
        require(set(counts)=={"tests","pass","fail","skipped"} and counts["tests"]==counts["pass"]>=11
                and counts["fail"]==counts["skipped"]==0,"incomplete folder-workbooks assertions")
        for title in ("malformed/traversal/bidi","cannot resurrect stale selection","listener-side Stop revokes capability"):
            require(re.search(r"(?m)^ok [0-9]+ - .*"+re.escape(title),log),"mandatory malformed/stale/revoke assertion absent")
        result.update(folderAssertions=counts["pass"],folderScope="EXACT_EXTRACTED_JS_IN_SYNTHETIC_JS_DOM_ONLY",
                      malformedAndStaleRevocationRecorded=True,folderLogSha256=digest(output))
        life=work/"extracted-lifecycle-http.log"
        with life.open("xb") as f:
            r=subprocess.run([sys.executable,"-B",str(tests/"http_lifecycle.py"),"--helper",str(tests/"http_integration.py"),
                              "--",str(unpacked/"app"/ASSEMBLY)],cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=100)
        require(r.returncode==0,"extracted candidate HTTP lifecycle suite rejected release")
        text=life.read_text(encoding="utf-8")
        expected=("unrelated denied request cannot revoke valid view","invalid content with valid type clears old workbook/view",
                  "known empty input clears old workbook/view","wrong content type clears old workbook/view",
                  "known oversize input clears old workbook/view","blank/all, spaced exact, plain exact, and typed missing warehouse",
                  "exact revocation affects only its own view","Stop during proven in-progress upload rejects/abandons late bytes")
        require(all(re.search(r"(?m)^PASS: .*"+re.escape(find),text) for find in expected) and "REPRODUCED BASELINE GAP" not in text,
                "exact required extracted candidate lifecycle observations absent")
        result.update(lifecycleScenarios=len(re.findall(r"(?m)^PASS:",text)),lifecycleScope="CANDIDATE_ONLY_LOOPBACK",
                      lifecycleLogSha256=digest(life))
    if has_feature(version,"0.9.6"):
        # Always execute the test against copies already byte-compared to the extracted delivery.
        result["pureHelperTests"]={}
        helper_cases=(("vision-mask","vision-mask",11),("vision-mask-coordinates","vision-mask",5),("quote-locator","quote-locator",21),("docx-line-range","core-document",8))
        if has_feature(version,"0.9.7"):helper_cases+=(("core-checklist-state","core-checklist-state",15),)
        if has_feature(version,"0.9.8"):helper_cases+=(("provider-route","provider-route",6),)
        if has_feature(version,"0.9.9"):helper_cases+=(("note-excerpts","core-document",18),)
        palette_helpers={"task-palette":4,"task-palette-discovery":3,"palette-personal-navigation":3}
        if has_feature(version,"0.9.10"):
            helper_cases+=(("checklist-snapshot","core-checklist-state",8),)
            helper_cases+=tuple((name,"task-palette",minimum) for name,minimum in palette_helpers.items())
        if has_feature(version,"0.9.11"):helper_cases+=(("handover-download","core-document",4),)
        if has_feature(version,"0.9.12"):helper_cases+=(("checklist-excerpt-handoff","core-checklist-state",4),("ai-draft-backup","ai-assistant",5))
        if has_feature(version,"0.9.13"):helper_cases+=(("local-file-label","local-file-label",8),)
        for module,asset,minimum in helper_cases:
            name=module+".test.mjs"
            # Palette suites intentionally import from web/tests into the same
            # web directory as the immutable archive bytes. Other tests live in tests/.
            rel=Path("web/tests" if module in palette_helpers else "tests")/name
            test=regular(src/rel);target=root/rel;target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(test,target);inputs[(str(rel) if module in palette_helpers else name)]=digest(target)
            log_file=work/("extracted-"+module+".log")
            with log_file.open("xb") as f:
                proc=subprocess.run([node,"--test","--test-reporter=tap",str(target)],
                    cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=60)
            require(proc.returncode==0,"extracted pure helper suite failed: "+module)
            counts={k:int(v) for k,v in re.findall(r"(?m)^# (tests|pass|fail|cancelled|skipped|todo) ([0-9]+)$",
                                                    log_file.read_text(encoding="utf-8"))}
            require(set(counts)=={"tests","pass","fail","cancelled","skipped","todo"}
                    and counts["tests"]==counts["pass"]>=minimum and not any(counts[k] for k in ("fail","cancelled","skipped","todo")),
                    "incomplete extracted pure helper suite: "+module)
            result["pureHelperTests"][module]={"scope":"EXACT_EXTRACTED_JS_NODE_ONLY","pass":counts["pass"],
                    "moduleSha256":digest(web/(asset+".mjs")),"logSha256":digest(log_file),"externalRequests":0}
    return result

def runtime_work(label,external):
    runs=HERE/"runs";runs.mkdir(exist_ok=True)
    deliver=runs/label
    require(not deliver.exists(),"release label exists; final output is immutable")
    if not external:
        deliver.mkdir()
        return deliver,deliver
    parent=regular(Path("/tmp"),True)
    work=Path(tempfile.mkdtemp(prefix=label+"-isolated-build-",dir=parent))
    print("Private build scratch: "+str(work),file=sys.stderr,flush=True)
    return work,deliver

def run(mode,source,label,version,web_manifest=None,web_pin=None,external=False,extra_checks=False):
    release_index(version)
    check_registry()
    doctor()
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}",label) and ".." not in label and not label.endswith("."),"unsafe run label")
    require(bool(web_manifest)==bool(web_pin),"source web manifest and independent pin must be provided together")
    if has_feature(version,"0.4.1"):
        require(mode=="package" and web_manifest and web_pin and extra_checks,
                "this release requires an explicit frozen web digest and extracted package fixtures")
    web_pins=None
    if web_manifest:
        web_manifest=regular(web_manifest)
        require(digest(web_manifest)==web_pin,"web digest manifest does not match independently supplied pin")
        web_pins=read_hashes(web_manifest)
    preflight(release_tests=extra_checks,external=external)
    work,deliver=runtime_work(label,external)
    stage=work/"source";stage.mkdir()
    if mode=="probe":
        a=stage/"app";a.mkdir()
        save(a/(ASSEMBLY+".csproj"),MIN_CSPROJ);save(a/"Program.cs",MIN_CODE)
        save_json(stage/"global.json",{"sdk":{"version":"10.0.405","rollForward":"disable","allowPrerelease":False}})
        authored={n:digest(p) for n,p in inventory(stage).items()}
    else:
        authored=copy_source(source,stage,version,web_pins)
    write_hashes(work/"SOURCE-SHA256SUMS.txt",authored)
    release=work/"payload"; release.mkdir()
    licenses=release/"licenses";licenses.mkdir()
    packs=runtime_input(license_dir=licenses)
    app=release/"app"; publish(work,stage,app)
    for r,h in authored.items():require(digest(stage/r)==h,"authored source changed during publish")
    static=static_app(app,require_web=mode!="probe",version=version)
    if mode!="probe":
        require(all(digest(app/"web"/n)==authored["web/"+n] for n in web_files(version)),"published UI bytes differ from frozen authored assets")
    shutil.copyfile(HERE/starter_name(version),release/"start-skypilot.sh")
    (release/"start-skypilot.sh").chmod(0o755)
    browser_state="NOT_PACKAGED";extension=None
    if mode!="probe":
        import shutil as fs_copy
        for f in ("run-skypilot","SkyPilot.desktop","CAPABILITIES.zh-CN.md"):
            fs_copy.copyfile(stage/"launcher"/f,release/f)
        (release/"run-skypilot").chmod(0o755)
        if has_feature(version,"0.5.2"):
            fs_copy.copyfile(stage/"launcher/menu-registration.py",release/"menu-registration.py")
            require(digest(release/"menu-registration.py")==authored["launcher/menu-registration.py"],"menu helper changed during package build")
        fs_copy.copytree(stage/"browser",release/"browser")
        extension=static_extension(release/"browser/extension")
        require(all(h==authored["browser/extension/"+n] for n,h in extension.items()),"browser extension no longer matches authored bytes")
        browser_state="PACKAGED_NOT_INSTALLED"
    if mode=="probe":
        save(release/"README.md","Synthetic .NET runtime probe only. Not SkyPilot product.\n")
    else:
        shutil.copyfile(stage/"README.md",release/"README.md")
        save(release/"RUNTIME.md",README)
        if has_feature(version,"0.8.0"):
            n="docs/AI-ASSISTANT.zh-CN.md";(release/"docs").mkdir()
            shutil.copyfile(stage/n,release/n)
            require(digest(release/n)==authored[n],"AI startup instructions changed during package build")
            if has_feature(version,"0.9.0"):
                for n in (*CORE_DOCS,*RELEASE_DOCS.get(version,()),*release_fixtures(version)):
                    (release/n).parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(stage/n,release/n)
                    require(digest(release/n)==authored[n],"core instructions/fixtures changed during package build")
        example_file=release/EXAMPLE;example_file.parent.mkdir(exist_ok=True)
        shutil.copyfile(stage/EXAMPLE,example_file)
        require(digest(example_file)==EXAMPLE_PIN,"bundled example workbook not the approved synthetic fixture")
    proof={"scope":"SYNTHETIC_SDK_PROBE_ONLY" if mode=="probe" else "LINUX_PACKAGED_STATIC_ONLY",
           "sdk":"10.0.405","releaseVersion":version if mode!="probe" else None,"rid":"linux-x64","selfContained":True,"sourceManifestSha256":digest(work/"SOURCE-SHA256SUMS.txt"),
           "runtimeInputs":packs,"demoWorkbookSha256":EXAMPLE_PIN if mode!="probe" else None,"appPackageInputHashes":APP_PACKAGE_PINS,"static":static,"browserExtension":browser_state,"extensionFileHashes":extension,"browserRealSession":"NOT_RUN","windows":"NOT_RUN","remoteModelCalls":0}
    if mode!="probe" and has_feature(version,"0.9.4"):
        proof["dictation"]={"provider":"compatible browser and installed local language pack only","realMicrophone":"NOT_RUN","physicalSpeechQuality":"NOT_MEASURED"}
        proof["firstRunModelCheck"]={"prefill":"synthetic text only","realExternalProvider":"NOT_RUN"}
    proof["systemCompatibility"]="This binary includes .NET 10.0.16 but relies on OS glibc/ICU/OpenSSL and was exercised only on the current Debian x86_64 environment."
    save_json(release/"STATIC-VERIFICATION.json",proof)
    manifest=release/"SHA256SUMS.txt";write_hashes(manifest,{n:digest(p) for n,p in inventory(release).items()})
    pin=digest(manifest)
    archive=work/("Synthetic-SDK-Probe-NOT-PRODUCT.tar.gz" if mode=="probe" else
                  f"SkyPilot-Linux-x64-v{version}.tar.gz")
    tar_dist(release,archive)
    verify_sealed_archive(mode,source,version,work,deliver,external,extra_checks,archive,pin,static,authored,extension,proof)

def verify_sealed_archive(mode,source,version,work,deliver,external,extra_checks,archive,pin,static,authored,extension,proof):
    """Apply full independent unpack, manifest, startup, and optional suite gates to immutable archive bytes."""
    unpacked=unpack_verify(archive,work/"re-extracted",pin)
    require(static_app(unpacked/"app",require_web=mode!="probe",version=version)==static,"post-extraction static results differ")
    if mode!="probe" and has_feature(version,"0.9.3"):
        verify_system_ocr_not_bundled(inventory(unpacked))
        require(digest(unpacked/OCR_DOC)==authored[OCR_DOC],"extracted local OCR guide changed")
    if mode!="probe" and has_feature(version,"0.9.4"):
        require(digest(unpacked/DICTATION_DOC)==authored[DICTATION_DOC],"extracted optional dictation/model-check guide changed")
    if mode!="probe":
        require(all(digest(unpacked/"app/web"/n)==authored["web/"+n] for n in web_files(version)),"extracted UI bytes differ from frozen authored assets")
        require(digest(unpacked/"README.md")==authored["README.md"] and digest(unpacked/EXAMPLE)==EXAMPLE_PIN,"extracted quickstart/demo bytes differ")
    if mode!="probe" and has_feature(version,"0.9.5"):
        require(digest(unpacked/DOCUMENT_DOC)==authored[DOCUMENT_DOC] and digest(unpacked/DOCUMENT_FIXTURE)==DOCUMENT_PIN,
                "extracted DOCX guide or approved demo bytes changed")
    if mode!="probe" and has_feature(version,"0.9.6"):
        require(digest(unpacked/MASK_QUOTE_DOC)==authored[MASK_QUOTE_DOC],"extracted pixel mask and source quote guide changed")
    if has_feature(version,"0.9.7"):
        require(digest(unpacked/PRESENTATION_DOC)==authored[PRESENTATION_DOC] and digest(unpacked/PRESENTATION_FIXTURE)==PRESENTATION_PIN,"presentation/checklist guide or authored demo changed")
    if has_feature(version,"0.9.8"):require(digest(unpacked/ROUTE_DOC)==authored[ROUTE_DOC],"explicit provider protocol guide changed")
    if has_feature(version,"0.9.9"):require(digest(unpacked/NOTES_DOC)==authored[NOTES_DOC],"notes handoff guide changed")
    if has_feature(version,"0.9.10"):
        require(all(digest(unpacked/n)==authored[n] for n in (CHECKLIST_RESUME_DOC,RELEASE_ENGINEERING_DOC)),
                "checklist resume or release engineering guide changed")
    if has_feature(version,"0.9.11"):require(digest(unpacked/HANDOVER_DOC)==authored[HANDOVER_DOC],"handover TXT guide changed")
    if has_feature(version,"0.9.12"):require(all(digest(unpacked/n)==authored[n] for n in (EXCERPT_CHECKLIST_DOC,AI_DRAFT_RESUME_DOC)),"excerpt checklist or AI draft backup guide changed")
    if has_feature(version,"0.9.13"):require(digest(unpacked/BUILD_INPUTS_DOC)==authored[BUILD_INPUTS_DOC],"build inputs guide changed")
    if has_feature(version,"0.9.14"):
        require(digest(unpacked/CONTRIBUTING_DOC)==authored[CONTRIBUTING_DOC],"contribution guide changed")
        require(all(digest(unpacked/n)==h for n,h in LANDING_FIXTURES.items()),"reviewed landing fixture differs")
        require(not (unpacked/".github").exists(),"source-only GitHub templates must not be in runtime")
    if extension is not None: require(static_extension(unpacked/"browser/extension")==extension,"extracted browser extension differs")
    findings=smoke(unpacked,work,expected_marker="SDK_RUNTIME_PROBE_ONLY" if mode=="probe" else None,version=version)
    wrapper_findings=smoke(unpacked,work,packed_launcher=True,version=version) if mode!="probe" else None
    check_manifest(unpacked,pin)  # Launcher must not have updated verified files in place.
    result={**proof,"smoke":findings,"packedNoOpenLauncher":wrapper_findings,"artifact":archive.name,"archiveSha256":digest(archive),"archiveBytes":archive.stat().st_size,
            "innerManifestSha256":pin,"filesVerified":len(inventory(unpacked))-1}
    if has_feature(version,"0.8.0"):
        result["extractedLauncherAiStatus"]={}
        for wrapper in (False,True):
            label="run-skypilot" if wrapper else "start-skypilot.sh"
            result["extractedLauncherAiStatus"][label]={"default": "none"}
            if has_feature(version,"0.9.8"):
                report=result.setdefault("explicitProviderStatus",{}).setdefault(label,{})
                report["default"]=(wrapper_findings if wrapper else findings)["protocolStatus"]
            for mode in ("remote","mock"):
                checked=smoke(unpacked,work,packed_launcher=wrapper,version=version,ai_mode=mode)
                result["extractedLauncherAiStatus"][label][mode]=checked["aiProvider"]
                if has_feature(version,"0.9.8"):report[mode]={"effectiveProvider":checked["aiProvider"],**checked["protocolStatus"]}
            if has_feature(version,"0.9.8"):
                for protocol in ("responses","invalid-protocol"):
                    checked=smoke(unpacked,work,packed_launcher=wrapper,version=version,ai_mode="remote",protocol=protocol)
                    result["extractedLauncherAiStatus"][label]["remote-"+protocol]={"effectiveProvider":checked["aiProvider"],**checked["protocolStatus"]}
                    report["remote-"+protocol]=result["extractedLauncherAiStatus"][label]["remote-"+protocol]
        check_manifest(unpacked,pin)
    if extra_checks:
        result["extractedReleaseTests"]=verify_extracted_release(source,unpacked,work,version)
        check_manifest(unpacked,pin)
    save_json(work/"VERIFIED-LINUX.json",result);write_hashes(work/"DIST-SHA256SUMS.txt",{archive.name:result["archiveSha256"]})
    if external:
        deliver.mkdir()
        for p in (archive.name,"VERIFIED-LINUX.json","DIST-SHA256SUMS.txt","SOURCE-SHA256SUMS.txt",
                  "smoke.log","packed-launcher-smoke.log","publish.log","extracted-package-http.log","extracted-folder-workbooks.log","extracted-lifecycle-http.log","extracted-vision-mask.log","extracted-vision-mask-coordinates.log","extracted-quote-locator.log","extracted-docx-line-range.log","extracted-core-checklist-state.log","extracted-provider-route.log","extracted-note-excerpts.log","extracted-checklist-snapshot.log","extracted-task-palette.log","extracted-task-palette-discovery.log","extracted-palette-personal-navigation.log","extracted-handover-download.log","extracted-checklist-excerpt-handoff.log","extracted-ai-draft-backup.log","extracted-local-file-label.log"):
            if (work/p).is_file():shutil.copyfile(work/p,deliver/p)
        require(digest(deliver/archive.name)==result["archiveSha256"],"durable package copy differs")
    print(json.dumps(result,ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    sub.add_parser("pin")
    pre=sub.add_parser("preflight",help="Check fixed offline prerequisites only; no build or network")
    pre.add_argument("--tmp-build",action="store_true",help="check free space in /tmp rather than workspace")
    p1=sub.add_parser("probe");p1.add_argument("--label",required=True)
    b=sub.add_parser("package");b.add_argument("--source",type=Path,required=True);b.add_argument("--label",required=True)
    b.add_argument("--version",default="0.4.0",choices=RELEASE_ORDER)
    b.add_argument("--web-manifest",type=Path);b.add_argument("--web-pin")
    b.add_argument("--tmp-build",action="store_true",help="build privately in /tmp and retain only verified outputs in the workspace")
    b.add_argument("--verify-release-tests",action="store_true",help="run existing local fixture assertions against extracted release artifacts")
    a=p.parse_args()
    try:
        if a.mode=="pin":
            print(json.dumps(runtime_input(),indent=2));return 0
        if a.mode=="preflight":
            print(json.dumps(preflight(release_tests=True,external=a.tmp_build),indent=2));return 0
        run(a.mode,getattr(a,"source",None),a.label,getattr(a,"version","0.4.0"),getattr(a,"web_manifest",None),
            getattr(a,"web_pin",None),getattr(a,"tmp_build",False),getattr(a,"verify_release_tests",False));return 0
    except (Error,OSError,ValueError,subprocess.SubprocessError,KeyError,ET.ParseError) as e:
        print(f"BLOCKED: {e}",file=sys.stderr);return 3
if __name__=="__main__":sys.exit(main())
