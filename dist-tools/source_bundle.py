#!/usr/bin/env python3
"""Create a deterministic source ZIP from an independently approved source manifest."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path,PurePosixPath
import os
import stat
import sys
import tempfile
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

from linux_dist import Error, regular, require, parse_hashes

MAX_SOURCE_FILE=8*1024*1024
MAX_SOURCE_TOTAL=32*1024*1024
MANIFEST="SHA256SUMS.txt"
EXCLUDED_PARTS={".git",".agents",".codex",".aws",".tools","__pycache__","node_modules","bin","obj","artifacts"}

def source_zip(source:Path,output:Path,pin:str):
    root=regular(source,True)
    output=output.absolute()
    parent=regular(output.parent,True)
    output=parent/output.name
    require(not os.path.lexists(output),"source ZIP already exists")
    require(output.suffix.lower()==".zip","source bundle destination must be a ZIP")
    manifest_file=regular(root/MANIFEST)
    require(manifest_file.stat().st_size<2<<20,"oversized source manifest")
    manifest=manifest_file.read_bytes()
    require(hashlib.sha256(manifest).hexdigest()==pin,"source manifest pin mismatch")
    entries=parse_hashes(manifest)
    require(MANIFEST.casefold() not in {n.casefold() for n in entries},"manifest must not list itself")
    data={}; total=0
    for name in sorted(entries):
        parts=PurePosixPath(name).parts
        require(":" not in name and not name.startswith("/") and all(p.casefold() not in EXCLUDED_PARTS for p in parts)
                and tuple(p.casefold() for p in parts[:2])!=("dist-tools","runs"),
                "generated or unsupported source member selected")
        src=regular(root.joinpath(*parts))
        require(src.stat().st_size<=MAX_SOURCE_FILE,"source member exceeds 8 MiB")
        raw=src.read_bytes()
        total+=len(raw)
        require(len(raw)<=MAX_SOURCE_FILE and total<=MAX_SOURCE_TOTAL,"source bundle limit exceeded")
        require(hashlib.sha256(raw).hexdigest()==entries[name],"source member differs from reviewed manifest")
        data[name]=(raw,0o755 if src.stat().st_mode&0o111 else 0o644)
    data[MANIFEST]=(manifest,0o644)
    # Once local bytes have been verified, archive only those immutable snapshots.
    # Leave the exact destination untouched unless the archive has been reopened
    # and independently byte-checked. Hard-link installation fails if occupied.
    with tempfile.TemporaryDirectory(prefix=".source-bundle-",dir=parent) as tmp:
        candidate=Path(tmp)/"verified.zip"
        with ZipFile(candidate,"x",compression=ZIP_DEFLATED,compresslevel=9) as z:
            for name,(raw,mode) in data.items():
                item=ZipInfo(name,(2000,1,1,0,0,0))
                item.create_system=3
                item.compress_type=ZIP_DEFLATED
                item.external_attr=(stat.S_IFREG|mode)<<16
                z.writestr(item,raw,compresslevel=9)
        with ZipFile(candidate) as verified:
            require(verified.testzip() is None and verified.namelist()==list(data),"source ZIP failed reopen validation")
            require(all(verified.read(name)==raw for name,(raw,_) in data.items()),"source ZIP bytes changed")
        result={"sourceManifestSha256":pin,"archiveBytes":candidate.stat().st_size,
                "archiveSha256":hashlib.sha256(candidate.read_bytes()).hexdigest(),"entries":len(data)}
        os.link(candidate,output)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--manifest-pin",required=True,help="Independently verified SHA-256 of source SHA256SUMS.txt")
    args=parser.parse_args()
    try:
        print(json.dumps(source_zip(args.source,args.output,args.manifest_pin),sort_keys=True))
        return 0
    except (Error,OSError,ValueError) as e:
        print(f"BLOCKED: {e}",file=sys.stderr)
        return 3

if __name__=="__main__":sys.exit(main())
