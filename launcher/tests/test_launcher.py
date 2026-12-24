#!/usr/bin/env python3
import json
import os
from pathlib import Path
import select
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

LAUNCHER = Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:43127/"
ANCHORS = {"files":"#local-files","text":"#local-text","window":"#window-preview",
           "inventory":"#stock-workbench","compare":"#stock-compare"}
MOCK = """#!/usr/bin/python3
import json, os, sys, time
from pathlib import Path
cfg=json.loads(Path(__file__).with_name("mock-fixture.json").read_text())
Path(__file__).parent.parent.joinpath("test-child.json").write_text(json.dumps({
    "argv":sys.argv[1:],"cwd":os.getcwd(),"umask":os.umask(0o077),"pid":os.getpid(),"env":dict(os.environ)}))
if cfg.get("SKY_TEST_EXIT_BEFORE"):
    sys.exit(8)
if cfg.get("SKY_TEST_PARTIAL"):
    print("SKYPILOT_READY http://127.0.",end="",flush=True)
    time.sleep(15)
    sys.exit(0)
if cfg.get("SKY_TEST_CHUNKS"):
    for part in cfg["SKY_TEST_CHUNKS"].split("|"):
        print(part,end="",flush=True)
        time.sleep(.32)
    print("",flush=True)
    time.sleep(.3)
    sys.exit(0)
time.sleep(float(cfg.get("SKY_TEST_DELAY","0")))
print(cfg.get("SKY_TEST_LINE","SKYPILOT_READY http://127.0.0.1:43127/"),flush=True)
if cfg.get("SKY_TEST_AFTER"):
    print("private child diagnostics are not a browser URL",flush=True)
time.sleep(float(cfg.get("SKY_TEST_WAIT","15")))
sys.exit(int(cfg.get("SKY_TEST_EXIT","0")))
"""


