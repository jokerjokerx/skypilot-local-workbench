"""Private source delivery tests use only small invented project trees."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPT=Path(__file__).resolve().parents[1]/"source_bundle.py"

class SourceBundle(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="skypilot-source-tests-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"source"
        self.root.mkdir()
        self.src=self.root/"hello.txt"
        self.src.write_bytes(b"Fictional note\r\n")
        self.mf=self.root/"SHA256SUMS.txt"
        self.mf.write_text(hashlib.sha256(self.src.read_bytes()).hexdigest()+"  hello.txt\n",encoding="utf-8")

    def run_pack(self,name="source.zip",pin=None):
        f=Path(self.temp.name)/name
        p=subprocess.run([sys.executable,"-B",str(SCRIPT),"--source",str(self.root),
            "--output",str(f),"--manifest-pin",pin or hashlib.sha256(self.mf.read_bytes()).hexdigest()],
            capture_output=True,text=True,timeout=10)
        return p,f

    def test_repeated_source_seal_independent_timestamps(self):
        a,old=self.run_pack()
        self.assertEqual(a.returncode,0,a.stderr)
        os.utime(self.src,(1_000_000,1_000_000))
        b,new=self.run_pack("copy.zip")
        self.assertEqual(b.returncode,0,b.stderr)
        self.assertEqual(old.read_bytes(),new.read_bytes())
        with ZipFile(old) as z:
            self.assertEqual(z.namelist(),["hello.txt","SHA256SUMS.txt"])
            self.assertEqual(z.read("hello.txt"),self.src.read_bytes())
            self.assertEqual(z.read("SHA256SUMS.txt"),self.mf.read_bytes())
            self.assertIsNone(z.testzip())

    def test_wrong_pin_and_changed_bytes_never_create_output(self):
        p,f=self.run_pack(pin="0"*64)
        self.assertNotEqual(p.returncode,0)
        self.assertFalse(f.exists())
        self.src.write_text("changed")
        p,f=self.run_pack()
        self.assertNotEqual(p.returncode,0)
        self.assertFalse(f.exists())

    def test_nonmanifest_files_never_in_source_zip(self):
        (self.root/"unreviewed.txt").write_text("not selected")
        p,f=self.run_pack()
        self.assertEqual(p.returncode,0,p.stderr)
        with ZipFile(f) as z:self.assertNotIn("unreviewed.txt",z.namelist())

    def test_missing_member_and_existing_archive_not_overwritten(self):
        f=Path(self.temp.name)/"source.zip"
        f.write_bytes(b"keep old")
        p,_=self.run_pack()
        self.assertNotEqual(p.returncode,0)
        self.assertEqual(f.read_bytes(),b"keep old")
        f.unlink()
        self.src.unlink()
        p,_=self.run_pack()
        self.assertNotEqual(p.returncode,0)
        self.assertFalse(f.exists())

    def test_selected_symbolic_link_rejected(self):
        outside=Path(self.temp.name)/"outside-fixture"
        outside.write_bytes(self.src.read_bytes())
        self.src.unlink()
        self.src.symlink_to(outside)
        p,f=self.run_pack()
        self.assertNotEqual(p.returncode,0)
        self.assertFalse(f.exists())

if __name__=="__main__":unittest.main()
