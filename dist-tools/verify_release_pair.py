#!/usr/bin/env python3
"""Verify a frozen source ZIP and Linux tar.gz pair by actual archive bytes.
Read-only, no extraction, process launch, provider call, or git mutation.
"""
from __future__ import annotations
import argparse, hashlib, io, json, pathlib, posixpath, re, stat, tarfile, urllib.parse, zipfile
class VerificationError(ValueError): pass

def sha(b):return hashlib.sha256(b).hexdigest()

def safe_source_path(n):
    p=pathlib.PurePosixPath(n)
    return bool(n) and n==str(p) and not p.is_absolute() and ".." not in p.parts and "\\" not in n and not re.search(r"[\x00-\x1f]",n)
def parse_manifest(raw):
    out={}
    for l in raw.decode("utf-8").splitlines():
        if not re.match(r"^[a-f0-9]{64}  .+$",l):raise VerificationError("source manifest line is malformed")
        n=l[66:]
        if not safe_source_path(n) or n=="SHA256SUMS.txt" or n in out:raise VerificationError("source manifest path is malformed")
        out[n]=l[:64]
    if not out:raise VerificationError("empty source manifest")
    return out

def load_source(z):
    files={};seen=set();total=0
    excluded={".git",".agents",".codex",".aws",".local","__pycache__","node_modules","obj","bin"}
    for i in z.infolist():
        n=i.filename;p=pathlib.PurePosixPath(n);fmode=i.external_attr>>16
        if not safe_source_path(n) or n.casefold() in seen or i.is_dir() or stat.S_IFMT(fmode) not in (0,stat.S_IFREG):
            raise VerificationError("non-regular, duplicate, or invalid source archive member")
        if any(x.casefold() in excluded for x in p.parts) or tuple(p.parts[:2]) in (("dist-tools","runs"),("dist-tools","input")):
            raise VerificationError("generated or unreviewed source archive member")
        total+=i.file_size
        if i.file_size>8<<20 or total>32<<20 or len(files)>=8192:raise VerificationError("source archive bound exceeded")
        files[n]=z.read(i);seen.add(n.casefold())
    mf=parse_manifest(files["SHA256SUMS.txt"])
    if mf!={n:sha(b) for n,b in files.items() if n!="SHA256SUMS.txt"}:
        raise VerificationError("source content differs from reviewed manifest")
    return files,mf

def file_hash(p):
    with open(p,"rb") as f:
        h=hashlib.sha256()
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
        return h.hexdigest()
def require(ok,label):
    if not ok:raise VerificationError(label)
def tar_path(n):
    p=pathlib.PurePosixPath(n)
    require(n==str(p) and ".." not in p.parts and not p.is_absolute() and "\\" not in n and not re.search(r"[\x00-\x1f]",n),"unsafe tar member (name withheld)")
    require(p.parts and p.parts[0]=="SkyPilot-Linux-x64","unexpected tar prefix")
    return "/".join(p.parts[1:])
def manifest_rows(raw):
    out={}
    for l in raw.decode("utf-8").splitlines():
        require(re.match(r"^[a-f0-9]{64}  .+$",l),"invalid runtime manifest line")
        n=l[66:];require(tar_path("SkyPilot-Linux-x64/"+n)==n and n not in out,"manifest name rejected")
        out[n]=l[:64]
    return out