class Launcher(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory(prefix="skylab-test-")
        self.addCleanup(self.workspace.cleanup)
        self.folder = Path(self.workspace.name, 'Bundle with spaces $ literal')
        self.folder.mkdir()
        (self.folder / "app").mkdir()
        self.launch = self.folder / "run-skypilot"
        shutil.copy2(LAUNCHER / self.launch.name, self.launch)
        self.app = self.folder / "app/SkyPilot.LinuxDesk"
        self.app.write_text(MOCK, encoding="utf-8")
        self.app.chmod(0o755)
        self.trace = self.folder / "test-child.json"
        self.opener_trace = self.folder / "test-opener.json"
        self.env = os.environ.copy()
        for key in list(self.env):
            if key in {"DISPLAY","WAYLAND_DISPLAY","BROWSER"} or key.startswith("SKY_TEST_"):
                self.env.pop(key)
        self.env.update(HOME=str(self.folder / "fixture-home"), SKY_TEST_OPENER_TRACE=str(self.opener_trace))
        self.app_settings = self.app.with_name("mock-fixture.json")

    def run_one(self, args=(), **values):
        self.app_settings.write_text(json.dumps(values))
        return subprocess.run([self.launch,*args],env=self.env|values,timeout=15,
                              capture_output=True,text=True)

    def begin(self, args=(), **values):
        self.app_settings.write_text(json.dumps(values))
        proc = subprocess.Popen([self.launch,*args],env=self.env|values,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        def cleanup():
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=6)
        self.addCleanup(cleanup)
        return proc

    def ready(self, proc, suffix=""):
        self.assertTrue(select.select([proc.stdout],[],[],5)[0], "readiness deadline")
        self.assertEqual(proc.stdout.readline(),URL+suffix+"\n")

    def fake_opener(self):
        # The production path is fixed and not configurable. Replace it only in the isolated
        # copy whose invocation tests desktop mode; the real default browser never starts.
        stub=self.folder / "test-xdg-open"
        stub.write_text("""#!/usr/bin/python3
import json,os,sys
from pathlib import Path
base=Path(__file__).parent
base.joinpath("test-opener.json").write_text(json.dumps({
    "argv":sys.argv[1:],"env":dict(os.environ)}))
cfg=json.loads(base.joinpath("app","mock-fixture.json").read_text())
sys.exit(int(cfg.get("SKY_TEST_OPEN_EXIT","0")))
""",encoding="utf-8")
        stub.chmod(0o755)
        self.launch.write_text(self.launch.read_text().replace("/usr/bin/xdg-open",'"'+str(stub)+'"'))
        # In the isolated copy the stub path must be quote-safe despite shell characters in the bundle directory.
        self.launch.write_text(self.launch.read_text().replace('$ literal','\\$ literal'))

    def test_no_open_default_keeps_local_service_and_cleans(self):
        before=set(Path("/tmp").glob("skypilot-linux.*"))
        proc=self.begin(OPENAI_API_KEY="mock-only",DOTNET_STARTUP_HOOKS="/no-mock-hook",
                        ASPNETCORE_URLS="http://0.0.0.0:12345",DISPLAY="faux",HTTP_PROXY="mock-only")
        self.ready(proc)
        created=set(Path("/tmp").glob("skypilot-linux.*"))-before
        self.assertEqual(len(created),1)
        temp=created.pop()
        self.assertEqual(stat.S_IMODE(temp.stat().st_mode),0o700)
        self.assertFalse((temp/"ready").exists(), "FIFO is already unlinked")
        app=json.loads(self.trace.read_text())
        self.assertEqual(app["argv"],[])
        self.assertEqual(Path(app["cwd"]),self.folder)
        self.assertEqual(app["umask"],0o077)
        self.assertEqual(app["env"]["TMPDIR"],str(temp))
        for key in ("OPENAI_API_KEY","ASPNETCORE_URLS","DOTNET_STARTUP_HOOKS","DISPLAY","HTTP_PROXY"):
            self.assertNotIn(key,app["env"])
        self.assertFalse(self.opener_trace.exists())
        proc.terminate()
        self.assertEqual(proc.wait(timeout=4),143)
        self.assertFalse(temp.exists())
        self.assertFalse(Path(f"/proc/{app['pid']}").exists())

    def test_explicit_no_open_with_desktop_env_does_not_open(self):
        self.fake_opener()
        proc=self.begin(("--no-open",),DISPLAY=":197",SKY_TEST_WAIT=".4")
        self.ready(proc)
        self.assertEqual(proc.wait(timeout=3),0)
        self.assertFalse(self.opener_trace.exists())

    def test_headless_open_degrades_to_url(self):
        result=self.run_one(("--open",),SKY_TEST_WAIT=".4")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,URL+"\n")
        self.assertIn("no graphical session",result.stderr)
        self.assertFalse(self.opener_trace.exists())

    def test_open_passes_only_verified_literal_and_clears_override(self):
        self.fake_opener()
        result=self.run_one(("--open",),WAYLAND_DISPLAY="wayland-fixture",BROWSER="do-not-launch",
                            SKY_TEST_WAIT=".4",SKY_TEST_AFTER="yes")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,URL+"\n")
        call=json.loads(self.opener_trace.read_text())
        self.assertEqual(call["argv"],[URL])
        self.assertNotIn("BROWSER",call["env"])
        self.assertEqual(call["env"]["WAYLAND_DISPLAY"],"wayland-fixture")

    def test_alternate_addresses_and_ports_rejected_before_open(self):
        self.fake_opener()
        for line in (
            "http://127.0.0.1:43127/",
            "SKYPILOT_READY https://127.0.0.1:43127/",
            "SKYPILOT_READY http://localhost:43127/",
            "SKYPILOT_READY http://[::1]:43127/",
            "SKYPILOT_READY http://127.0.0.2:43127/",
            "SKYPILOT_READY http://127.0.0.1:43127/path",
            "SKYPILOT_READY http://127.0.0.1:43127/?test=1",
            "SKYPILOT_READY http://127.0.0.1:43127/#x",
            "SKYPILOT_READY http://127.0.0.1:43127/ test",
            "SKYPILOT_READY http://127.0.0.1:43127@elsewhere.invalid/",
            "SKYPILOT_READY http://127.0.0.1:80/",
            "SKYPILOT_READY http://127.0.0.1:65536/",
            "SKYPILOT_READY http://127.0.0.1:04312/",
            "SKYPILOT_READY http://127.0.0.1:43127/\r",
            "SKYPILOT_READY "+("x"*128),
        ):
            with self.subTest(line=line):
                result=self.run_one(("--open",),DISPLAY=":197",SKY_TEST_LINE=line)
                self.assertEqual(result.returncode,1,result.stderr)
                self.assertEqual(result.stdout,"")
                self.assertFalse(self.opener_trace.exists())

    def test_each_deep_link_composes_verified_base_with_literal_anchor_only(self):
        self.fake_opener()
        for task,anchor in ANCHORS.items():
            with self.subTest(task=task):
                result=self.run_one(("--open-task",task),DISPLAY=":197",SKY_TEST_WAIT=".4",
                                    SKYPILOT_DESKTOP_CONTROL="1",BROWSER="mock-not-real")
                self.assertEqual((result.returncode,result.stdout),(0,URL+anchor+"\n"),result.stderr)
                self.assertEqual(json.loads(self.opener_trace.read_text())["argv"],[URL+anchor])
                app=json.loads(self.trace.read_text())
                self.assertEqual(app["argv"],[])
                self.assertNotIn("DISPLAY",app["env"])
                self.assertNotIn("SKYPILOT_DESKTOP_CONTROL",app["env"])

    def test_invalid_task_or_fragment_never_spawns_opener_or_service(self):
        self.fake_opener()
        for args in [("--open-task",),("--open-task",""),("--open-task","Files"),("--open-task","files#remote"),
                     ("--open-task","files;echo foo"),("--open-task","http://evil.invalid"),("--open-task","--desktop"),
                     ("--open-task","files","--desktop"),("--open-task=files",),("--url",URL)]:
            with self.subTest(args=args):
                result=self.run_one(args,DISPLAY=":197",SKY_TEST_WAIT=".4")
                self.assertEqual((result.returncode,result.stdout),(2,""))
                self.assertFalse(self.trace.exists())
                self.assertFalse(self.opener_trace.exists())
        result=self.run_one(("--open-task","files"),DISPLAY=":197",
                            SKY_TEST_LINE="SKYPILOT_READY "+URL+"#not-selected")
        self.assertEqual((result.returncode,result.stdout),(1,""))
        self.assertFalse(self.opener_trace.exists())

    def test_child_and_opener_environments_allow_only_what_mode_needs(self):
        self.fake_opener()
        setting=str(self.folder / "fixture defaults")
        result=self.run_one(("--desktop",),DISPLAY="unix:197.0",WAYLAND_DISPLAY="wayland-7",
                            XDG_CONFIG_HOME=setting,XDG_DATA_HOME=setting,XDG_DATA_DIRS="/usr/share:/usr/local/share",
                            XDG_RUNTIME_DIR="/tmp/fixture-runtime",XDG_CURRENT_DESKTOP="Xfce",LC_MESSAGES="C.UTF-8",
                            DBUS_SESSION_BUS_ADDRESS="unix:path=/tmp/synthetic-bus",BROWSER="synthetic",
                            OPENAI_API_KEY="fake",HTTP_PROXY="fake",HTTPS_PROXY="fake",ALL_PROXY="fake",
                            DOTNET_STARTUP_HOOKS="fake",NODE_OPTIONS="fake",PYTHONPATH="fake",
                            SKY_TEST_WAIT=".4")
        self.assertEqual((result.returncode,result.stdout),(0,URL+"\n"),result.stderr)
        app=json.loads(self.trace.read_text())["env"]
        opener=json.loads(self.opener_trace.read_text())["env"]
        self.assertEqual(app["SKYPILOT_DESKTOP_CONTROL"],"1")
        self.assertEqual(opener["DISPLAY"],"unix:197.0")
        self.assertEqual(opener["WAYLAND_DISPLAY"],"wayland-7")
        self.assertEqual(opener["XDG_CURRENT_DESKTOP"],"Xfce")
        self.assertEqual(opener["LC_MESSAGES"],"C.UTF-8")
        self.assertEqual(opener["XDG_CONFIG_HOME"],setting)
        self.assertEqual(opener["DBUS_SESSION_BUS_ADDRESS"],"unix:path=/tmp/synthetic-bus")
        for key in ("BROWSER","OPENAI_API_KEY","HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","DOTNET_STARTUP_HOOKS",
                    "NODE_OPTIONS","PYTHONPATH","SKY_TEST_OPENER_TRACE"):
            self.assertNotIn(key,app)
            self.assertNotIn(key,opener)
        self.assertNotIn("SKYPILOT_DESKTOP_CONTROL",opener)

    def test_remote_display_does_not_open_and_remote_bus_is_never_forwarded(self):
        self.fake_opener()
        result=self.run_one(("--open-task","text"),DISPLAY="elsewhere.invalid:197",SKY_TEST_WAIT=".4")
        self.assertEqual((result.returncode,result.stdout),(0,URL+ANCHORS["text"]+"\n"))
        self.assertIn("no graphical session",result.stderr)
        self.assertFalse(self.opener_trace.exists())
        result=self.run_one(("--open-task","text"),DISPLAY="somewhere.invalid:197",WAYLAND_DISPLAY="wayland-7",
                            DBUS_SESSION_BUS_ADDRESS="unix:path=/tmp/fictional;tcp:host=bad.invalid",
                            SKY_TEST_WAIT=".4")
        self.assertEqual(result.returncode,0,result.stderr)
        opener=json.loads(self.opener_trace.read_text())["env"]
        self.assertNotIn("DISPLAY",opener)
        self.assertNotIn("DBUS_SESSION_BUS_ADDRESS",opener)

    def test_open_failure_prints_url_and_keeps_result(self):
        self.fake_opener()
        result=self.run_one(("--open",),DISPLAY=":197",SKY_TEST_OPEN_EXIT="4",
                            SKY_TEST_WAIT=".4")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout,URL+"\n")
        self.assertIn("could not open",result.stderr)

    def test_complete_ready_line_split_across_multiple_reads(self):
        result=self.run_one(SKY_TEST_CHUNKS="SKYPILOT_|READY http://|127.0.0.1:43127/")
        self.assertEqual((result.returncode,result.stdout),(0,URL+"\n"),result.stderr)

    def test_partial_valid_prefix_followed_by_invalid_data_or_excess_never_opens(self):
        self.fake_opener()
        for chunks in ("SKYPILOT_READY http://|127.0.0.1:43127/|not-the-end", "SKYPILOT_READY|"+"x"*200):
            with self.subTest(chunks=chunks):
                result=self.run_one(("--open",),DISPLAY=":197",SKY_TEST_CHUNKS=chunks)
                self.assertEqual((result.returncode,result.stdout),(1,""))
                self.assertFalse(self.opener_trace.exists())

    def test_app_startup_failure_partial_and_exit_status(self):
        result=self.run_one(SKY_TEST_EXIT_BEFORE="yes")
        self.assertEqual((result.returncode,result.stdout),(1,""))
        self.assertIn("exited before becoming ready",result.stderr)
        result=self.run_one(SKY_TEST_PARTIAL="yes")
        self.assertEqual((result.returncode,result.stdout),(1,""))
        self.assertIn("Incomplete",result.stderr)
        result=self.run_one(SKY_TEST_WAIT=".4",SKY_TEST_EXIT="7")
        self.assertEqual((result.returncode,result.stdout),(7,URL+"\n"))
        self.assertIn("exited with status 7",result.stderr)

    def test_timeout_does_not_open_or_leave_app(self):
        result=self.run_one(SKY_TEST_DELAY="13")
        self.assertEqual((result.returncode,result.stdout),(1,""))
        self.assertIn("did not become ready",result.stderr)
        app=json.loads(self.trace.read_text())
        self.assertFalse(Path(f"/proc/{app['pid']}").exists())

    def test_no_caller_args_symlinked_launcher_or_executable(self):
        for args in [("--url",URL),("--no-open","--open"),(URL,),("--port=43127",)]:
            result=self.run_one(args)
            self.assertEqual(result.returncode,2)
            self.assertFalse(self.trace.exists())
        link=self.folder/"not-the-bundled-launcher"
        link.symlink_to(self.launch)
        result=subprocess.run([link],env=self.env,timeout=2,capture_output=True,text=True)
        self.assertEqual(result.returncode,1)
        self.assertFalse(self.trace.exists())
        other=self.app.with_name("not-the-bundled-app")
        self.app.rename(other)
        self.app.symlink_to(other)
        result=self.run_one()
        self.assertEqual(result.returncode,1)
        self.assertFalse(self.trace.exists())

    @unittest.skipUnless(shutil.which("desktop-file-validate"),"desktop validator optional")
    def test_relocatable_desktop_quoting_with_no_gui(self):
        desktop=self.folder/"SkyPilot.desktop"
        original=(LAUNCHER/desktop.name).read_text(encoding="utf-8")
        desktop.write_text(original)
        check=subprocess.run(["desktop-file-validate",desktop],capture_output=True,text=True,timeout=2)
        self.assertEqual(check.returncode,0,check.stderr)
        # Isolated headless parse/launch of same Exec line. Default browser cannot be called without display.
        desktop.write_text(original.replace("Terminal=true","Terminal=false"))
        # GIO's command-line "gio launch" loads a key file without a filename association,
        # and therefore discards %k. DesktopAppInfo from a filename retains it like a desktop shell.
        self.app_settings.write_text(json.dumps({"SKY_TEST_WAIT":".4"}))
        program=("import gi,sys; from gi.repository import Gio; "
                 "a=Gio.DesktopAppInfo.new_from_filename(sys.argv[1]); assert a.launch([],None)")
        run=subprocess.run(["/usr/bin/python3","-c",program,str(desktop)],
                           env=self.env|{"SKY_TEST_WAIT":".4"},timeout=5,text=True,capture_output=True)
        if "No module named 'gi'" in run.stderr:
            self.skipTest("GLib Python bindings unavailable")
        self.assertEqual(run.returncode,0,run.stderr)
        self.assertEqual(run.stdout,URL+"\n",run.stderr)
        self.assertIn("no graphical session",run.stderr)
        got=json.loads(self.trace.read_text())
        self.assertEqual(Path(got["cwd"]),self.folder)
        self.assertFalse(self.opener_trace.exists())

    @unittest.skipUnless(shutil.which("desktop-file-validate"),"desktop validator optional")
    def test_gio_named_actions_pass_fixed_arguments_in_a_relocated_bundle(self):
        desktop=self.folder/"SkyPilot.desktop"
        desktop.write_text((LAUNCHER/desktop.name).read_text().replace("Terminal=true","Terminal=false"))
        test=subprocess.run(["desktop-file-validate",desktop],capture_output=True,text=True,timeout=3)
        self.assertEqual(test.returncode,0,test.stdout+test.stderr)
        self.app_settings.write_text(json.dumps({"SKY_TEST_WAIT":".3"}))
        program=("import gi,sys; from gi.repository import Gio;"
                 "a=Gio.DesktopAppInfo.new_from_filename(sys.argv[1]);"
                 "assert a.list_actions()==['Files','Text','Window','Inventory','Compare'];"
                 "a.launch_action(sys.argv[2],None)")
        for action in ("Files","Text","Window","Inventory","Compare"):
            with self.subTest(action=action):
                run=subprocess.run(["/usr/bin/python3","-c",program,str(desktop),action],
                                   env=self.env,timeout=5,capture_output=True,text=True)
                if "No module named 'gi'" in run.stderr:
                    self.skipTest("GLib Python bindings unavailable")
                self.assertEqual(run.returncode,0,run.stderr)
                self.assertEqual(run.stdout,URL+ANCHORS[action.lower()]+"\n",run.stderr)
                self.assertIn("no graphical session",run.stderr)
                self.assertFalse(self.opener_trace.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
