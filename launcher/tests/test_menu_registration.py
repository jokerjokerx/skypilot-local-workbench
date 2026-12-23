"""Synthetic app-menu registration with a truly disposable profile and actual GIO.

Run with distro Python (PyGObject + GIO bindings) and a user-owned working directory:
    /usr/bin/python3 launcher/tests/test_menu_registration.py
No user-profile or actual app registration; no real browser or office data.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import monotonic, sleep
import unittest

ENTRY = "org.skypilot.LinuxDesk.desktop"
SRC = Path(__file__).resolve().parents[1] / "menu-registration.py"
GIO_PY = "/usr/bin/python3"
VALIDATE = shutil.which("desktop-file-validate")
POINT = r'''
import os, sys, gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
info = Gio.DesktopAppInfo.new(sys.argv[1])
assert info is not None and info.get_filename() == sys.argv[2]
assert info.get_name() == "SkyPilot"
# Remove Terminal=true in a synthetic in-memory copy only; test runner has no
# desktop terminal. Exact registered Exec string is parsed+launched by real GIO.
key = GLib.KeyFile()
key.load_from_file(info.get_filename(), GLib.KeyFileFlags.NONE)
assert key.get_boolean("Desktop Entry", "Terminal")
key.set_boolean("Desktop Entry", "Terminal", False)
fake = Gio.DesktopAppInfo.new_from_keyfile(key)
assert fake.get_executable() == "/bin/bash"
assert fake.launch([], None)
'''


class Menu(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix=".menu-synthetic-", dir=Path.cwd())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root/"HOME"
        self.data = self.root/"XDG Data"
        self.application = self.data/"applications"/ENTRY
        self.env = {"HOME":str(self.home),"XDG_DATA_HOME":str(self.data),
                    "XDG_DATA_DIRS":str(self.root/"system"),"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"}
        self.bundle = self.create("SkyPilot 中文 (开发) 06")

    def create(self, name):
        p = self.root/name
        p.mkdir()
        shutil.copy2(SRC,p/SRC.name)
        (p/"app").mkdir()
        for target in [p/"run-skypilot",p/"app"/"SkyPilot.LinuxDesk"]:
            target.write_text("""#!/bin/bash
[[ $# == 1 && $1 == --open ]] || exit 1
printf '%s\n%s\n' "${BASH_SOURCE[0]}" "$1" > "${BASH_SOURCE[0]%/*}/launched-for-test"
""",encoding="utf-8")
            target.chmod(0o700)
        return p

    def cli(self, action, bundle=None, env=None):
        with subprocess.Popen([GIO_PY,"-I",str((bundle or self.bundle)/SRC.name), action],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env or self.env,text=True) as proc:
            stdout, stderr = proc.communicate(timeout=8)
            return proc.returncode,stdout,stderr

    def test_clean_roundtrip_real_gio_and_idempotency(self):
        marker = self.bundle/"launched-for-test"
        self.assertEqual(self.cli("uninstall")[0],0)
        self.assertFalse(self.data.exists())
        self.assertEqual(self.cli("install")[0],0)
        self.assertFalse(marker.exists())  # install itself never launches
        original = self.application.read_bytes()
        stamp = self.application.stat().st_mtime_ns
        self.assertEqual(self.cli("install")[0],0)
        self.assertEqual(self.application.stat().st_mtime_ns,stamp)
        self.assertEqual(list(self.application.parent.iterdir()),[self.application])
        if VALIDATE:
            subprocess.run([VALIDATE,str(self.application)],check=True)
        run = subprocess.run([GIO_PY,"-I","-c",POINT,ENTRY,str(self.application)],
                         env=self.env, text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode,0,run.stderr)
        start=monotonic()
        while not marker.exists() and monotonic()-start<3:
            sleep(.02)
        self.assertEqual(marker.read_text().splitlines(),[str(self.bundle/"run-skypilot"),"--open"])
        self.assertEqual(self.application.read_bytes(),original)
        self.assertEqual(self.cli("uninstall")[0],0)
        self.assertFalse(self.application.exists())
        self.assertTrue(self.bundle.exists())
        self.assertEqual(self.cli("uninstall")[0],0)

    def test_adversarial_path_chars_rejected_before_writes(self):
        for name in ['假"引号','变量$HOME','字段%k','目录\\路径','行\n注入','命令`whoami`']:
            with self.subTest(name=name):
                candidate = self.create(name)
                self.assertEqual(self.cli("install",candidate)[0],1)
                self.assertFalse(self.data.exists())
                self.assertFalse((candidate/"launched-for-test").exists())

    def test_different_bundle_and_modified_entry_are_never_clobbered(self):
        self.assertEqual(self.cli("install")[0],0)
        original=self.application.read_bytes()
        another=self.create("新解压 SkyPilot")
        self.assertEqual(self.cli("install",another)[0],1)
        self.assertEqual(self.cli("uninstall",another)[0],1)
        self.assertEqual(self.application.read_bytes(),original)
        foreign=original.replace(b"Name=SkyPilot",b"Name=Not Owned")
        self.application.write_bytes(foreign)
        self.assertEqual(self.cli("install")[0],1)
        self.assertEqual(self.cli("uninstall")[0],1)
        self.assertEqual(self.application.read_bytes(),foreign)

    def test_symlink_or_special_entries_and_location_rejected(self):
        foreign=self.root/"untouched"
        foreign.write_text("sentinel")
        self.application.parent.mkdir(parents=True)
        self.application.symlink_to(foreign)
        for action in ("install","uninstall"):
            self.assertEqual(self.cli(action)[0],1)
        self.assertEqual(foreign.read_text(),"sentinel")
        self.application.unlink()
        os.mkfifo(self.application)
        for action in ("install","uninstall"):
            self.assertEqual(self.cli(action)[0],1)
        self.assertTrue(self.application.is_fifo())

        alias=self.root/"alias"
        alias.symlink_to(self.bundle,target_is_directory=True)
        self.assertEqual(self.cli("install",alias)[0],1)
        linked_xdg=self.root/"linked XDG"
        linked_xdg.symlink_to(self.data,target_is_directory=True)
        self.assertEqual(self.cli("install",env=dict(self.env,XDG_DATA_HOME=str(linked_xdg)))[0],1)
        self.assertEqual(self.cli("install",env=dict(self.env,XDG_DATA_HOME="relative"))[0],1)
        self.assertEqual(self.cli("install",env=dict(self.env,XDG_DATA_HOME="/"))[0],1)

        launch=self.bundle/"run-skypilot"
        launch.unlink()
        launch.symlink_to(foreign)
        self.assertEqual(self.cli("install")[0],1)
        self.assertEqual(foreign.read_text(),"sentinel")

    def test_foreign_writable_and_app_symlink_rejected(self):
        self.bundle.chmod(0o777)
        self.assertEqual(self.cli("install")[0],1)
        self.assertFalse(self.data.exists())
        self.bundle.chmod(0o755)
        (self.bundle/"app").rename(self.bundle/"moved-app")
        (self.bundle/"app").symlink_to(self.bundle/"moved-app",target_is_directory=True)
        self.assertEqual(self.cli("install")[0],1)
        self.assertFalse(self.data.exists())

    def test_default_xdg_and_removal_even_when_app_is_gone(self):
        env=dict(self.env)
        env.pop("XDG_DATA_HOME")
        self.assertEqual(self.cli("install",env=env)[0],0)
        path=self.home/".local"/"share"/"applications"/ENTRY
        self.assertTrue(path.is_file())
        (self.bundle/"run-skypilot").unlink()
        self.assertEqual(self.cli("uninstall",env=env)[0],0)
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
