#!/usr/bin/env python3
"""Synthetic archive fixtures for read-only release pair verifier."""
import io,json,pathlib,sys,tarfile,tempfile,unittest,zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import verify_release_pair as v

def manifest(d):return ''.join(f'{v.sha(b)}  {n}\n' for n,b in sorted(d.items())).encode()
class Pair(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name);self.src=self.root/'candidate.zip';self.rt=self.root/'candidate.tar.gz'
  self.io='licenses/System.IO.Packaging-THIRD-PARTY-NOTICES.TXT';self.net='licenses/Microsoft.NETCore.App-THIRD-PARTY-NOTICES.TXT'
  self.office='src/Office/notices/OpenXML-SDK-LICENSE.txt';self.runtimeOffice='app/ThirdParty/Office/OpenXML-SDK-LICENSE.txt'
  self.version='0.9.10'; app=b'<Project><Version>0.9.10</Version></Project>'
  third=('Notices: '+self.io+' '+self.net+' '+self.office+' '+self.runtimeOffice).encode()
  self.s={'app/SkyPilot.LinuxDesk.csproj':app,'README.md':b'# Demo\n[Guide](docs/manual.md)\n','docs/manual.md':b'# Fictional guide\n','CHANGELOG.md':b'Candidate','THIRD-PARTY.md':third,
    'launcher/run-skypilot':b'fixture start','dist-tools/start-skypilot.sh':b'fixture startup',
    'web/index.html':b'synthetic page',self.io:b'Fictional\r\n',self.net:b'Fictional\n',self.office:b'Synthetic notice\n'}
  self.s['dist-tools/WEB-v0910-SHA256SUMS.txt']=manifest({'web/index.html':self.s['web/index.html']})
  self.r={k:self.s[k] for k in ['README.md','docs/manual.md','CHANGELOG.md','THIRD-PARTY.md',self.net]}
  self.r.update({'run-skypilot':self.s['launcher/run-skypilot'],'start-skypilot.sh':self.s['dist-tools/start-skypilot.sh'],'app/web/index.html':self.s['web/index.html'],
   self.runtimeOffice:self.s[self.office], 'STATIC-VERIFICATION.json':json.dumps({'releaseVersion':self.version,'remoteModelCalls':0,'scope':'LINUX_PACKAGED_STATIC_ONLY','windows':'NOT_RUN','browserRealSession':'NOT_RUN'}).encode()})
 def freeze(self,broken_runtime_manifest=False,broken_source_manifest=False):
  s=dict(self.s);r=dict(self.r);s['SHA256SUMS.txt']=manifest(s);r['SHA256SUMS.txt']=manifest(r)
  if broken_runtime_manifest:r['README.md']+=b'x'
  if broken_source_manifest:s['README.md']+=b'x'
  with zipfile.ZipFile(self.src,'w') as z:
   for n,b in s.items():
    i=zipfile.ZipInfo(n);i.create_system=3;i.external_attr=(0o100755 if n in ('launcher/run-skypilot','dist-tools/start-skypilot.sh') else 0o100644)<<16
    z.writestr(i,b)
  with tarfile.open(self.rt,'w:gz') as z:
   for n,b in r.items():
    i=tarfile.TarInfo('SkyPilot-Linux-x64/'+n);i.size=len(b);i.mode=0o755 if n in ('run-skypilot','start-skypilot.sh') else 0o644
    z.addfile(i,io.BytesIO(b))
  return v.file_hash(self.src),v.file_hash(self.rt)
 def verify(self,**kw):
  h,j=self.freeze(**kw);return v.verify(self.src,self.rt,h,j,self.version)
 def test_honest_pair(self):
  d=self.verify();self.assertEqual(d['source_manifest_records'],12);self.assertEqual(d['runtime_manifest_records'],10);self.assertEqual(d['web_assets_frozen_match'],1);self.assertFalse(d['main_project_license_present'])
 def test_bad_outer_hash(self):
  h,j=self.freeze()
  with self.assertRaises(v.VerificationError):v.verify(self.src,self.rt,h,'0'*64,self.version)
 def test_bad_runtime_manifest(self):
  with self.assertRaises(v.VerificationError):self.verify(broken_runtime_manifest=True)
 def test_bad_source_manifest(self):
  with self.assertRaises(v.VerificationError):self.verify(broken_source_manifest=True)
 def test_wrong_version_even_valid_archives(self):
  self.r['STATIC-VERIFICATION.json']=b'{"releaseVersion":"0.9.11","remoteModelCalls":0}'
  with self.assertRaises(v.VerificationError):self.verify()
 def test_wrong_packaged_web_even_valid_inner_hashes(self):
  self.r['app/web/index.html']=b'other fictional page'
  with self.assertRaises(v.VerificationError):self.verify()
 def test_wrong_notice_even_valid_inner_hashes(self):
  self.r[self.runtimeOffice]=b'different fictional notice'
  with self.assertRaises(v.VerificationError):self.verify()
 def test_broken_real_doc_link(self):
  del self.r['docs/manual.md']
  with self.assertRaises(v.VerificationError):self.verify()
 def test_missing_native_launcher_resource_even_valid_manifest(self):
  self.s['launcher/SkyPilot.desktop']=b'Fictional desktop entry'
  with self.assertRaisesRegex(v.VerificationError,'launcher resource'):
   self.verify()
  self.r['SkyPilot.desktop']=self.s['launcher/SkyPilot.desktop'];self.verify()
 def test_missing_reviewed_guide_even_without_markdown_link(self):
  self.s['docs/CHECKLIST-RESUME.zh-CN.md']=b'Fictional resume guide'
  with self.assertRaisesRegex(v.VerificationError,'reviewed source resource'):
   self.verify()
  self.r['docs/CHECKLIST-RESUME.zh-CN.md']=self.s['docs/CHECKLIST-RESUME.zh-CN.md'];self.verify()
 def test_source_fixture_inventory_not_deduced_from_runtime(self):
  self.s['examples/personal-desk-demo/meeting-notes.txt']=b'Fictional meeting note'
  with self.assertRaisesRegex(v.VerificationError,'reviewed source resource'):
   self.verify()
  self.r['examples/personal-desk-demo/meeting-notes.txt']=self.s['examples/personal-desk-demo/meeting-notes.txt'];self.verify()
 def test_source_only_templates_never_packaged(self):
  self.s['.github/ISSUE_TEMPLATE/bug_report.md']=b'Fictional source-only issue template'
  self.verify()
  self.r['.github/ISSUE_TEMPLATE/bug_report.md']=self.s['.github/ISSUE_TEMPLATE/bug_report.md']
  with self.assertRaisesRegex(v.VerificationError,'source-only issue templates'):
   self.verify()
 def test_new_landing_resource_matches_source(self):
  self.s['CONTRIBUTING.md']=b'Fictional contribution scope'
  self.s['docs/media/personal-work/demo.png']=b'Fictional screenshot fixture'
  self.r['CONTRIBUTING.md']=self.s['CONTRIBUTING.md']
  with self.assertRaisesRegex(v.VerificationError,'reviewed source resource'):
   self.verify()
  self.r['docs/media/personal-work/demo.png']=self.s['docs/media/personal-work/demo.png']
  self.verify()
 def test_declared_browser_scope_remains_static(self):
  d=json.loads(self.r['STATIC-VERIFICATION.json']);d['browserRealSession']='PASSED';self.r['STATIC-VERIFICATION.json']=json.dumps(d).encode()
  with self.assertRaisesRegex(v.VerificationError,'static proof scope'):
   self.verify()
if __name__=='__main__':unittest.main()
