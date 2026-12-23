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
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from xml.etree import ElementTree as ET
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
def web_files(version):
    if version=="0.7.1": return web_files("0.7.0")
    if version=="0.7.0": return web_files("0.6.9")
    if version=="0.6.9": return web_files("0.6.8")
    if version=="0.6.8": return web_files("0.6.7")
    if version=="0.6.7": return web_files("0.6.6")
    if version=="0.6.6": return web_files("0.6.5")
    if version=="0.6.5": return web_files("0.6.4")
    if version=="0.6.4": return web_files("0.6.3")
    if version=="0.6.3": return web_files("0.6.2")
    if version=="0.6.2": return web_files("0.6.1")
    if version=="0.6.1": return web_files("0.6.0")
    if version=="0.6.0": return web_files("0.5.4")
    if version=="0.5.4": return web_files("0.5.3")|{"local-receipts.mjs"}
    if version in ("0.5.1","0.5.2","0.5.3"): return web_files("0.5.0")|{"task-palette.mjs","task-palette.css"}
    if version=="0.5.0": return WEB_FILES_BASE|{NEW_FOLDER_MODULE,"stock-compare.mjs","local-files.mjs","local-text.mjs","local-text.css","desktop-nav.mjs","desktop-launch.mjs"}
    require(version in ("0.4.0","0.4.1"),"unsupported exact workspace release version")
    return WEB_FILES_BASE if version=="0.4.0" else WEB_FILES_BASE|{NEW_FOLDER_MODULE}
EXAMPLE="examples/SKYPILOT-合成库存-仅演示.xlsx"
EXAMPLE_PIN="f474178f54b3414307b7e69171a5a883ca0d230a36587757eeae0195eef0ffb5"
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
    result={}; folded=set()
    require(p.stat().st_size<2<<20,"oversized manifest")
    for row in p.read_text(encoding="utf-8").splitlines():
        k,sep,n=row.partition("  ")
        require(H.fullmatch(k) and sep and relative(n).casefold() not in folded,"bad manifest row")
        result[n]=k;folded.add(n.casefold())
    require(0<len(result)<=8192,"empty or excessive manifest")
    return result
