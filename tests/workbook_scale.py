#!/usr/bin/env python3
"""LinuxDesk workbook scale, independently generated/read synthetic XLSX. Loopback only."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import shutil
import statistics
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

WORKSPACE=Path(__file__).resolve().parent.parent
HELPER=WORKSPACE/"tests/http_integration.py"
SHA_FILES=("SkyPilot.LinuxDesk.dll","SkyPilot.Daily.Office.dll","SkyPilot.Daily.Browser.dll",
           "web/app.js","web/index.html","web/styles.css","web/folder-workbooks.mjs")


def need(ok,label):
    if not ok:
        raise AssertionError(label)


def sha(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data,"sha256").hexdigest()


def make(m,n):
    template,_=m["fixture"]()
    sheet=io.StringIO()
    sheet.write(f'<worksheet xmlns="{m["NS"]}"><sheetData>')
    head=["仓库","商品","单位","数量"]
    def cell(addr,value):
        return f'<c r="{addr}" t="inlineStr"><is><t>{value}</t></is></c>'
    sheet.write('<row r="1">'+''.join(cell(c+"1",v) for c,v in zip("ABCD",head))+'</row>')
    rows=[]
    for idx in range(1,n+1):
        line=idx+1
        wh="广州" if idx%4==0 else "深圳"
        sku=f"合成{idx:05}"
        unit="斤" if idx%2==0 else "箱"
        hidden=idx%41==0
        reason="missing" if idx%37==0 else "formula" if idx%53==0 else "known"
        qty=Decimal(idx%249)-Decimal("31.125") if reason=="known" else None
        rows.append((line,wh,sku,unit,qty,hidden,reason))
        sheet.write(f'<row r="{line}"'+(' hidden="1">' if hidden else '>'))
        sheet.write(cell(f"A{line}",wh)+cell(f"B{line}",sku)+cell(f"C{line}",unit))
        if reason=="formula":
            sheet.write(f'<c r="D{line}" t="n"><f>1+1</f><v>999999</v></c>')
        elif qty is not None:
            sheet.write(f'<c r="D{line}" t="n"><v>{qty}</v></c>')
        sheet.write('</row>')
    sheet.write('</sheetData></worksheet>')
    src=io.BytesIO(template)
    dst=io.BytesIO()
    sheet_xml=sheet.getvalue().encode("utf-8")
    with ZipFile(src) as zin,ZipFile(dst,"w",ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            zout.writestr(name,sheet_xml if name=="xl/worksheets/sheet1.xml" else zin.read(name))
    return dst.getvalue(),rows,len(sheet_xml)


def totals(rows):
    per=defaultdict(lambda:{"total":Decimal(0),"unknown":0,"known":0})
    for row in rows:
        q=row[4]; ent=per[row[3]]
        if q is None:
            ent["unknown"]+=1
        else:
            ent["known"]+=1;ent["total"]+=q
    return dict(per)


def check_preview(view,expected,scope):
    count=len(expected)
    need(view["warehouse"]==scope and view["rowCount"]==count,"exact scope and logical count")
    need(view["unknownRows"]==sum(r[4] is None for r in expected),"unknown count is not silently zero")
    need(view["hiddenRows"]==sum(r[5] for r in expected),"hidden rows correctly included")
    need(len(view["rows"])==min(60,count),"preview returned exactly bounded first 60")
    per=totals(expected)
    actual={u["unit"]:{"total":Decimal(u["knownTotal"]),"unknown":u["unknownRows"],"known":u["knownRows"]} for u in view["units"]}
    need(actual==per,"known and unknown totals reconciled by separate units")
    for r,wanted in zip(view["rows"],expected):
        got=(r["sourceRow"],r["warehouse"],r["product"],r["unit"],None if r["quantity"] is None else Decimal(r["quantity"]))
        need(got==wanted[:5],"all capped preview values match independent source")


def independent_reopen(m,buf,expected):
    x=m["xml"]
    with ZipFile(io.BytesIO(buf)) as f:
        need(f.testzip() is None,"valid delivered ZIP; CRC verified")
        files=[name for name in f.namelist() if re.search(r"/worksheets/[^/]+\.xml$",name)]
        need(len(files)==1,"one delivered worksheet")
        info=f.getinfo(files[0])
        root=ET.fromstring(f.read(info))
        need(not root.findall(f".//{x('f')}"),"no formula or cached formula executed/copied into download")
        rr=root.findall(f"./{x('sheetData')}/{x('row')}")
        need(len(rr)==len(expected)+1,"full delivered output independent count")
        sst=[n for n in f.namelist() if n.endswith("/sharedStrings.xml")]
        need(len(sst)<=1,"at most one shared strings part")
        shared=[] if not sst else ["".join(t.text or "" for t in si.findall(f".//{x('t')}"))
                    for si in ET.fromstring(f.read(sst[0])).findall(x("si"))]
        def by_col(row):
            result={}
            for c in row.findall(x("c")):
                column=re.match(r"^[A-Z]+",c.attrib["r"]).group()
                raw=c.findtext(x("v"))
                value="".join(t.text or "" for t in c.findall(f"./{x('is')}/.//{x('t')}")) if raw is None else raw
                kind=c.attrib.get("t")
                if kind=="s":
                    need(raw is not None and raw.isdecimal() and int(raw)<len(shared),"valid shared string index")
                    value=shared[int(raw)]
                result[column]=(value,kind)
            return result
        headings={v[0]:k for k,v in by_col(rr[0]).items()}
        need(set(headings)=={"仓库","商品","单位","数量","来源行","异常"},"six independent output columns")
        for row,wanted in zip(rr[1:],expected):
            data=by_col(row)
            item=lambda name:data.get(headings[name],("",None))
            q,kind=item("数量")
            saw=(int(item("来源行")[0]),item("仓库")[0],item("商品")[0],item("单位")[0],None if q=="" else Decimal(q))
            need(saw==wanted[:5],"all downloaded row lineage, blanks, units and exact decimals match")
            if wanted[4] is None:
                need(q=="" and kind!="n","unknown is blank, not formatted numeric zero")
            else:
                need(kind in ("n",None),"safe generated decimals remain numeric")
        counts=Counter(kind for _,event in ET.iterparse(io.BytesIO(f.read(info)),events=("start","end"))
                       for kind in [event.tag.split("}")[-1]])
        return {"all_rows_independently_reopened":len(rr)-1,"compressed_xlsx_bytes":len(buf),
                "worksheet_xml_bytes":info.file_size,"xml_element_event_count":sum(counts.values())}


def memory(pid):
    fields={}
    try:
        for row in Path(f"/proc/{pid}/status").read_text().splitlines():
            if row.startswith(("VmRSS:","VmHWM:")):
                name,value=row.split(":",1)
                fields[name+"_KiB"]=int(value.split()[0])
    except (OSError,ValueError):
        return None
    return fields or None


def elapsed(t):
    return round((time.perf_counter()-t)*1000,2)


def control(h,name,body):
    route="/api/"+("workbook/" if name!="stop" else "")+name
    return h.request(route,method="POST",body=body)


def read(m,h,response,stage):
    return h.parse(response,stage)


def one(m,h,src,all_rows,raw_xml,n,repeat,scope,cold):
    expected=[r for r in all_rows if not scope or r[1]==scope]
    measured={"source_rows":n,"run":repeat,"scope":"all" if not scope else "filtered","expected_rows":len(expected),
              "source_xlsx_bytes":len(src),"source_worksheet_xml_bytes":raw_xml,"first_round_in_process":cold,
              "memory_before":memory(h.process.pid)}
    t=time.perf_counter()
    ans=h.request("/api/workbook/import",method="POST",body=src,mime=m["TYPE"],filename=f"规模合成{n}.xlsx")
    measured.update(import_ms=elapsed(t),import_status=ans[0],memory_after_import=memory(h.process.pid))
    if 200<=ans[0]<300:
        book=read(m,h,ans,"scale import")["bookId"]
        st=h.stages()
        need(len(st)==1 and next(iter(st.values()))==len(src),"one private source staged at actual source length")
        t=time.perf_counter()
        res=control(h,"preview",{"bookId":book,"worksheet":m["SHEET"],"warehouse":scope})
        measured.update(preview_ms=elapsed(t),preview_status=res[0],memory_after_preview=memory(h.process.pid))
        if 200<=res[0]<300:
            body=read(m,h,res,"scale first preview")
            check_preview(body["view"],expected,scope)
            cap={"bookId":book,"viewId":body["viewId"]}
            measured.update(sampled_rows_returned=len(body["view"]["rows"]),logical_rows=body["view"]["rowCount"],
                unknown_rows=body["view"]["unknownRows"],hidden_rows=body["view"]["hiddenRows"])
            t=time.perf_counter()
            attachment=control(h,"export",cap)
            measured.update(export_http_ms=elapsed(t),export_status=attachment[0],memory_after_export=memory(h.process.pid))
            if 200<=attachment[0]<300:
                code,headers,data=attachment
                need(headers.get("content-type","").split(";",1)[0]==m["TYPE"] and
                    "attachment" in headers.get("content-disposition",""),"export response is a real workbook attachment")
                t=time.perf_counter()
                measured.update(independent_reopen(m,data,expected))
                measured.update(independent_reopen_ms=elapsed(t),outcome="verifiedExport")
            else:
                h.parse(attachment,"scale rejected export",ok=False)
                measured["outcome"]="exportRejectedAfterVerifiedPreview"
            replay=control(h,"export",cap)
            need(replay[0]==409 and "attachment" not in replay[1].get("content-disposition",""),"view is spent even after failed export")
            need(h.stages()==st,"no extra output file on disk created by export")
        else:
            h.parse(res,"scale rejected preview",ok=False)
            measured["outcome"]="previewRejected"
    else:
        h.parse(ans,"scale rejected import",ok=False)
        need(not h.stages(),"failed replacement cleans staging")
        measured["outcome"]="requestSizeRejected" if ans[0]==413 else "workbookPolicyRejectedAtImport"
    read(m,h,control(h,"stop",{}),"scale stop")
    need(not h.stages(),"Stop cleared all private staged sources")
    measured.update(cleanup_verified=True,memory_after_stop=memory(h.process.pid))
    return measured


def browser_one(path,m,h,src,all_rows):
    from playwright.sync_api import expect,sync_playwright
    origin=urlsplit(h.base)
    denied,page_errors=[],[]
    qty=len(all_rows)
    with sync_playwright() as p:
        chromium=p.chromium.launch(executable_path=str(path),headless=True,args=[
            "--disable-background-networking","--disable-sync","--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
        ctx=chromium.new_context(viewport={"width":1366,"height":850},service_workers="block",accept_downloads=True)
        def gate(route):
            url=urlsplit(route.request.url)
            if (url.scheme,url.netloc)!=(origin.scheme,origin.netloc):
                denied.append(True)
                route.abort()
            else: route.continue_()
        ctx.route("**/*",gate)
        page=ctx.new_page()
        page.on("pageerror",lambda _:page_errors.append(True))
        res=page.goto(h.base+"/")
        need(res is not None and res.ok,"actual app homepage")
        t=time.perf_counter()
        if page.locator("#stock-workbench").count() and not page.locator("#stock-workbench").get_attribute("open") == "":
            page.locator("#stock-workbench > summary").click()
        page.locator("#workbook").set_input_files({"name":"规模合成确认.xlsx","mimeType":m["TYPE"],"buffer":src})
        expect(page.locator("#status")).to_contain_text("请选择工作表")
        import_ms=elapsed(t)
        page.locator("#sheet").select_option(m["SHEET"])
        t=time.perf_counter()
        page.locator("#run-preview").click()
        expect(page.locator("#open-review")).to_be_enabled()
        preview_ms=elapsed(t)
        visible_table=page.locator("#rows tr").count()
        need(visible_table==min(60,qty),"actual Chromium DOM shows at most 60 rows")
        need(page.locator("#row-count").text_content().replace(",","")==str(qty),"actual Chromium full logical count")
        page.locator("#open-review").click()
        expect(page.locator("#review")).to_be_visible()
        expect(page.locator("#review-summary")).to_contain_text(format(qty,","))
        t=time.perf_counter()
        with page.expect_download() as got:
            page.locator("#confirm-export").click()
        attachment=got.value.path().read_bytes()
        export_ms=elapsed(t)
        expect(page.locator("#status")).to_contain_text("已交给浏览器下载副本")
        checked=independent_reopen(m,attachment,all_rows)
        page.locator("#stop").click()
        expect(page.locator("#status")).to_contain_text("已停止未交付的任务")
        need(not h.stages(),"browser Stop cleared private source")
        need(not denied and not page_errors,"no external browser request or page error")
        return {"browser_version":chromium.version,"source_rows":qty,"visible_DOM_rows":visible_table,
                "upload_to_ready_ms":import_ms,"preview_click_to_render_ms":preview_ms,
                "explicit_confirm_to_full_download_ms":export_ms,"external_browser_attempts":len(denied),
                "cleanup_verified":True,**checked}


def run(a):
    m=runpy.run_path(str(a.helper))
    need(sys.platform=="linux" and m["verify_offline_interfaces"](),"requires already-isolated Linux loopback; never modifies interfaces")
    need(a.app.name=="SkyPilot.LinuxDesk.dll" and a.app.is_file(),"compiled own app expected")
    units=["箱","斤"]
    evidence={"mode":"owned lab; synthetic only; names and counts are not real inventory","network":"only loopback, verified",
              "measurements":[], "units":units}
    with tempfile.TemporaryDirectory(prefix=m["MARK"]+"-scale-") as folder:
        tmp=Path(folder)
        app=tmp/"app"
        before={f:sha(a.app.parent/f) for f in SHA_FILES}
        shutil.copytree(a.app.parent,app)
        need(before=={f:sha(a.app.parent/f) for f in SHA_FILES}=={f:sha(app/f) for f in SHA_FILES},"stable frozen copy of tested build")
        evidence["tested_sha256"]=before
        cmd=[str(a.dotnet),str(app/a.app.name)] if a.dotnet else [str(app/"SkyPilot.LinuxDesk")]
        h=m["Harness"](SimpleNamespace(cwd=None,node=None),cmd,tmp)
        saved={}
        try:
            h.start()
            h.verify_page()
            evidence["initial_RSS"]=memory(h.process.pid)
            for n in (*a.nominal,*a.boundary):
                src,rows,XML=make(m,n)
                for run in range(1,(a.repeat if n in a.nominal else 1)+1):
                    result=one(m,h,src,rows,XML,n,run,"",not evidence["measurements"])
                    evidence["measurements"].append(result)
                    if result["outcome"]=="verifiedExport":
                        saved[n]=(src,rows,XML)
                    print(f"{n:,} #{run}: {result['outcome']}; import={result['import_ms']}ms, "
                          f"preview={result.get('preview_ms','N/A')}ms, export={result.get('export_http_ms','N/A')}ms, "
                          f"visible_api={result.get('sampled_rows_returned','N/A')}, reopened={result.get('all_rows_independently_reopened','N/A')}",
                          flush=True)
            if saved:
                selected=max(n for n in saved if n<=max(a.nominal))
                src,rows,XML=saved[selected]
                filtered=one(m,h,src,rows,XML,selected,1,"深圳",False)
                evidence["measurements"].append(filtered)
                evidence["filtered_demo"]={"source_rows":selected,"matching_rows":filtered["expected_rows"]}
                print(f"{selected:,} source / {filtered['expected_rows']:,} filtered: {filtered['outcome']}, "
                      f"reopened={filtered.get('all_rows_independently_reopened','N/A')}",flush=True)
            src,rows,XML=make(m,100)
            oversized=src+bytes(16*1024*1024+1-len(src))
            ans=h.request("/api/workbook/import",method="POST",body=oversized,mime=m["TYPE"],filename="合成超过字节限制.xlsx")
            need(ans[0]==413 and not h.stages(),"16 MiB + 1 definite HTTP request bound and cleanup")
            evidence["oversize_control"]={"bytes":len(oversized),"http_status":ans[0],"cleanup_verified":True}
            if a.chromium and saved:
                n=max(n for n in saved if n<=max(a.nominal))
                src,rows,_=saved[n]
                evidence["browser"]=browser_one(a.chromium,m,h,src,rows)
                print(f"Chromium {n:,}: {evidence['browser']['visible_DOM_rows']} DOM rows; "
                      f"reopened {evidence['browser']['all_rows_independently_reopened']:,} after explicit confirmation.",flush=True)
        finally:
            h.close()
    a.evidence.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    verified=[r for r in evidence["measurements"] if r["outcome"]=="verifiedExport"]
    need(bool(verified),"at least one full-world synthetic export must succeed")
    print("LIVE_LINUX_DLL_SHA256",evidence["tested_sha256"]["SkyPilot.LinuxDesk.dll"])
    print("Largest complete measured workload for this fixture shape:",max(r["logical_rows"] for r in verified))
    print("No throughput or production-performance extrapolation.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--app",type=Path,required=True)
    p.add_argument("--dotnet",type=Path)
    p.add_argument("--chromium",type=Path)
    p.add_argument("--helper",type=Path,default=HELPER)
    p.add_argument("--evidence",type=Path,default=Path("scale-evidence.json"))
    p.add_argument("--nominal",type=int,nargs="+",default=[100,1000,5000,10000])
    p.add_argument("--boundary",type=int,nargs="*",default=[11000,12000,12001])
    p.add_argument("--repeat",type=int,choices=(2,3),default=2)
    options=p.parse_args()
    need(all(1<=n<=12001 for n in options.nominal+options.boundary) and len(options.nominal)<=5 and len(options.boundary)<=5,
         "limit sweep to bounded synthetic tests through just above current policy")
    for key in ("app","dotnet","chromium"):
        value=getattr(options,key)
        if value:setattr(options,key,value.resolve())
    run(options)
