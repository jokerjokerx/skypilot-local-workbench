#!/usr/bin/env python3
"""Independent Linux loopback integration test. Python 3 stdlib; synthetic XLSX only."""
from __future__ import annotations
import argparse
from contextlib import closing
import http.client
import io
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
from html.parser import HTMLParser
from urllib.parse import quote
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
DOCREL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TOKEN_HEADER = "X-SkyPilot-Session"
HEADERS = ["仓库", "商品", "单位", "数量"]
SHEET = "合成库存"
MARK = "SKYPILOT_SYNTHETIC_TEST_PRIVATE_PATH"
SUFFIX = "SKYPILOT_SYNTHETIC_ITEM"
MAX_RESPONSE = 3 * 1024 * 1024
SUCCESS = 0


def check(value, label):
    global SUCCESS
    if not value:
        raise AssertionError(label)
    SUCCESS += 1


def xml(part):
    return f'{{{NS}}}{part}'


def fixture(extra=0, variant=""):
    # Independent minimal OPC workbook built without OfficeLocal or OpenXML SDK.
    source = [
        ("深圳", SUFFIX, "箱", "8", ""),
        ("深圳", "合成乙", "箱", "-2", "hidden"),
        ("深圳", "合成散货", "斤", "3.125", ""),
        ("深圳", "合成待核", "箱", "999", "formula"),
        ("广州", "合成丙", "盒", "12", ""),
        ("南宁", "合成丁", "箱", "5", ""),
    ] + [("深圳", f"批量样例{i:03}", "箱", str(i+1), "") for i in range(extra)]
    data = ET.Element("worksheet", xmlns=NS)
    sd = ET.SubElement(data, "sheetData")
    for index, values in enumerate([(*HEADERS, "")] + source, 1):
        opt = {"r": str(index)}
        if values[4] == "hidden":
            opt["hidden"] = "1"
        row = ET.SubElement(sd, "row", opt)
        for column, value in enumerate(values[:4]):
            attrs = {"r": f"{'ABCD'[column]}{index}"}
            if index == 1 or column < 3:
                cell = ET.SubElement(row, "c", {**attrs, "t": "inlineStr"})
                ET.SubElement(ET.SubElement(cell, "is"), "t").text = value
            else:
                cell = ET.SubElement(row, "c", {**attrs, "t": "n"})
                if values[4] == "formula":
                    ET.SubElement(cell, "f").text = "1+1"
                ET.SubElement(cell, "v").text = value
    parts = {
        "[Content_Types].xml": ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'),
        "_rels/.rels": f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{DOCREL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{NS}" xmlns:r="{DOCREL}"><sheets><sheet name="{SHEET}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{DOCREL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": ET.tostring(data, encoding="UTF-8"),
    }
    if variant == "external-relationship":
        parts["xl/worksheets/_rels/sheet1.xml.rels"] = (f'<Relationships xmlns="{REL}">'
            f'<Relationship Id="rId1" Type="{DOCREL}/hyperlink" TargetMode="External" Target="https://example.invalid/synthetic"/>'
            '</Relationships>')
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        for name, value in parts.items():
            z.writestr(name, value)
    return stream.getvalue(), source


class Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.token = None
        self.urls = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "skypilot-session":
            self.token = a.get("content")
        for field in ("src", "href", "action", "poster"):
            if a.get(field):
                self.urls.append(a[field])


def reopen_xlsx(data, expected):
    with ZipFile(io.BytesIO(data)) as z:
        check(z.testzip() is None, "download is a complete ZIP")
        check(any(name.endswith("/workbook.xml") for name in z.namelist()), "download contains a workbook")
        sheets = [name for name in z.namelist() if re.search(r"/worksheets/[^/]+\.xml$", name)]
        check(len(sheets) == 1, "one independent output sheet")
        for name in z.namelist():
            if name.endswith(".rels"):
                root = ET.fromstring(z.read(name))
                check(all(rel.get("TargetMode") != "External" for rel in root), "download has only local OPC relationships")
        root = ET.fromstring(z.read(sheets[0]))
        check(not root.findall(f".//{xml('f')}"), "download has no copied formula, including stale-cache source fixture")
        all_rows = root.findall(f"./{xml('sheetData')}/{xml('row')}")
        def cells(row):
            out = {}
            for cell in row.findall(xml("c")):
                column = re.match(r"^[A-Z]+", cell.get("r", "")).group()
                v = cell.find(xml("v"))
                texts = cell.findall(f"./{xml('is')}/.//{xml('t')}")
                out[column] = v.text or "" if v is not None else "".join(t.text or "" for t in texts)
            return out
        headings = {value: col for col, value in cells(all_rows[0]).items()}
        check(all(n in headings for n in HEADERS), "download headers match expected inventory")
        viewed = [cells(row) for row in all_rows[1:]]
        only = [r for r in expected if r[0] == "深圳"]
        check(len(viewed) == len(only), "export includes all filtered rows, not only previewed rows")
        for actual, exp in zip(viewed, only):
            predicted = [*exp[:3], "" if exp[4] == "formula" else exp[3]]
            result = [actual.get(headings[n], "") for n in HEADERS]
            if result != predicted:
                raise AssertionError("independently reopened values or filtered order differs")
        check(True, "all filtered output values independently reopened; hidden row retained and unknown not treated as zero")
        if "来源行" in headings:
            want = [str(index) for index, r in enumerate(expected, 2) if r[0] == "深圳"]
            check([row.get(headings["来源行"]) for row in viewed] == want, "source row lineage survives export")


def verify_offline_interfaces():
    try:
        rows=Path("/proc/net/dev").read_text().splitlines()[2:]
        interfaces={line.split(":",1)[0].strip() for line in rows if ":" in line}
        return interfaces=={"lo"}
    except OSError:
        return False


class Harness:
    def __init__(self, options, cmd, tmp):
        self.a = options
        self.tmp = tmp
        self.token = ""
        self.base = ""
        self.port = 0
        self.logs = []
        self.output = queue.Queue()
        self.asset_paths = set()
        env_keys = {"PATH","LANG","LC_ALL","TZ","DOTNET_ROOT","DOTNET_ROOT_X64","LD_LIBRARY_PATH"}
        env = {k: v for k, v in os.environ.items() if k in env_keys}
        home = str(tmp)
        env.update(HOME=home, DOTNET_CLI_HOME=home, DOTNET_CLI_TELEMETRY_OPTOUT="1",
            DOTNET_NOLOGO="1", TMPDIR=home, XDG_DATA_HOME=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home,
            DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="1", DOTNET_GENERATE_ASPNET_CERTIFICATE="false")
        self.process = subprocess.Popen(cmd, cwd=options.cwd or home, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace")
        self.reader = threading.Thread(target=self.consume, daemon=True)
        self.reader.start()

    def consume(self):
        for line in self.process.stdout:
            line = line.rstrip()
            if len(self.logs) < 100:
                self.logs.append(line[:8192])
            if line.startswith("SKYPILOT_READY "):
                self.output.put(line)
        self.output.put(None)

    def start(self):
        ready = self.output.get(timeout=15)
        match = re.fullmatch(r"SKYPILOT_READY (http://127\.0\.0\.1:([0-9]{1,5}))/", ready or "")
        check(match and 0 < int(match.group(2)) < 65536, "readiness advertises exact IPv4 loopback")
        self.base, self.port = match.group(1), int(match.group(2))

    def request(self, path, *, method="GET", body=None, mime=None, origin=True, session=True, filename=None):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("test requests must use local absolute routes")
        headers = {}
        if method == "POST":
            if origin is not None:
                headers["Origin"] = self.base if origin is True else origin
            if session is not None:
                headers[TOKEN_HEADER] = self.token if session is True else session
            if isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
                mime = mime or "application/json"
            if mime:
                headers["Content-Type"] = mime
            if filename is not None:
                headers["X-SkyPilot-Filename"] = quote(filename, safe="")
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)) as conn:
            try:
                conn.request(method, path, body=body, headers=headers)
            except BrokenPipeError:
                # An HTTP implementation can send rejection before consuming a large body.
                pass
            response = conn.getresponse()
            result = response.read(MAX_RESPONSE+1)
            if len(result)>MAX_RESPONSE:
                raise AssertionError("test response exceeded bound")
            return response.status, dict((k.lower(),v) for k,v in response.getheaders()), result

    def parse(self, response, label, *, ok=True):
        code, headers, raw = response
        if ok:
            check(200 <= code < 300, f"{label}: expected 2xx, observed HTTP {code}")
            check(headers.get("content-type","").lower().startswith("application/json"), f"{label}: JSON response")
            answer = json.loads(raw)
            check(isinstance(answer,dict) and answer.get("ok") is True, f"{label}: positive result object")
        else:
            check(400 <= code < 500, f"{label}: expected clean rejection, observed HTTP {code}")
            check(not raw.startswith(b"PK") and "attachment" not in headers.get("content-disposition",""), f"{label}: no download emitted")
            if headers.get("content-type","").lower().startswith("application/json"):
                answer = json.loads(raw)
                check(isinstance(answer,dict) and answer.get("ok") is not True, f"{label}: no success claim")
            else:
                answer = None
        assert_private(raw, self.token, self.tmp)
        return answer

    def verify_page(self):
        code, headers, raw = self.request("/")
        check(code == 200 and "text/html" in headers.get("content-type", ""), "root is real HTML")
        csp=headers.get("content-security-policy","")
        directives={items[0]:items[1:] for item in csp.split(";") if (items:=item.split())}
        check(directives.get("default-src")==["'none'"] and directives.get("connect-src")==["'self'"] and
              directives.get("script-src")==["'self'"],"CSP forbids the page from requesting external APIs or scripts")
        check(headers.get("cache-control")=="no-store","bootstrap HTML is not cached")
        m = Meta()
        m.feed(raw.decode("utf-8"))
        check(isinstance(m.token,str) and len(m.token)>=16, "session discovered from page, not URL or hard-code")
        self.token = m.token
        assert_private(raw, "", self.tmp)
        check(self.token.encode() in raw and self.token not in self.base, "session credential not in URL")
        for url in m.urls:
            check(not re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*:|//)",url), "root page resource is local")
            p=url.split("?",1)[0].split("#",1)[0]
            if p.endswith((".js",".css")):
                self.asset_paths.add("/"+p.lstrip("/"))
        for url in sorted(self.asset_paths):
            code, _, raw = self.request(url)
            check(code==200, "same-origin asset is available")
            assert_private(raw, self.token, self.tmp)
            if url.endswith(".js") and self.a.node:
                run=subprocess.run([self.a.node, "--check","--input-type=module"],input=raw,capture_output=True,timeout=8)
                check(run.returncode==0, "served JavaScript passes independent Node syntax check")
        # Namespace test can establish that egress is unavailable, not nondeterministic app intent.
        print("Asset check: HTML resource attributes point to same origin; application logs checked separately.")

    def stages(self):
        return {p.relative_to(self.tmp).as_posix():p.stat().st_size
                for d in self.tmp.glob("skypilot-daily-*") if d.is_dir()
                for p in d.iterdir() if p.is_file()}

    def run(self):
        self.verify_page()
        post = lambda key, **kw: self.request(self.a.prefix+("workbook/" if key!="stop" else "")+key, method="POST", **kw)
        parse = self.parse
        def bad(key,label,*,status=None,**kw):
            response=post(key,**kw)
            if status is not None:
                check(response[0]==status,f"{label}: expected HTTP {status}, observed {response[0]}")
            return parse(response,label,ok=False)
        good = lambda key, label, **kw: parse(post(key, **kw),label)
        payload, original = fixture(extra=self.a.extra)
        preview = lambda b, w="深圳": {"bookId":b,"worksheet":SHEET,"warehouse":w}
        send = lambda b, v: {"bookId":b,"viewId":v}
        fake = b"This is plain text, not a workbook."
        bad("import","synthetic non-XLSX",body=fake,mime=TYPE,filename="invalid.xlsx")
        bad("import","absent Origin",body=payload,mime=TYPE,origin=None)
        bad("import","cross Origin",body=payload,mime=TYPE,origin="https://example.invalid")
        bad("import","absent session",body=payload,mime=TYPE,session=None)
        bad("import","wrong session",body=payload,mime=TYPE,session="wrong-test-session")
        bad("import","disallowed content type",body=payload,mime="text/plain")
        bad("import","forbidden external relationship in local fixture",body=fixture(variant="external-relationship")[0],mime=TYPE)
        bad("preview","malformed JSON",body=b'{"worksheet"',mime="application/json")
        # Both are valid empty JSON objects; only the body length differs.
        good("stop","JSON body accepted at the exact budget",body=b'{'+b' '*8190+b'}',mime="application/json")
        bad("stop","JSON body over the exact budget",status=400,body=b'{'+b' '*8191+b'}',mime="application/json")
        parse(self.request(self.a.prefix+"stop"),"GET is not a state-changing API",ok=False)
        parse(self.request(self.a.prefix+"stop?synthetic=1",method="POST",body={}),"API rejects query parameters",ok=False)
        bad("preview","unknown input fields rejected",body={"bookId":"x","worksheet":SHEET,"warehouse":"","unexpected":"synthetic"})
        bad("preview","duplicate allowed JSON keys denied",body=b'{"bookId":"a","bookId":"b","worksheet":"x","warehouse":""}',mime="application/json")
        check(not self.stages(),"failed imports leave no private staged workbook")
        named=good("import","path-like filename sanitized",body=payload,mime=TYPE,filename=f"/{MARK}/private.xlsx")
        check("/" not in named["filename"] and "private.xlsx"!=named["filename"],"server does not accept path as display name")
        if self.a.oversize_mib:
            size=self.a.oversize_mib*1024*1024+1
            oversized=payload+bytes(size-len(payload))
            bad("import","oversized body",status=413,body=oversized,mime=TYPE,filename="too-big.xlsx")
        first=good("import","first valid synthetic workbook",body=payload,mime=TYPE,filename="合成库存.xlsx")
        first_id=opaque(first,"bookId",self.token,self.base,self.tmp)
        check(first.get("filename")=="合成库存.xlsx","percent-encoded base filename roundtrips")
        check(SHEET in first.get("sheets", []), "selected file advertises its sheet")
        v1=good("preview","exact warehouse previews",body=preview(first_id))
        id1=opaque(v1,"viewId",self.token,self.base,self.tmp)
        view=v1["view"]
        expected=[r for r in original if r[0]=="深圳"]
        check(view.get("sheet")==SHEET and view.get("warehouse")=="深圳","view scopes named sheet and warehouse")
        check(view.get("rowCount")==len(expected) and view.get("unknownRows")==1 and view.get("hiddenRows")==1,"separate logical/hidden/unknown row counts")
        check(len(view.get("rows",[]))==min(len(expected),self.a.preview_max),"preview display cap leaves full logical count")
        units={unit["unit"]:unit for unit in view["units"]}
        check(set(units)=={"箱","斤"},"mixed units stay separate")
        check(units["箱"]["knownTotal"]==str(6+sum(range(1,self.a.extra+1))) and units["箱"]["unknownRows"]==1
              and units["斤"]["knownTotal"]=="3.125","full unit totals independently calculated; formula cache ignored")
        check(isinstance(view.get("warnings"),list),"view returns structured warnings")
        bad("preview","wrong session cannot preview",body=preview(first_id),session="bad")
        bad("export","wrong Origin cannot consume proof",body=send(first_id,id1),origin="https://example.invalid")
        bad("export","wrong book id cannot yield attachment",body=send("fake-book",id1))
        bad("export","wrong view id cannot yield attachment",body=send(first_id,"fake-view"))
        before=self.stages()
        dirs=list(self.tmp.glob("skypilot-daily-*"))
        check(len(dirs)==1 and (dirs[0].stat().st_mode & 0o777)==0o700,"private staging folder has mode 0700")
        check(len(before)==1 and next(iter(before.values()))==len(payload),"only one private XLSX source staged")
        export=post("export",body=send(first_id,id1))
        code, headers, raw=export
        check(200<=code<300 and headers.get("content-type","").split(";",1)[0]==TYPE,"download has portable XLSX MIME")
        check("attachment" in headers.get("content-disposition","").lower(),"download is explicit attachment")
        assert_private(headers.get("content-disposition","").encode(),self.token,self.tmp)
        reopen_xlsx(raw,original)
        check(self.stages()==before,"export leaves no new disk attachment")
        bad("export","one-shot view replay denied",body=send(first_id,id1))
        second=good("import","replace active workbook via octet-stream",body=payload,mime="application/octet-stream",filename="重新导入.xlsx")
        second_id=opaque(second,"bookId",self.token,self.base,self.tmp)
        check(second_id!=first_id,"a replacement workbook has a fresh capability")
        bad("preview","old book is stale after replacement",body=preview(first_id))
        bad("export","old book/view do not revive",body=send(first_id,id1))
        old=good("preview","current view before re-preview",body=preview(second_id))
        old_view=opaque(old,"viewId",self.token,self.base,self.tmp)
        new=good("preview","new filtered view",body=preview(second_id,"广州"))
        new_view=opaque(new,"viewId",self.token,self.base,self.tmp)
        check(new_view!=old_view and new["view"]["rowCount"]==1,"each preview binds a distinct filter and capability")
        bad("export","replaced view is stale",body=send(second_id,old_view))
        good("stop","stop active work",body={})
        check(not self.stages(),"stop removes staged input")
        bad("export","stop revokes active export",body=send(second_id,new_view))
        bad("preview","stop revokes active workbook",body=preview(second_id))
        good("import","fresh synthetic import after stop",body=payload,mime=TYPE,filename="重新开始.xlsx")

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        self.reader.join(timeout=2)
        combined = "\n".join(self.logs).encode()
        assert_private(combined, self.token, self.tmp)
        check(SUFFIX.encode() not in combined, "application stdout does not contain synthetic inventory text")
        if self.base:
            check(not self.stages(),"clean process shutdown removes private staged input")


def opaque(obj,key,token,base,tmp):
    field=obj.get(key)
    check(isinstance(field,str) and 1<=len(field)<=256 and field!=token and base not in field and str(tmp) not in field,
        key+" is a bounded opaque value, not the session or a path")
    return field


def assert_private(raw, token, tmp):
    # Never echo response text or the cookie in error output.
    check(MARK.encode() not in raw and str(tmp).encode() not in raw, "no test path or private file discriminator leaked")
    check(not token or token.encode() not in raw, "session token not echoed outside HTML bootstrap")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cwd",type=Path,help="optional runtime directory; default is fresh fixture-only directory")
    p.add_argument("--prefix",default="/api/",help="fixed API route prefix")
    p.add_argument("--extra",type=int,default=75,help="add this many synthetic preview records")
    p.add_argument("--preview-max",type=int,default=60,help="contract preview display row cap")
    p.add_argument("--oversize-mib",type=int,default=16,help="assert one byte above this request size is rejected; 0 skips")
    p.add_argument("--node",help="optional Node executable for served JavaScript syntax check")
    p.add_argument("--require-network-isolation",action="store_true",help="fail unless current Linux network namespace exposes only loopback")
    p.add_argument("command",nargs=argparse.REMAINDER,help="after '--', local server execution command with absolute paths")
    a=p.parse_args()
    cmd=a.command[1:] if a.command[:1]==["--"] else a.command
    if sys.platform!="linux" or not cmd or not 0<=a.extra<=1000 or not 1<=a.preview_max<=1000 or not 0<=a.oversize_mib<=32:
        p.error("Linux only; supply server command and bounded test options.")
    isolated=verify_offline_interfaces()
    if a.require_network_isolation:
        check(isolated,"network namespace contains only loopback")
    with tempfile.TemporaryDirectory(prefix=MARK+"-") as folder:
        h=Harness(a,cmd,Path(folder))
        try:
            h.start()
            h.run()
        finally:
            h.close()
    print(f"SkyPilot Linux HTTP: {SUCCESS} checks PASS; interface isolation {'VERIFIED' if isolated else 'NOT_VERIFIED'}; GUI NOT_RUN.")


if __name__=="__main__":
    main()