def runtime_input(*,license_dir=None):
    require({p.name for p in (HERE/"input").iterdir()}==set(PINS)|set(APP_PACKAGE_PINS),"offline source inventory differs")
    for p,h in APP_PACKAGE_PINS.items():
        require(digest(regular(HERE/"input"/p))==h,"offline application dependency digest differs")
    info={}
    for pack,expected in PINS.items():
        p=regular(HERE/"input"/pack)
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
def copy_source(root,staged,version,web_pins=None):
    root=regular(root,True)
    required=root/"app"/(ASSEMBLY+".csproj"); require(required.is_file(),"waiting for authored LinuxDesk project")
    require(not (root/"Directory.Build.rsp").exists() and not (root/"NuGet.Config").exists(),"unreviewed source default build/config settings")
    in_files={}
    scopes=("app","src/Office","src/Browser","src/Compare","web") if version in ("0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1") else ("app","src/Office","src/Browser","web")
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
    for n in ("README.md",EXAMPLE,*("web/"+f for f in web_files(version)),"src/Office/notices/OpenXML-SDK-LICENSE.txt",
              "launcher/run-skypilot","launcher/SkyPilot.desktop","launcher/CAPABILITIES.zh-CN.md","browser/README.md",*("browser/extension/"+q for q in BROWSER_MEMBERS)):
        in_files[n]=regular(root/n)
    if version in ("0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
        n="launcher/menu-registration.py";in_files[n]=regular(root/n)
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
        if k=="packageSources": ET.SubElement(part,"add",key="pinned-linux-packages",value=str(HERE/"input"))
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
        styles=set()
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            require(len(a)==len(attrs),"duplicate attribute in shipped page")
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
    parser=Inventory();parser.feed(path.read_text(encoding="utf-8"));parser.close()
    require(parser.session==1 and "/app.js" in parser.scripts and "/styles.css" in parser.styles,
            "missing unique session bootstrap or packaged UI resource")
    if version in ("0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
        require("folder-workbooks" in parser.ids and len(parser.ids)>53,"new folder panel missing")
    if version in ("0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
        require({"desktop-apps","local-files","local-text","stock-compare","window-preview"}<=parser.ids,"workbench panels missing")
    return {"uniqueHtmlIds":len(parser.ids),"localScriptUrls":sorted(parser.scripts),"localCssUrls":sorted(parser.styles)}

def static_app(folder,*,require_web,version="0.4.0"):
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

def smoke(root,work,*,expected_marker=None,packed_launcher=False,version="0.4.0"):
    home=work/("launcher-disposable-home" if packed_launcher else "smoke-disposable-home");home.mkdir()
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
    with subprocess.Popen(argv,cwd=home,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,start_new_session=True) as child:
        def capture():
            path=work/("packed-launcher-smoke.log" if packed_launcher else "smoke.log")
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
                require((r.status==200 and "text/html" in ctype and len(body)>16) and
                        (expected_marker is None or expected_marker.encode() in body),"local workbench page did not return known successful HTML")
            finally:c.close()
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
                    "userDataReadByHarness":False,"modelRequests":0,"browserUI":"HTML_RESPONSE_ONLY_NOT_REAL_BROWSER"}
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
    for n in ("http_integration.py",*(("folder-workbooks.test.mjs","http_lifecycle.py") if version in ("0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1") else ())):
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
    if version in ("0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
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
    doctor()
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}",label) and ".." not in label and not label.endswith("."),"unsafe run label")
    require(bool(web_manifest)==bool(web_pin),"source web manifest and independent pin must be provided together")
    if version in ("0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
        require(mode=="package" and web_manifest and web_pin and extra_checks,
                "this release requires an explicit frozen web digest and extracted package fixtures")
    web_pins=None
    if web_manifest:
        web_manifest=regular(web_manifest)
        require(digest(web_manifest)==web_pin,"web digest manifest does not match independently supplied pin")
        web_pins=read_hashes(web_manifest)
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
    shutil.copyfile(HERE/"start-skypilot.sh",release/"start-skypilot.sh")
    (release/"start-skypilot.sh").chmod(0o755)
    browser_state="NOT_PACKAGED";extension=None
    if mode!="probe":
        import shutil as fs_copy
        for f in ("run-skypilot","SkyPilot.desktop","CAPABILITIES.zh-CN.md"):
            fs_copy.copyfile(stage/"launcher"/f,release/f)
        (release/"run-skypilot").chmod(0o755)
        if version in ("0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"):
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
        example_file=release/EXAMPLE;example_file.parent.mkdir()
        shutil.copyfile(stage/EXAMPLE,example_file)
        require(digest(example_file)==EXAMPLE_PIN,"bundled example workbook not the approved synthetic fixture")
    proof={"scope":"SYNTHETIC_SDK_PROBE_ONLY" if mode=="probe" else "LINUX_PACKAGED_STATIC_ONLY",
           "sdk":"10.0.405","releaseVersion":version if mode!="probe" else None,"rid":"linux-x64","selfContained":True,"sourceManifestSha256":digest(work/"SOURCE-SHA256SUMS.txt"),
           "runtimeInputs":packs,"demoWorkbookSha256":EXAMPLE_PIN if mode!="probe" else None,"appPackageInputHashes":APP_PACKAGE_PINS,"static":static,"browserExtension":browser_state,"extensionFileHashes":extension,"browserRealSession":"NOT_RUN","windows":"NOT_RUN","remoteModelCalls":0}
    proof["systemCompatibility"]="This binary includes .NET 10.0.16 but relies on OS glibc/ICU/OpenSSL and was exercised only on the current Debian x86_64 environment."
    save_json(release/"STATIC-VERIFICATION.json",proof)
    manifest=release/"SHA256SUMS.txt";write_hashes(manifest,{n:digest(p) for n,p in inventory(release).items()})
    pin=digest(manifest)
    archive=work/("Synthetic-SDK-Probe-NOT-PRODUCT.tar.gz" if mode=="probe" else
                  f"SkyPilot-Linux-x64-v{version}.tar.gz")
    tar_dist(release,archive)
    unpacked=unpack_verify(archive,work/"re-extracted",pin)
    require(static_app(unpacked/"app",require_web=mode!="probe",version=version)==static,"post-extraction static results differ")
    if mode!="probe":
        require(all(digest(unpacked/"app/web"/n)==authored["web/"+n] for n in web_files(version)),"extracted UI bytes differ from frozen authored assets")
        require(digest(unpacked/"README.md")==authored["README.md"] and digest(unpacked/EXAMPLE)==EXAMPLE_PIN,"extracted quickstart/demo bytes differ")
    if extension is not None: require(static_extension(unpacked/"browser/extension")==extension,"extracted browser extension differs")
    findings=smoke(unpacked,work,expected_marker="SDK_RUNTIME_PROBE_ONLY" if mode=="probe" else None,version=version)
    wrapper_findings=smoke(unpacked,work,packed_launcher=True,version=version) if mode!="probe" else None
    check_manifest(unpacked,pin)  # Launcher must not have updated verified files in place.
    result={**proof,"smoke":findings,"packedNoOpenLauncher":wrapper_findings,"artifact":archive.name,"archiveSha256":digest(archive),"archiveBytes":archive.stat().st_size,
            "innerManifestSha256":pin,"filesVerified":len(inventory(unpacked))-1}
    if extra_checks:
        result["extractedReleaseTests"]=verify_extracted_release(source,unpacked,work,version)
        check_manifest(unpacked,pin)
    save_json(work/"VERIFIED-LINUX.json",result);write_hashes(work/"DIST-SHA256SUMS.txt",{archive.name:result["archiveSha256"]})
    if external:
        deliver.mkdir()
        for p in (archive.name,"VERIFIED-LINUX.json","DIST-SHA256SUMS.txt","SOURCE-SHA256SUMS.txt",
                  "smoke.log","packed-launcher-smoke.log","publish.log","extracted-package-http.log","extracted-folder-workbooks.log","extracted-lifecycle-http.log"):
            if (work/p).is_file():shutil.copyfile(work/p,deliver/p)
        require(digest(deliver/archive.name)==result["archiveSha256"],"durable package copy differs")
    print(json.dumps(result,ensure_ascii=False,indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="mode",required=True)
    sub.add_parser("pin")
    p1=sub.add_parser("probe");p1.add_argument("--label",required=True)
    b=sub.add_parser("package");b.add_argument("--source",type=Path,required=True);b.add_argument("--label",required=True)
    b.add_argument("--version",default="0.4.0",choices=("0.4.0","0.4.1","0.5.0","0.5.1","0.5.2","0.5.3","0.5.4","0.6.0","0.6.1","0.6.2","0.6.3","0.6.4","0.6.5","0.6.6","0.6.7","0.6.8","0.6.9","0.7.0","0.7.1"))
    b.add_argument("--web-manifest",type=Path);b.add_argument("--web-pin")
    b.add_argument("--tmp-build",action="store_true",help="build privately in /tmp and retain only verified outputs in the workspace")
    b.add_argument("--verify-release-tests",action="store_true",help="run existing local fixture assertions against extracted release artifacts")
    a=p.parse_args()
    try:
        if a.mode=="pin":
            print(json.dumps(runtime_input(),indent=2));return 0
        run(a.mode,getattr(a,"source",None),a.label,getattr(a,"version","0.4.0"),getattr(a,"web_manifest",None),
            getattr(a,"web_pin",None),getattr(a,"tmp_build",False),getattr(a,"verify_release_tests",False));return 0
    except (Error,OSError,ValueError,subprocess.SubprocessError,KeyError,ET.ParseError) as e:
        print(f"BLOCKED: {e}",file=sys.stderr);return 3
if __name__=="__main__":sys.exit(main())