def verify(source,runtime,source_sha,runtime_sha,version):
    src=pathlib.Path(source); tar=pathlib.Path(runtime)
    require(src.stat().st_size<=32*(1<<20),"source archive too large")
    src_bytes=src.read_bytes();require(len(src_bytes)<=32*(1<<20) and sha(src_bytes)==source_sha,"source outer digest mismatch")
    with zipfile.ZipFile(io.BytesIO(src_bytes)) as z:sf,smanifest=load_source(z)
    # Read the bounded outer bytes once and use that same verified snapshot
    # for all inner parsing. A later change to the file cannot replace inputs.
    require(tar.stat().st_size<=128*(1<<20),"runtime archive too large")
    tar_bytes=tar.read_bytes()
    require(len(tar_bytes)<=128*(1<<20) and sha(tar_bytes)==runtime_sha,"runtime outer digest mismatch")
    file_records={}; observed=set(); kept={}; mode_records={}; total=0
    required_text={"SHA256SUMS.txt","README.md","CHANGELOG.md","THIRD-PARTY.md","STATIC-VERIFICATION.json"}|{n for n in sf if n.startswith("licenses/") and n.count("/")==1}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes),mode="r|gz") as t:
        for m in t:
            n=tar_path(m.name)
            require(n.casefold() not in observed,"duplicate or case-colliding tar entry"); observed.add(n.casefold())
            if m.isdir():continue
            require(bool(n) and m.isfile() and len(file_records)<10000,"non-regular or excessive tar entry")
            total+=m.size;require(total<=512*(1<<20) and m.size<=256*(1<<20),"archive content exceeds byte bound")
            with t.extractfile(m) as f:
                h=hashlib.sha256();bkeep=b"" if n in required_text or n.endswith(".md") else None
                if bkeep is not None: require(m.size<=4*(1<<20),"runtime metadata too large")
                for b in iter(lambda:f.read(1<<20),b""):
                    h.update(b)
                    if bkeep is not None:bkeep+=b
                if bkeep is not None:kept[n]=bkeep
            file_records[n]=h.hexdigest();mode_records[n]=m.mode
    require("SHA256SUMS.txt" in kept,"runtime manifest missing")
    inner=manifest_rows(kept["SHA256SUMS.txt"])
    require(inner=={n:h for n,h in file_records.items() if n!="SHA256SUMS.txt"},"runtime internal checksums differ")
    require(not any(n.startswith(".github/") for n in inner),"runtime includes source-only issue templates")
    proof=json.loads(kept["STATIC-VERIFICATION.json"].decode())
    require(proof.get("scope")=="LINUX_PACKAGED_STATIC_ONLY" and proof.get("windows")=="NOT_RUN" and proof.get("browserRealSession")=="NOT_RUN","static proof scope differs")
    require(proof.get("releaseVersion")==version and re.search(rb"<Version>"+re.escape(version.encode())+rb"</Version>",sf["app/SkyPilot.LinuxDesk.csproj"]),"candidate version mismatch")
    require(file_records["README.md"]==smanifest["README.md"] and file_records["CHANGELOG.md"]==smanifest["CHANGELOG.md"] and file_records["THIRD-PARTY.md"]==smanifest["THIRD-PARTY.md"],"release documentation mismatch")
    require(file_records["run-skypilot"]==smanifest["launcher/run-skypilot"] and bool(mode_records["run-skypilot"]&0o111),"runtime launcher bytes or executable bit differ")
    require(file_records["start-skypilot.sh"]==smanifest["dist-tools/start-skypilot.sh"] and bool(mode_records["start-skypilot.sh"]&0o111),"runtime startup entry mismatch")
    # Runtime launchers are relocated to package root. In addition to matching
    # common members, a reviewed source package must not silently omit its
    # selected runtime documentation/demo/extension files.
    for n in ("launcher/SkyPilot.desktop","launcher/CAPABILITIES.zh-CN.md","launcher/menu-registration.py"):
        if n in smanifest:require(inner.get(pathlib.PurePosixPath(n).name)==smanifest[n],"runtime launcher resource missing/changed")
    explicit_guides={
        "CONTRIBUTING.md",
        "docs/AI-ASSISTANT.zh-CN.md","docs/CORE-WORKFLOWS.zh-CN.md","docs/DEMO.md","docs/BETA-VERIFICATION.md",
        "docs/linux-runtime-guide.zh-CN.md","docs/NATIVE-DRAFT.zh-CN.md","docs/LOCAL-OCR.zh-CN.md","docs/DICTATION-AND-MODEL-CHECK.zh-CN.md",
        "docs/DOCX-HANDOFF.zh-CN.md","docs/IMAGE-MASK-AND-QUOTES.zh-CN.md","docs/PRESENTATION-AND-CHECKLIST.zh-CN.md",
        "docs/PROVIDER-PROTOCOLS.zh-CN.md","docs/NOTES-HANDOFF.zh-CN.md","docs/CHECKLIST-RESUME.zh-CN.md",
        "docs/RELEASE-ENGINEERING.zh-CN.md","docs/HANDOVER-TXT.zh-CN.md","docs/EXCERPT-TO-CHECKLIST.zh-CN.md","docs/AI-DRAFT-RESUME.zh-CN.md","docs/BUILD-INPUTS.zh-CN.md",
    }
    selected=[n for n in smanifest if n in explicit_guides or n.startswith(("examples/assistant-demo/","examples/personal-desk-demo/","docs/media/personal-assistant/","docs/media/personal-work/","browser/extension/"))]
    require(all(inner.get(n)==smanifest[n] for n in selected),"reviewed source resource missing/changed")
    # The runtime includes selected source docs, examples and browser extension;
    # require equality whenever the identical source-relative asset exists.
    same=[n for n in inner if n in smanifest and (n.startswith(("docs/","examples/","browser/","licenses/")))]
    require(all(inner[n]==smanifest[n] for n in same),"packaged authored asset or upstream notice differs")
    ui=f"dist-tools/WEB-v{version.replace('.','')}-SHA256SUMS.txt"
    # Candidate manifests use the compact numeric form (e.g. v0910).
    require(ui in sf,"version's web manifest missing")
    wp=parse_manifest(sf[ui])
    packedweb={n[4:]:h for n,h in inner.items() if n.startswith("app/web/")}
    require(wp==packedweb and all(smanifest.get(n)==h for n,h in wp.items()),"web bytes not frozen-source aligned")
    office_src="src/Office/notices/OpenXML-SDK-LICENSE.txt";office="app/ThirdParty/Office/OpenXML-SDK-LICENSE.txt"
    require(inner[office]==smanifest[office_src],"OpenXML notice missing/changed")
    net="licenses/Microsoft.NETCore.App-THIRD-PARTY-NOTICES.TXT"
    io_notice="licenses/System.IO.Packaging-THIRD-PARTY-NOTICES.TXT"
    require(kept[net].decode().splitlines()==sf[io_notice].decode().splitlines(),"System.IO.Packaging notice equivalence differs")
    tp=kept["THIRD-PARTY.md"].decode("utf-8")
    require(all(n in tp for n in (office_src,office,net,io_notice)),"notice paths not identified")
    require(proof.get("remoteModelCalls")==0,"do not certify external model use as local-only")
    relative_links=0
    for n,b in kept.items():
        if not n.endswith(".md"):continue
        for match in re.finditer(r"\]\(([^)\s]+)\)",b.decode("utf-8")):
            target=urllib.parse.unquote(match[1].split("#")[0])
            if not target or ":" in target:continue
            path=posixpath.normpath(posixpath.join(posixpath.dirname(n),target))
            require(path in inner or any(x.startswith(path.rstrip("/")+"/") for x in inner),"missing relative documentation link in archive")
            relative_links+=1
    return {
      "version":version,"source_archive_sha256":source_sha,"runtime_archive_sha256":runtime_sha,
      "source_bytes":len(src_bytes),"runtime_bytes":len(tar_bytes),
      "source_manifest_records":len(smanifest),"runtime_manifest_records":len(inner),
      "runtime_manifest_actual_bytes_match":True,"web_assets_frozen_match":len(wp),
      "common_packaged_docs_fixtures_notices_match":len(same),
      "release_docs_and_launchers_match":True,"license_notice_paths_and_bytes_match":True,"relative_runtime_doc_links_verified":relative_links,
      "main_project_license_present":any(n in sf for n in ("LICENSE","LICENSE.md","LICENSE.txt")),
      "sdk":proof.get("sdk"),"runtimes":proof.get("rid"),"scope":proof.get("scope"),
      "reported_remote_model_calls":proof.get("remoteModelCalls"),
      "windows_claim":proof.get("windows"),"browser_real_session_claim":proof.get("browserRealSession"),
      "note":"Static byte and metadata verification only. Archive sourceManifestSha256 is packager's staged subset digest, not the complete source ZIP digest. The build/test report remains separate."
    }
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source");parser.add_argument("runtime");parser.add_argument("--source-sha256",required=True);parser.add_argument("--runtime-sha256",required=True);parser.add_argument("--version",required=True)
    a=parser.parse_args()
    try:r=verify(a.source,a.runtime,a.source_sha256,a.runtime_sha256,a.version)
    except (VerificationError, ValueError, KeyError, OSError, zipfile.BadZipFile, tarfile.TarError) as e:parser.exit(2,f"Verification rejected ({type(e).__name__}); inspect input consistency privately.\n")
    print(json.dumps(r,ensure_ascii=False,indent=2))
