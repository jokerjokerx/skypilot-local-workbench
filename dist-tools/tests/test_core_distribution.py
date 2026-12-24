"""Fast, offline author-side checks for the frozen release, no build and no provider calls."""
import importlib.util
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
DIST=ROOT/'dist-tools'
spec=importlib.util.spec_from_file_location('dist',DIST/'linux_dist.py')
dist=importlib.util.module_from_spec(spec);spec.loader.exec_module(dist)

class Distribution(unittest.TestCase):
    def test_exact_versioned_web_sets(self):
        for v,n in (('0.7.1',15),('0.8.0',17),('0.9.0',21),('0.9.1',23),('0.9.2',24),('0.9.3',24),('0.9.4',24),('0.9.5',25),('0.9.6',27),('0.9.7',29),('0.9.8',30),('0.9.9',30),('0.9.10',30),('0.9.11',30),('0.9.12',30),('0.9.13',31),('0.9.14',31)):
            with self.subTest(v=v): self.assertEqual(len(dist.web_files(v)),n)
        for version,manifest in (('0.7.1','WEB-v071-SHA256SUMS.txt'),('0.8.0','WEB-v080-SHA256SUMS.txt'),('0.9.0','WEB-v090-SHA256SUMS.txt'),('0.9.1','WEB-v091-SHA256SUMS.txt'),('0.9.2','WEB-v092-SHA256SUMS.txt'),('0.9.3','WEB-v093-SHA256SUMS.txt'),('0.9.4','WEB-v094-SHA256SUMS.txt'),('0.9.5','WEB-v095-SHA256SUMS.txt'),('0.9.6','WEB-v096-SHA256SUMS.txt'),('0.9.7','WEB-v097-SHA256SUMS.txt'),('0.9.8','WEB-v098-SHA256SUMS.txt'),('0.9.9','WEB-v099-SHA256SUMS.txt'),('0.9.10','WEB-v0910-SHA256SUMS.txt'),('0.9.11','WEB-v0911-SHA256SUMS.txt'),('0.9.12','WEB-v0912-SHA256SUMS.txt'),('0.9.13','WEB-v0913-SHA256SUMS.txt'),('0.9.14','WEB-v0914-SHA256SUMS.txt')):
            self.assertEqual(set(dist.read_hashes(DIST/manifest)),{'web/'+s for s in dist.web_files(version)})
        self.assertEqual(dist.web_files('0.9.0')-dist.web_files('0.8.0'),dist.CORE_WEB_FILES)
        self.assertEqual(dist.web_files('0.9.1')-dist.web_files('0.9.0'),{'core-settings.mjs','core-speak.mjs'})
        self.assertEqual(dist.web_files('0.9.2')-dist.web_files('0.9.1'),{'core-native-draft.mjs'})
        self.assertEqual(dist.web_files('0.9.3'),dist.web_files('0.9.2'))
        self.assertEqual(dist.web_files('0.9.4'),dist.web_files('0.9.3'))
        self.assertEqual(dist.web_files('0.9.5')-dist.web_files('0.9.4'),{'core-document.mjs'})
        self.assertEqual(dist.web_files('0.9.6')-dist.web_files('0.9.5'),{'vision-mask.mjs','quote-locator.mjs'})
        self.assertEqual(dist.web_files('0.9.7')-dist.web_files('0.9.6'),{'core-checklist.mjs','core-checklist-state.mjs'})
        self.assertEqual(dist.web_files('0.9.8')-dist.web_files('0.9.7'),{'provider-route.mjs'})
        self.assertEqual(dist.web_files('0.9.9'),dist.web_files('0.9.8'))
        with self.assertRaises(dist.Error):dist.web_files('0.9.15')

    def test_historical_feature_inheritance_requires_exact_reviewed_versions(self):
        # Independently recorded sequence through v0.9.9; future approved entries
        # must be appended deliberately, never inferred from a lexical comparison.
        historic = ('0.4.0','0.4.1','0.5.0','0.5.1','0.5.2','0.5.3','0.5.4',
                    '0.6.0','0.6.1','0.6.2','0.6.3','0.6.4','0.6.5','0.6.6','0.6.7','0.6.8','0.6.9',
                    '0.7.0','0.7.1','0.8.0','0.9.0','0.9.1','0.9.2','0.9.3','0.9.4','0.9.5',
                    '0.9.6','0.9.7','0.9.8','0.9.9')
        self.assertEqual(dist.RELEASE_ORDER[:len(historic)],historic)
        self.assertEqual(len(dist.RELEASE_ORDER),len(set(dist.RELEASE_ORDER)))
        for i,v in enumerate(historic):
            for j,feature in enumerate(historic):
                self.assertEqual(dist.has_feature(v,feature),i>=j,(v,feature))
            need=('start-skypilot.sh' if i>=28 else 'start-skypilot-v090-v097.sh' if i>=20
                  else 'start-skypilot-v080.sh' if i==19 else 'start-skypilot-legacy.sh')
            self.assertEqual(dist.starter_name(v),need)
        for v in ('0.9.099','0.9.999','0.4.2','0.8.1','0.9.9-beta',' 0.9.9','0.09.9','1.0.0',None):
            for func,args in ((dist.has_feature,(v,'0.9.0')),(dist.has_feature,('0.9.9',v)),
                              (dist.starter_name,(v,)),(dist.web_files,(v,))):
                with self.subTest(version=v,func=func.__name__),self.assertRaises(dist.Error):
                    func(*args)

    def test_current_package_guard_rejects_missing_or_stale_web_pin_before_staging(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); pinfile=root/'Web.txt';pinfile.write_text('fictional manifest')
            label='release-gate-no-mutations'; version='0.9.9'
            with patch.object(dist,'doctor'),patch.object(dist,'runtime_work') as work:
                with self.assertRaisesRegex(dist.Error,'explicit frozen web digest'):
                    dist.run('package',ROOT,label,version)
                with self.assertRaisesRegex(dist.Error,'explicit frozen web digest'):
                    dist.run('package',ROOT,label,version,pinfile,dist.digest(pinfile),extra_checks=False)
                with self.assertRaisesRegex(dist.Error,'does not match independently supplied pin'):
                    dist.run('package',ROOT,label,version,pinfile,'0'*64,extra_checks=True)
                with self.assertRaises(dist.Error):
                    dist.run('package',ROOT,label,'0.9.999')
                work.assert_not_called()

    def test_review_registry_rejects_incomplete_and_mistyped_tables(self):
        dist.check_registry()
        bad=dict(dist.RELEASE_DOCS)
        bad.pop('0.9.9')
        with patch.object(dist,'RELEASE_DOCS',bad),self.assertRaisesRegex(dist.Error,'release guide'):
            dist.check_registry()
        bad=dict(dist.RELEASE_DOCS)
        bad['0.9.9']=tuple(n for n in bad['0.9.9'] if n!=dist.ROUTE_DOC)
        with patch.object(dist,'RELEASE_DOCS',bad),self.assertRaisesRegex(dist.Error,'release guide'):
            dist.check_registry()
        for additions in (dist.WEB_ADDITIONS|{'0.9.099':frozenset({'typo.mjs'})},
                          dist.WEB_ADDITIONS|{'0.9.9':frozenset({'provider-route.mjs'})}):
            with patch.object(dist,'WEB_ADDITIONS',additions),self.assertRaisesRegex(dist.Error,'web addition'):
                dist.check_registry()

    def test_source_checkout_keeps_manifest_bytes(self):
        self.assertEqual((ROOT/'.gitattributes').read_bytes(),
                         b'# Keep archived bytes stable across Windows/Linux checkouts.\n* -text\n')

    def test_sealed_payload_manifest_exact_inventory(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);payload=root/'fixture.txt';payload.write_text('invented work note')
            manifest=root/'SHA256SUMS.txt';dist.write_hashes(manifest,{'fixture.txt':dist.digest(payload)})
            pin=dist.digest(manifest)
            dist.check_manifest(root,pin)
            extra=root/'unexpected.txt';extra.write_text('extra')
            with self.assertRaisesRegex(dist.Error,'inventory'):dist.check_manifest(root,pin)
            extra.unlink()
            payload.write_text('changed')
            with self.assertRaisesRegex(dist.Error,'bytes differ'):dist.check_manifest(root,pin)
            payload.unlink()
            with self.assertRaisesRegex(dist.Error,'inventory'):dist.check_manifest(root,pin)
            payload.write_text('invented work note');manifest.write_text('modified')
            with self.assertRaisesRegex(dist.Error,'inner integrity manifest changed'):dist.check_manifest(root,pin)
    
    def test_legacy_starter_pinned_identical(self):
        self.assertEqual(dist.digest(DIST/'start-skypilot-v080.sh'),'b095756422a731b9256d2ca484896eef8fd2c95bf3396d9aeb960a34a80ecea2')
        self.assertNotIn('SKYPILOT_AI_PROTOCOL',(DIST/'start-skypilot-v090-v097.sh').read_text())
        self.assertEqual(dist.digest(DIST/'start-skypilot-v090-v097.sh'),'cdf94917efa85d6074859af8fc26d0d103431a515ff3f9507591ce9c56c63a88')
        self.assertNotIn('SKYPILOT_AI_AUDIO_MODEL',(DIST/'start-skypilot-v080.sh').read_text())
        self.assertNotIn('SKYPILOT_AI_MODE',(DIST/'start-skypilot-legacy.sh').read_text())

    def test_current_html_requires_each_feature(self):
        source=(ROOT/'web/index.html').read_text().replace('<script type="module" src="/core-checklist.mjs"></script>','')
        with tempfile.TemporaryDirectory() as folder:
            page=Path(folder)/'index.html'
            page.write_text(source)
            self.assertGreater(dist.static_html(page,'0.9.5')['uniqueHtmlIds'],100)
            with self.assertRaisesRegex(dist.Error,'non-bundled'):dist.static_html(page,'0.9.4')
            source,n=re.subn(r'<script\b[^>]*\bsrc="/core-document\.mjs"[^>]*>\s*</script>','',source)
            self.assertEqual(n,1)
            page.write_text(source)
            self.assertGreater(dist.static_html(page,'0.9.4')['uniqueHtmlIds'],100)
            self.assertGreater(dist.static_html(page,'0.9.3')['uniqueHtmlIds'],100)
            self.assertGreater(dist.static_html(page,'0.9.2')['uniqueHtmlIds'],100)
            with self.assertRaisesRegex(dist.Error,'non-bundled'):dist.static_html(page,'0.9.1')
            with self.assertRaisesRegex(dist.Error,'non-bundled'):dist.static_html(page,'0.9.0')
            for token in ('core-native-draft.mjs','core-vision.mjs','core-voice.mjs','core-guided.mjs','core-hub.css','core-settings.mjs','core-speak.mjs','id="core-plan"','id="core-voice"','id="core-vision"'):
                with self.subTest(token=token):
                    page.write_text(source.replace(token,token.replace('core-','not-core-')))
                    with self.assertRaises(dist.Error):dist.static_html(page,'0.9.2')

    def test_new_scripts_required_not_merely_allowlisted(self):
        text=(ROOT/'web/index.html').read_text().replace('<script type="module" src="/core-checklist.mjs"></script>','')
        text,n=re.subn(r'<script\b[^>]*\bsrc="/core-document\.mjs"[^>]*>\s*</script>','',text)
        self.assertEqual(n,1)
        with tempfile.TemporaryDirectory() as folder:
            page=Path(folder)/'index.html'
            native,n=re.subn(r'<script\b[^>]*\bsrc="/core-native-draft\.mjs"[^>]*>\s*</script>', '',text)
            self.assertEqual(n,1)
            page.write_text(native)
            with self.assertRaisesRegex(dist.Error,'native draft handoff'):dist.static_html(page,'0.9.2')
            self.assertGreater(dist.static_html(page,'0.9.1')['uniqueHtmlIds'],100)
            for name in dist.SESSION_WEB_FILES:
                modified,n=re.subn(r'<script\b[^>]*\bsrc="/'+re.escape(name)+r'"[^>]*>\s*</script>', '',native)
                self.assertEqual(n,1)
                page.write_text(modified)
                with self.assertRaisesRegex(dist.Error,'session configuration or local read-aloud'):
                    dist.static_html(page,'0.9.1')
            legacy=re.sub(r'<script\b[^>]*\bsrc="/core-(?:settings|speak)\.mjs"[^>]*>\s*</script>','',native)
            page.write_text(legacy)
            self.assertGreater(dist.static_html(page,'0.9.0')['uniqueHtmlIds'],100)

    def test_v095_docx_entry_script_and_example_are_required(self):
        source=(ROOT/'web/index.html').read_text().replace('<script type="module" src="/core-checklist.mjs"></script>','')
        with tempfile.TemporaryDirectory() as folder:
            page=Path(folder)/'index.html'
            for before,after in (('id="core-document"','id="no-doc-panel"'),
                                 ('id="core-document-wrap"','id="no-doc-wrap"'),
                                 ('data-core-example="document"','data-core-example="no-doc"'),
                                 ('<script type="module" src="/core-document.mjs"></script>',''),
                                 ('data-core-example="document"','data-core-example="document"')):
                candidate=source.replace(before,after)
                if before==after:candidate+='\n<button type="button" data-core-example="document"></button>'
                self.assertNotEqual(source,candidate)
                page.write_text(candidate)
                with self.subTest(before=before), self.assertRaisesRegex(dist.Error,'DOCX'):
                    dist.static_html(page,'0.9.5')
        self.assertEqual(set(dist.release_fixtures('0.9.5'))-set(dist.release_fixtures('0.9.4')),{dist.DOCUMENT_FIXTURE})
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.5'])-set(dist.RELEASE_DOCS['0.9.4']),{dist.DOCUMENT_DOC})
        self.assertTrue((ROOT/dist.DOCUMENT_DOC).is_file())
        self.assertEqual(dist.digest(ROOT/dist.DOCUMENT_FIXTURE),dist.DOCUMENT_PIN)
        self.assertEqual(dist.digest(ROOT/'tests/fixtures/synthetic-meeting-minutes.docx'),dist.DOCUMENT_PIN)
        import zipfile
        with zipfile.ZipFile(ROOT/dist.DOCUMENT_FIXTURE) as z:
            self.assertEqual(z.namelist(),['[Content_Types].xml','_rels/.rels','word/document.xml'])
            self.assertNotIn(b'TargetMode',z.read('_rels/.rels'))
            self.assertNotIn(b'http://',z.read('word/document.xml').split(b'<w:body>',1)[1])

    def test_v096_parent_helper_imports_and_readback_controls(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            pairs={'core-vision.mjs':'vision-mask.mjs','ai-assistant.mjs':'quote-locator.mjs'}
            for name in (*pairs,*pairs.values()):(root/name).write_bytes((ROOT/'web'/name).read_bytes())
            self.assertEqual(dist.reviewed_helper_imports(root),pairs)
            for parent,required in pairs.items():
                original=(root/parent).read_text();(root/parent).write_text(original.replace('./'+required,'./absent.mjs'))
                with self.subTest(parent=parent),self.assertRaisesRegex(dist.Error,'helper import'):dist.reviewed_helper_imports(root)
                (root/parent).write_text(original)
            page=root/'index.html';source=(ROOT/'web/index.html').read_text().replace('<script type="module" src="/core-checklist.mjs"></script>','')
            page.write_text(source);self.assertGreater(dist.static_html(page,'0.9.6')['uniqueHtmlIds'],100)
            for candidate in ('ai-evidence-source','ai-evidence-check','ai-evidence-query','ai-evidence-options'):
                page.write_text(source.replace('id="'+candidate+'"','id="absent-'+candidate+'"'))
                with self.subTest(id=candidate),self.assertRaisesRegex(dist.Error,'quote verification controls'):dist.static_html(page,'0.9.6')
                self.assertGreater(dist.static_html(page,'0.9.5')['uniqueHtmlIds'],100)
        self.assertEqual(dist.release_fixtures('0.9.6'),dist.release_fixtures('0.9.5'))
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.6'])-set(dist.RELEASE_DOCS['0.9.5']),{dist.MASK_QUOTE_DOC})
        self.assertTrue((ROOT/dist.MASK_QUOTE_DOC).is_file())

    def test_v097_checklist_must_be_visible_and_mounted(self):
        src=(ROOT/'web/index.html').read_text()
        with tempfile.TemporaryDirectory() as folder:
            tmp=Path(folder);page=tmp/'index.html';page.write_text(src)
            self.assertIn('/core-checklist.mjs',dist.static_html(page,'0.9.7')['localScriptUrls'])
            with self.assertRaisesRegex(dist.Error,'non-bundled'):dist.static_html(page,'0.9.6')
            for before,after in [('id="core-checklist"','id="absent"'),('href="#core-checklist"','href="#absent"'),
                                 ('<script type="module" src="/core-checklist.mjs"></script>','')]:
                self.assertIn(before,src);page.write_text(src.replace(before,after))
                with self.assertRaisesRegex(dist.Error,'missing checklist'):dist.static_html(page,'0.9.7')
            parents={'core-vision.mjs':'vision-mask.mjs','ai-assistant.mjs':'quote-locator.mjs','core-checklist.mjs':'core-checklist-state.mjs'}
            for n in (*parents,*parents.values()):(tmp/n).write_bytes((ROOT/'web'/n).read_bytes())
            self.assertEqual(dist.reviewed_helper_imports(tmp,'0.9.7'),parents)
            text=(tmp/'core-checklist.mjs').read_text()
            for before in ('./core-checklist-state.mjs',"getElementById('core-checklist')"):
                self.assertIn(before,text);(tmp/'core-checklist.mjs').write_text(text.replace(before,'absent'))
                with self.assertRaises(dist.Error):dist.reviewed_helper_imports(tmp,'0.9.7')
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.7'])-set(dist.RELEASE_DOCS['0.9.6']),{dist.PRESENTATION_DOC})
        self.assertTrue((ROOT/dist.PRESENTATION_DOC).is_file())

    def test_v097_presentation_fixture_is_authored_reproducible_and_internal_only(self):
        import xml.etree.ElementTree as E, posixpath, zipfile, subprocess, sys
        f=ROOT/dist.PRESENTATION_FIXTURE
        self.assertEqual(f.stat().st_size,14805);self.assertEqual(dist.digest(f),dist.PRESENTATION_PIN)
        self.assertEqual(set(dist.release_fixtures('0.9.7'))-set(dist.release_fixtures('0.9.6')),{dist.PRESENTATION_FIXTURE})
        expected={'[Content_Types].xml','_rels/.rels','ppt/presentation.xml','ppt/_rels/presentation.xml.rels',
                  'ppt/theme/theme1.xml','ppt/slideMasters/slideMaster1.xml','ppt/slideMasters/_rels/slideMaster1.xml.rels',
                  'ppt/slideLayouts/slideLayout1.xml','ppt/slideLayouts/_rels/slideLayout1.xml.rels'}
        for i in range(1,4):expected.update((f'ppt/slides/slide{i}.xml',f'ppt/slides/_rels/slide{i}.xml.rels'))
        with zipfile.ZipFile(f) as z:
            self.assertEqual(set(z.namelist()),expected);self.assertEqual(len(z.infolist()),15);self.assertEqual(z.comment,b'')
            all_text=[]
            for entry in z.infolist():
                self.assertFalse(entry.extra or entry.comment);self.assertEqual(entry.date_time,(1980,1,1,0,0,0))
                x=E.fromstring(z.read(entry));all_text.extend(e.text for e in x.iter() if e.tag.endswith('}t'))
                if entry.filename.endswith('.rels'):
                    base=entry.filename.split('_rels',1)[0]
                    for el in x:
                        self.assertIsNone(el.get('TargetMode'));target=el.attrib['Target']
                        self.assertNotRegex(target,r'[:?#\\]');self.assertIn(posixpath.normpath(posixpath.join(base,target)),expected)
            self.assertEqual(set(all_text),{'本周交班记录','蓝色便签只作演示。','虚构隐藏文本框：不要添加。','本周待办','周五上午核对封面。','周一整理交班记录。','虚构隐藏备用页：不要添加。'})
        with tempfile.TemporaryDirectory() as folder:
            g=Path(folder)/'demo.pptx'
            subprocess.run([sys.executable,'-B',str(ROOT/'tools/make-presentation-demo.py'),str(g)],check=True,timeout=10)
            self.assertEqual(f.read_bytes(),g.read_bytes())

    def test_v098_requires_exact_selector_review_and_imports(self):
        src=(ROOT/'web/index.html').read_text()
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td);page=tmp/'index.html';page.write_text(src)
            self.assertGreater(dist.static_html(page,'0.9.8')['uniqueHtmlIds'],100)
            for old in ('id="ms-protocol"', 'id="ms-protocol-preview"', 'value="chat-completions" selected', 'value="responses"'):
                self.assertIn(old,src)
                page.write_text(src.replace(old, 'data-test="absent"'))
                with self.assertRaisesRegex(dist.Error,'explicit provider protocol'):dist.static_html(page,'0.9.8')
                self.assertGreater(dist.static_html(page,'0.9.7')['uniqueHtmlIds'],100)
            files=('core-settings.mjs','ai-assistant.mjs','core-vision.mjs','core-voice.mjs','provider-route.mjs')
            for n in files:(tmp/n).write_bytes((ROOT/'web'/n).read_bytes())
            self.assertEqual(set(dist.check_route_imports(tmp)),set(files[:-1]))
            for n in files[:-1]:
                orig=(tmp/n).read_text();(tmp/n).write_text(orig.replace('./provider-route.mjs','./missing.mjs'))
                with self.assertRaisesRegex(dist.Error,'provider route import'):dist.check_route_imports(tmp)
                (tmp/n).write_text(orig)
        self.assertEqual(dist.release_fixtures('0.9.8'),dist.release_fixtures('0.9.7'))
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.8'])-set(dist.RELEASE_DOCS['0.9.7']),{dist.ROUTE_DOC})

    def test_v099_notes_guide_and_existing_route_included(self):
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.9'])-set(dist.RELEASE_DOCS['0.9.8']),{dist.NOTES_DOC})
        self.assertTrue((ROOT/dist.NOTES_DOC).is_file())
        self.assertEqual(dist.release_fixtures('0.9.9'),dist.release_fixtures('0.9.8'))
        self.assertIn('provider-route.mjs',dist.web_files('0.9.9'))

    def test_v0914_landing_resources_pinned_and_templates_source_only(self):
        self.assertEqual(dist.web_files('0.9.14'),dist.web_files('0.9.13'))
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.14'])-set(dist.RELEASE_DOCS['0.9.13']),{'CONTRIBUTING.md'})
        prior=dist.release_fixtures('0.9.13');current=dist.release_fixtures('0.9.14')
        self.assertEqual(set(current)-set(prior),{
            'docs/media/personal-work/03-reviewed-excerpts-v0.9.12.png',
            'docs/media/personal-work/04-old-filename.png',
            'docs/media/personal-work/04-new-filename.png',
        })
        for n,h in current.items():self.assertEqual(dist.digest(ROOT/n),h)
        self.assertFalse(any(n.startswith('.github/') for n in current))
        self.assertTrue((ROOT/'.github/ISSUE_TEMPLATE/bug_report.md').is_file())
        self.assertTrue((ROOT/'.github/ISSUE_TEMPLATE/feature_request.md').is_file())

    def test_v0913_exact_shared_file_label_module(self):
        self.assertEqual(dist.web_files('0.9.13')-dist.web_files('0.9.12'),{'local-file-label.mjs'})
        self.assertIn(dist.BUILD_INPUTS_DOC,dist.RELEASE_DOCS['0.9.13'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);parents=('core-document.mjs','core-checklist.mjs','ai-assistant.mjs')
            for n in (*parents,'local-file-label.mjs'):(root/n).write_bytes((ROOT/'web'/n).read_bytes())
            self.assertEqual(set(dist.check_file_label_imports(root)),set(parents))
            for n in parents:
                module=root/n;source=module.read_text()
                module.write_text(source.replace('./local-file-label.mjs','./removed-label.mjs'))
                with self.subTest(parent=n),self.assertRaisesRegex(dist.Error,'local file label'):
                    dist.check_file_label_imports(root)
                module.write_text(source)
            helper=root/'local-file-label.mjs';source=helper.read_text();self.assertIn('export function localFileLabel',source)
            helper.write_text(source.replace('export function localFileLabel','function localFileLabel'))
            with self.assertRaisesRegex(dist.Error,'local file label'):dist.check_file_label_imports(root)

    def test_v0912_manual_ai_draft_backup_shape(self):
        self.assertIn(dist.AI_DRAFT_RESUME_DOC,dist.RELEASE_DOCS['0.9.12'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);module=root/'ai-assistant.mjs'
            source=(ROOT/'web/ai-assistant.mjs').read_text()
            module.write_text(source)
            self.assertEqual(dist.check_ai_draft_backup(root),['prepareDraftBackup','readDraftBackup'])
            for before,after in (('export function prepareDraftBackup','function prepareDraftBackup'),
                    ('export function readDraftBackup','function readDraftBackup'),
                    ("root.id='adb-panel'","root.id='hidden-fixture'"),
                    ("'restore-confirm'","'other-action'"),
                    ('const backupUi=installDraftBackup','const backupUi=notMounted')):
                self.assertIn(before,source);module.write_text(source.replace(before,after))
                with self.subTest(before=before),self.assertRaisesRegex(dist.Error,'AI draft backup'):
                    dist.check_ai_draft_backup(root)

    def test_v0912_excerpt_checklist_handoff_shape(self):
        self.assertTrue(dist.has_feature('0.9.12','0.9.11'))
        self.assertIn(dist.EXCERPT_CHECKLIST_DOC,dist.RELEASE_DOCS['0.9.12'])
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            names=('core-document.mjs','core-checklist.mjs','core-checklist-state.mjs')
            for n in names:(root/n).write_bytes((ROOT/'web'/n).read_bytes())
            self.assertEqual(dist.check_excerpt_handoff(root),['selectedExcerptDraft','previewExcerptInput'])
            for name,before,after in (('core-document.mjs','selectedExcerptDraft','missing'),
                    ('core-checklist.mjs','previewExcerptInput','missing'),
                    ('core-checklist-state.mjs','export function previewExcerptInput','function previewExcerptInput'),
                    ('core-document.mjs',"'tasks-handoff'","'other-control'"),
                    ('core-checklist.mjs',"'skypilot:checklist-input'","'other-event'")):
                module=root/name;source=module.read_text();self.assertIn(before,source)
                module.write_text(source.replace(before,after))
                with self.subTest(name=name,before=before),self.assertRaisesRegex(dist.Error,'excerpt checklist'):
                    dist.check_excerpt_handoff(root)
                module.write_text(source)

    def test_v0911_reviewed_handover_download_shape(self):
        self.assertTrue(dist.has_feature('0.9.11','0.9.10'))
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.11'])-set(dist.RELEASE_DOCS['0.9.10']),
                         {dist.HANDOVER_DOC})
        self.assertEqual(dist.web_files('0.9.11'),dist.web_files('0.9.10'))
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);module=root/'core-document.mjs'
            source=(ROOT/'web/core-document.mjs').read_text()
            module.write_text(source);self.assertEqual(dist.check_handover_download(root),'reviewedHandoverDownload')
            for before,after in (('export function reviewedHandoverDownload','function reviewedHandoverDownload'),
                                 ("'clips-download'","'old-control'"),('reviewedHandoverDownload(clips,clipSnapshot)','notReviewed(clips,clipSnapshot)')):
                self.assertIn(before,source)
                module.write_text(source.replace(before,after))
                with self.subTest(missing=before),self.assertRaisesRegex(dist.Error,'handover download'):
                    dist.check_handover_download(root)

    def test_v0910_checkpoint_shape_and_inheritance(self):
        self.assertTrue(dist.has_feature('0.9.10','0.9.9'))
        self.assertFalse(dist.has_feature('0.9.9','0.9.10'))
        self.assertEqual(dist.web_files('0.9.10'),dist.web_files('0.9.9'))
        self.assertEqual(set(dist.RELEASE_DOCS['0.9.10'])-set(dist.RELEASE_DOCS['0.9.9']),
                         {dist.CHECKLIST_RESUME_DOC,dist.RELEASE_ENGINEERING_DOC})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for n in ('core-checklist.mjs','core-checklist-state.mjs'):
                (root/n).write_bytes((ROOT/'web'/n).read_bytes())
            symbols=dist.check_snapshot_imports(root)
            self.assertEqual(set(symbols),{'exportChecklistSnapshot','previewChecklistRestore','confirmChecklistRestore'})
            ui=root/'core-checklist.mjs';source=ui.read_text()
            for symbol in symbols:
                ui.write_text(source.replace(symbol,'unused_'+symbol))
                with self.subTest(symbol=symbol),self.assertRaisesRegex(dist.Error,'checklist snapshot'):
                    dist.check_snapshot_imports(root)
            ui.write_text(source)
            state=root/'core-checklist-state.mjs';source=state.read_text()
            for symbol in symbols:
                state.write_text(source.replace('export function '+symbol,'function '+symbol))
                with self.subTest(export=symbol),self.assertRaisesRegex(dist.Error,'checklist snapshot'):
                    dist.check_snapshot_imports(root)

    def test_v098_status_exact_endpoint_paths_and_fail_closed(self):
        prefix='https://provider.invalid:8443/teams/demo/v1'
        for protocol,suffix in [('responses','/responses'),('chat-completions','/chat/completions')]:
            expected={'protocol':protocol,'inferenceUrl':prefix+suffix,'audioUrl':prefix+'/audio/transcriptions'}
            self.assertEqual(dist.expected_route_status(expected,'remote',protocol),expected)
            for k in expected:
                bad={**expected,k:'wrong'}
                with self.assertRaises(dist.Error):dist.expected_route_status(bad,'remote',protocol)
                del bad[k]
                with self.assertRaises(dist.Error):dist.expected_route_status(bad,'remote',protocol)
            self.assertEqual(dist.expected_route_status({**expected,'audioUrl':''},'remote',protocol,audio=False)['audioUrl'],'')
        for off in ('mock','none'):
            empty={'protocol':'','inferenceUrl':'','audioUrl':''}
            self.assertEqual(dist.expected_route_status(empty,off,None),empty)
            for k in empty:
                with self.assertRaises(dist.Error):dist.expected_route_status({**empty,k:'not-empty'},off,None)
        self.assertTrue((ROOT/dist.ROUTE_DOC).is_file())

    def test_ocr_status_separates_supported_and_unavailable(self):
        supported={"ok":True,"available":True,"languages":["eng"],"reason":""}
        missing={"ok":True,"available":False,"languages":[],"reason":"synthetic unavailable"}
        self.assertIs(dist.check_local_ocr_status(supported),True)
        self.assertIs(dist.check_local_ocr_status(missing),False)
        for state in ({},None,{**missing,"reason":""},{**supported,"ok":False},{**supported,"languages":["chi_sim"]},
                      {**missing,"available":0},{**missing,"languages":["eng"]},{**supported,"reason":"unavailable"}):
            with self.subTest(state=state),self.assertRaises(dist.Error):
                dist.check_local_ocr_status(state)
        self.assertIn(dist.OCR_DOC,dist.RELEASE_DOCS["0.9.3"])
        self.assertNotIn(dist.OCR_DOC,dist.RELEASE_DOCS["0.9.2"])
        self.assertIn("CHANGELOG.md",dist.RELEASE_DOCS["0.9.3"])

    def test_v094_ocr_accepts_only_distinct_supported_language_subsets(self):
        from itertools import permutations
        def response(available,languages):
            return {"ok":True,"available":available,"languages":languages,"reason":"" if available else "unavailable"}
        all_langs=("eng","chi_sim","chi_tra")
        for n in (1,2,3):
            for items in permutations(all_langs,n):
                with self.subTest(languages=items):
                    for v in ('0.9.4','0.9.5','0.9.6','0.9.7'):self.assertIs(dist.check_local_ocr_status(response(True,list(items)),v),True)
                    if items!=("eng",):
                        with self.assertRaises(dist.Error):dist.check_local_ocr_status(response(True,list(items)),'0.9.3')
        self.assertIs(dist.check_local_ocr_status(response(False,[]),'0.9.4'),False)
        for active,bad in ((True,[]),(False,['chi_sim']),(True,['eng','eng']),(True,['chi_tra','chi_sim','chi_tra']),
                           (True,['chi_sim+eng']),(True,[{}]),(True,['fra']),(True,None),(True,'eng')):
            with self.subTest(available=active,languages=bad),self.assertRaises(dist.Error):
                dist.check_local_ocr_status(response(active,bad),'0.9.4')

    def test_v094_packaged_guide_and_actual_header_checks(self):
        files=set(dist.RELEASE_DOCS['0.9.4'])
        self.assertEqual(files-set(dist.RELEASE_DOCS['0.9.3']),{dist.DICTATION_DOC})
        self.assertTrue(all((ROOT/f).is_file() for f in files))
        for main in (True,False):
            grant='(self)' if main else '()'
            policy=f'camera=(), microphone={grant}, geolocation=(), display-capture={grant}, on-device-speech-recognition={grant}'
            dist.check_dictation_policy(policy,main)
            for altered in (policy.split(', on-device')[0],policy.replace('recognition='+grant,'recognition=*'),
                            policy+', microphone=()', policy.replace('camera=()','camera=(self)'),
                            policy.replace('microphone='+grant,'microphone=*'),policy+', invalid'):
                with self.subTest(main=main,policy=altered),self.assertRaises(dist.Error):
                    dist.check_dictation_policy(altered,main)

    def test_no_system_ocr_engine_or_language_files_in_distribution(self):
        dist.verify_system_ocr_not_bundled(('docs/LOCAL-OCR.zh-CN.md','app/SkyPilot.LinuxDesk.dll'))
        for name in ('app/tesseract','app/prlimit','data/eng.traineddata','test/chi_sim.traineddata','test/chi_tra.traineddata','app/libtesseract.so.5','app/liblept.so.6'):
            with self.subTest(name=name), self.assertRaisesRegex(dist.Error,'bundled system OCR'):
                dist.verify_system_ocr_not_bundled([name])

    def test_only_reviewed_demo_bytes(self):
        for f,h in dist.CORE_FIXTURES.items():
            self.assertEqual(dist.digest(ROOT/f),h)
        import wave
        with wave.open(str(ROOT/'examples/assistant-demo/voice-note.wav')) as w:
            self.assertEqual((w.getnchannels(),w.getsampwidth(),w.getframerate()),(1,2,16000))
            self.assertGreater(w.getnframes(),16000);self.assertLess(w.getnframes(),15*16000)
        import struct
        img=(ROOT/'examples/assistant-demo/cover-handoff.png').read_bytes()
        self.assertEqual(struct.unpack('>II',img[16:24]),(750,450))

    def test_feed_path_and_inventory_rejections(self):
        with tempfile.TemporaryDirectory() as folder:
            real=Path(folder)/'real';real.mkdir()
            alias=Path(folder)/'alias';alias.symlink_to(real,target_is_directory=True)
            for value in ('relative/feed','https://synthetic.invalid/feed',str(alias)):
                with self.subTest(d=value),patch.dict('os.environ',{'SKYPILOT_OFFLINE_INPUT_DIR':value}):
                    with self.assertRaises(dist.Error):dist.input_feed()
            with patch.dict('os.environ',{'SKYPILOT_OFFLINE_INPUT_DIR':str(real)}):
                self.assertEqual(dist.input_feed(),real)
                (real/'not-an-approved-package').write_text('synthetic')
                with self.assertRaisesRegex(dist.Error,'inventory'):dist.runtime_input()

if __name__=='__main__':unittest.main()
