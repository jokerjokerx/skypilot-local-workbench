import http.client,json,os,pathlib,re,select,shutil,subprocess,tempfile,urllib.parse
launcher=pathlib.Path(__file__).resolve().parent.parent
top=launcher.parent
sdk=top.parent/"skypilot-verify-tools"/"dotnet"/"dotnet"
bin=top/"app"/"bin"/"Release"/"net10.0"
assert (bin/"SkyPilot.LinuxDesk.dll").is_file()
with tempfile.TemporaryDirectory(prefix="native-smoke-",dir=launcher) as directory:
    pkg=pathlib.Path(directory)
    shutil.copytree(bin,pkg/"app")
    for file in ("index.html","styles.css","app.js"):
        shutil.copy2(top/"web"/file,pkg/"app"/"web"/file)
    shutil.copy2(launcher/"run-skypilot",pkg/"run-skypilot")
    # Test framework-dependent build without weakening the production launcher's environment.
    # Final release uses the natively published self-contained ELF, not this shim.
    exe=pkg/"app"/"SkyPilot.LinuxDesk"
    exe.write_text(f'#!/bin/bash\nprintf "%s\\n" "$TMPDIR" > "{pkg}/mock-tmpdir"\nexec "{sdk}" "{pkg}/app/SkyPilot.LinuxDesk.dll"\n')
    env=os.environ|{"ASPNETCORE_URLS":"http://0.0.0.0:32287","HTTP_PROXY":"http://127.0.0.1:1"}
    proc=subprocess.Popen([pkg/"run-skypilot","--no-open"],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    ready=""
    status=[]
    temps=[]
    try:
        assert select.select([proc.stdout],[],[],12)[0], "launcher did not return readiness"
        ready=proc.stdout.readline().strip()
        assert re.fullmatch(r"http://127\.0\.0\.1:[0-9]{4,5}/",ready), (ready,proc.poll())
        tmpdir=(pkg/"mock-tmpdir").read_text().strip()
        assert re.fullmatch(r"/tmp/skypilot-linux\.[A-Za-z0-9]{10}",tmpdir)
        temps.append(pathlib.Path(tmpdir))
        assert temps[0].is_dir()
        url=urllib.parse.urlsplit(ready)
        assert url.port != 32287
        client=http.client.HTTPConnection(url.hostname,url.port,timeout=2)
        origin=url.netloc
        client.request("GET","/",headers={"Host":origin})
        answer=client.getresponse()
        content=answer.read()
        assert answer.status==200 and b"__SKYPILOT_SESSION__" not in content
        status.append(answer.status)
        client.request("GET","/",headers={"Host":"invalid.localhost"})
        answer=client.getresponse()
        assert answer.status==403
        assert b"loopback" not in answer.read()
        status.append(answer.status)
        client.close()
    finally:
        proc.terminate()
        out,err=proc.communicate(timeout=7)
        assert proc.returncode==143,(ready,out,err,proc.returncode)
    remaining=[p for p in temps if p.exists()]
    assert not remaining,remaining
    print(json.dumps({"result":"PASS","app":"actual framework-dependent build via local SDK shim","launch":"no-open","http":status,"wrongHostRejected":True,"exitStatus":proc.returncode,"newRemainingTemp":len(remaining),"realBrowser":False}))
