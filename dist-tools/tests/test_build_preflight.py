"""Preflight tests: fake tool metadata and temporary homes only; no SDK download/build."""
from pathlib import Path
import importlib.util
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch, Mock
import subprocess

DIST=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('dist_preflight',DIST/'linux_dist.py')
dist=importlib.util.module_from_spec(spec);spec.loader.exec_module(dist)

class Preflight(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='sky-preflight-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.sdk=self.root/'sdk';self.sdk.mkdir()
        self.exe=self.sdk/'dotnet';self.exe.write_bytes(b'synthetic tool metadata');self.exe.chmod(0o755)
        self.which=lambda n: {'readelf':'/usr/bin/readelf','node':'/usr/bin/node'}.get(n)
        self.commands={'dotnet':b'10.0.405\n','node':b'v24.14.0\n','readelf':b'GNU readelf (fixture) 2.42\n'}
        self.runtime={'Microsoft.NETCore.App':{'sdkAssetsByteMatched':189},'Microsoft.AspNetCore.App':{'sdkAssetsByteMatched':143}}
        self.fake_run=Mock(side_effect=lambda args,**kwargs:SimpleNamespace(stdout=self.commands[Path(args[0]).name]))
        self.runtime_input=Mock(return_value=self.runtime)
        for obj,name,value in ((dist,'SDK',self.sdk),(dist,'HERE',self.root),(dist,'doctor',Mock()),(dist,'loopback_usable',Mock(return_value=True)),
                               (dist.shutil,'which',self.which),(dist.shutil,'disk_usage',lambda _:SimpleNamespace(free=2*(1<<30))),
                               (dist,'runtime_input',self.runtime_input),(dist.subprocess,'run',self.fake_run)):
            m=patch.object(obj,name,value);m.start();self.addCleanup(m.stop)

    def run_good(self,**kw):
        with patch.object(dist,'loopback_only',return_value=True):return dist.preflight(**kw)

    def test_success_scope_does_not_certify_build(self):
        result=self.run_good(release_tests=True,external=False)
        self.assertEqual(result['scope'],'PREREQUISITES_ONLY')
        self.assertEqual(result['sdk'],'10.0.405');self.assertEqual(result['node'],'24.14.0')
        self.assertTrue(result['loopbackOnly']);self.assertTrue(result['loopbackUsable']);self.assertEqual(result['build'],'NOT_RUN')
        self.assertEqual(result['runtimeInputs'],self.runtime)
        self.assertEqual(self.runtime_input.call_count,1)
        self.assertEqual(self.fake_run.call_count,3)
        for call in self.fake_run.call_args_list:
            self.assertEqual(call.args[0][1],'--version')
            env=call.kwargs['env']; self.assertEqual(env['DOTNET_CLI_TELEMETRY_OPTOUT'],'1')
            self.assertNotIn('OPENAI_API_KEY',env);self.assertNotIn('HTTP_PROXY',env)

    def test_missing_sdk_before_build_or_external_tools(self):
        self.exe.unlink()
        with self.assertRaisesRegex(dist.Error,'SDK.*not executable'):
            self.run_good(release_tests=True,external=False)
        self.fake_run.assert_not_called();self.runtime_input.assert_not_called()

    def test_missing_node_and_readelf(self):
        for name in ('node','readelf'):
            with self.subTest(name=name),patch.object(dist.shutil,'which',side_effect=lambda n:None if n==name else self.which(n)):
                with self.assertRaisesRegex(dist.Error,name):self.run_good(release_tests=True,external=False)
        self.fake_run.assert_not_called();self.runtime_input.assert_not_called()

    def test_nonisolated_and_insufficient_space_precede_runtime_input(self):
        with patch.object(dist,'loopback_only',return_value=False),self.assertRaisesRegex(dist.Error,'loopback'):
            dist.preflight(release_tests=True,external=False)
        with patch.object(dist.shutil,'disk_usage',return_value=SimpleNamespace(free=1024)),self.assertRaisesRegex(dist.Error,'free space'):
            self.run_good(release_tests=True,external=False)
        self.fake_run.assert_not_called();self.runtime_input.assert_not_called()

    def test_loopback_only_but_socket_not_usable(self):
        with patch.object(dist,'loopback_usable',return_value=False),self.assertRaisesRegex(dist.Error,'loopback.*TCP'):
            self.run_good(release_tests=True,external=False)
        self.fake_run.assert_not_called();self.runtime_input.assert_not_called()

    def test_external_scratch_with_full_delivery_disk(self):
        def space(path):return SimpleNamespace(free=(2<<30) if Path(path)==Path('/tmp') else 64<<20)
        with patch.object(dist.shutil,'disk_usage',side_effect=space),self.assertRaisesRegex(dist.Error,'delivery.*free space'):
            self.run_good(release_tests=True,external=True)
        self.fake_run.assert_not_called();self.runtime_input.assert_not_called()

    def test_unsupported_host(self):
        with patch.object(dist,'doctor',side_effect=dist.Error('unsupported host')),self.assertRaisesRegex(dist.Error,'unsupported host'):
            self.run_good(release_tests=True,external=False)
        self.fake_run.assert_not_called()

    def test_invalid_tool_versions_and_failed_commands(self):
        for name,wrong in (('dotnet',b'10.0.404'),('node',b'v18.0.0'),('node',b'invalid'),('readelf',b'unknown reader')):
            with self.subTest(tool=name):
                old=self.commands[name];self.commands[name]=wrong
                with self.assertRaisesRegex(dist.Error,name if name!='dotnet' else 'SDK'):
                    self.run_good(release_tests=True,external=False)
                self.commands[name]=old
        self.fake_run.side_effect=subprocess.CalledProcessError(1,['synthetic'])
        with self.assertRaisesRegex(dist.Error,'version check'):
            self.run_good(release_tests=True,external=False)
        self.runtime_input.assert_not_called()

    def test_missing_or_wrong_feed_pin_propagates_before_build(self):
        for label in ('offline source inventory differs','dependency digest differs','runtime differs'):
            self.runtime_input.side_effect=dist.Error(label)
            with self.subTest(label=label),self.assertRaisesRegex(dist.Error,label):self.run_good(release_tests=True,external=False)

    def test_release_package_preflight_failure_never_creates_build_run(self):
        pinned=Path(self.root/'web-pin');pinned.write_text('0'*64+'  web/index.html\n')
        with patch.object(dist,'preflight',side_effect=dist.Error('missing prerequisite')),patch.object(dist,'runtime_work') as work:
            with self.assertRaisesRegex(dist.Error,'missing prerequisite'):
                dist.run('package',self.root,'never-start','0.9.12',pinned,dist.digest(pinned),extra_checks=True)
            work.assert_not_called()

    def test_probe_scope_does_not_need_release_node_or_loopback(self):
        with patch.object(dist.shutil,'which',side_effect=lambda n:None if n=='node' else self.which(n)):
            with patch.object(dist,'loopback_only',return_value=False):
                result=dist.preflight(release_tests=False,external=False)
        self.assertEqual(result['node'],'NOT_REQUIRED');self.assertEqual(result['loopbackOnly'],'NOT_REQUIRED');self.assertEqual(result['loopbackUsable'],'NOT_REQUIRED')
        self.assertEqual(self.fake_run.call_count,2)

if __name__=='__main__':unittest.main()
