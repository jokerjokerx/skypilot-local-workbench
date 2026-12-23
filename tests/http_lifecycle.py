#!/usr/bin/env python3
"""Linux-only v0.4.1 QA: genuine local HTTP, synthetic workbooks. No private inputs."""
from __future__ import annotations

import argparse
from contextlib import closing
import http.client
import io
import json
from pathlib import Path
import runpy
import socket
import sys
import tempfile
import time
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

OLD = Path(__file__).resolve().parent.parent/"skypilot-linux-daily"/"tests"/"http_integration.py"


def read_json(response):
    code, _, blob = response
    if not 200<=code<300:
        return code, None
    data=json.loads(blob)
    assert data.get("ok") is True
    return code, data


def require(value, label):
    if not value:
        raise AssertionError(label)


def with_spaced_warehouse(module):
    original,_ = module["fixture"]()
    source=io.BytesIO(original)
    output=io.BytesIO()
    xml=module["xml"]
    with ZipFile(source) as zin, ZipFile(output,"w",ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            data=zin.read(name)
            if name=="xl/worksheets/sheet1.xml":
                root=ET.fromstring(data)
                text=root.find(f".//{xml('c')}[@r='A2']/{xml('is')}/{xml('t')}")
                text.text+=" "
                text.set("{http://www.w3.org/XML/1998/namespace}space","preserve")
                data=ET.tostring(root,encoding="utf-8")
            zout.writestr(name,data)
    return output.getvalue()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline",action="store_true",help="expect v0.4 retained-view defects; still fail if an unrelated invariant breaks")
    parser.add_argument("--helper",type=Path,default=OLD)
    parser.add_argument("command",nargs=argparse.REMAINDER)
    args=parser.parse_args()
    cmd=args.command[1:] if args.command[:1]==["--"] else args.command
    if sys.platform!="linux" or not cmd:
        parser.error("Linux only; provide app command after --.")
    module=runpy.run_path(str(args.helper))
    require(module["verify_offline_interfaces"](),"only-loopback interfaces required")
    args.cwd=None
    args.node=None
    with tempfile.TemporaryDirectory(prefix=module["MARK"]+"-lifecycle-") as tmp:
        h=module["Harness"](args,cmd,Path(tmp))
        try:
            h.start()
            h.verify_page()
            dtype=module["TYPE"]
            sheet=module["SHEET"]
            payload,_=module["fixture"]()
            def post(k,body=None,**kwargs):
                route="/api/"+("workbook/" if k!="stop" else "")+k
                return h.request(route,method="POST",body=body,**kwargs)
            def preview(b,w):
                return post("preview",{"bookId":b,"worksheet":sheet,"warehouse":w})
            def paused_export(b,v):
                return post("export",{"bookId":b,"viewId":v})
            def load(source=payload):
                _,answer=read_json(post("import",source,mime=dtype,filename="合成样本.xlsx"))
                return answer
            def ready(warehouse="深圳"):
                book=load()["bookId"]
                _,v=read_json(preview(book,warehouse))
                return book,v["viewId"]
            def status(res): return res[0]

            # Tab A/B share the same bootstrap and service state by design in v0.4.
            token_a=h.token
            h.verify_page()
            shared=h.token==token_a
            print("TAB BOOTSTRAP:", "shared" if shared else "separate")
            if shared:
                b,v=ready()
                _,v2=read_json(preview(b,"广州"))
                require(v2["viewId"]!=v and status(paused_export(b,v))==409,"a newer shared preview invalidates the older capability")
                require(status(paused_export(b,v2["viewId"]))==200,"new view remains exportable")
                require(status(paused_export(b,v2["viewId"]))==409,"new view remains one-shot")
                print("PASS: shared tab state rotates old view; requires client invalidation communication to avoid stale visuals")
            elif args.baseline:
                raise AssertionError("v0.4 baseline did not show a shared bootstrap")

            b,v=ready()
            rogue=post("import",b"x",mime=dtype,origin="https://example.invalid")
            require(status(rogue)==403 and status(paused_export(b,v))==200,"denied origin must not damage legitimate active preview")
            print("PASS: unrelated denied request cannot revoke valid view")

            for kind,body,mime,want in [
                ("invalid content with valid type",b"not an XLSX",dtype,422),
                ("known empty input",b"",dtype,413),
                ("wrong content type",b"not an XLSX","text/plain",415),
                ("known oversize input",bytes(16*1024*1024+1),dtype,413),
            ]:
                b,v=ready()
                res=post("import",body,mime=mime,filename="替换尝试.xlsx")
                require(status(res)==want,kind+" rejection status")
                before=bool(h.stages())
                after=status(paused_export(b,v))
                expected_revoke=kind.startswith("invalid content") or not args.baseline
                require((after,before)==((409,False) if expected_revoke else (200,True)),kind+" replacement lifecycle mismatch")
                print(("PASS" if expected_revoke else "REPRODUCED BASELINE GAP")+": "+kind+
                      (" clears old workbook/view" if expected_revoke else " leaves old staged workbook and downloadable view"))

            a=load(with_spaced_warehouse(module))
            b=a["bookId"]
            require("深圳 " in a["warehousesBySheet"][sheet] and "深圳" in a["warehousesBySheet"][sheet],
                    "catalog must keep plain and trailing-space warehouse distinct")
            for scope,count in [("",6),("深圳 ",1),("深圳",3)]:
                _,v=read_json(preview(b,scope))
                require(v["view"]["rowCount"]==count and v["view"]["warehouse"]==scope,"literal filter count")
            status_no=v
            reply=preview(b,"不存在仓库")
            require(status(reply)==422 and "精确名称" in json.loads(reply[2])["error"],"typed missing warehouse is not blank/all")
            require(status(paused_export(b,status_no["viewId"]))==409,"missing filter must revoke old scope")
            print("PASS: blank/all, spaced exact, plain exact, and typed missing warehouse are distinct on server")

            if not args.baseline:
                _,current=read_json(preview(b,"深圳"))
                require(status(preview(b,"　 "))==400,"nonempty whitespace cannot broaden filter")
                require(status(paused_export(b,current["viewId"]))==409,"whitespace error cannot leave old filter exportable")
                b,v=ready()
                _,replacement=read_json(preview(b,"广州"))
                require(status(post("revoke-view",{"bookId":b,"viewId":v}))==200,"old revoke is idempotent")
                require(status(paused_export(b,replacement["viewId"]))==200,"late old revoke cannot invalidate a newer valid filter")
                _,current=read_json(preview(b,"深圳"))
                require(status(post("revoke-view",{"bookId":b,"viewId":current["viewId"]}))==200,"current exact revoke")
                require(status(paused_export(b,current["viewId"]))==409 and len(h.stages())==1,"view revoke keeps workbook, not download authorization")
                b,v=ready()
                require(status(post("clear",{}))==200 and not h.stages(),"dedicated workbook clear discards staging")
                require(status(paused_export(b,v))==409,"dedicated workbook clear also revokes export")
                print("PASS: typed whitespace rejects; exact revocation affects only its own view; workbook clear fully discards scope")

            # Deterministic pause: request advertises an exact Content-Length, withholds its last byte,
            # and observes only the own private staging directory before asking the service to Stop.
            require(status(post("stop",{}))==200,"reset before paused import")
            with closing(http.client.HTTPConnection("127.0.0.1",h.port,timeout=5)) as paused:
                paused.putrequest("POST","/api/workbook/import")
                paused.putheader("Origin",h.base)
                paused.putheader("X-SkyPilot-Session",h.token)
                paused.putheader("Content-Type",dtype)
                paused.putheader("Content-Length",str(len(payload)))
                paused.endheaders(payload[:-1])
                deadline=time.monotonic()+5
                while not h.stages() and time.monotonic()<deadline:
                    time.sleep(.02)
                require(bool(h.stages()),"in-progress private input proven before Stop")
                require(status(post("stop",{}))==200,"stop during admitted but incomplete upload")
                try:
                    paused.send(payload[-1:])
                    response=paused.getresponse()
                    require(not 200<=response.status<300,"late uploaded bytes must not revive stopped upload")
                    response.read(32768)
                except (BrokenPipeError, ConnectionResetError, http.client.RemoteDisconnected, socket.timeout):
                    pass
            deadline=time.monotonic()+5
            while h.stages() and time.monotonic()<deadline:
                time.sleep(.02)
            require(not h.stages(),"after Stop pending stage removed")
            b,v=ready()
            require(status(paused_export(b,v))==200,"new workbook may complete after stopped upload")
            print("PASS: Stop during proven in-progress upload rejects/abandons late bytes, removes stage; new run works")
        finally:
            h.close()


if __name__=="__main__":
    main()
