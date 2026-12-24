#!/usr/bin/env python3
"""Only fabricated provider values and a stand-in app/opener; no network or graphical session."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
FIELDS = {
    'SKYPILOT_AI_BASE_URL':'https://synthetic.invalid/v1',
    'SKYPILOT_AI_MODEL':'synthetic-vision-model',
    'SKYPILOT_AI_AUDIO_MODEL':'synthetic-audio-model',
    'SKYPILOT_AI_API_KEY':'dummy-not-a-credential: literal $ space',
}
URL='http://127.0.0.1:43127/'
APP='''#!/usr/bin/python3
from pathlib import Path
import json, os, sys, time
scope=Path(__file__).resolve().parents[1]
(scope/'app-report.json').write_text(json.dumps({'args':sys.argv[1:],'env':dict(os.environ)}))
print('SKYPILOT_READY http://127.0.0.1:43127/',flush=True)
time.sleep(.35)
'''
OPENER='''#!/usr/bin/python3
from pathlib import Path
import json, os, sys
(Path(__file__).resolve().parent/'opener-report.json').write_text(json.dumps({'args':sys.argv[1:],'env':dict(os.environ)}))
'''

class IsolatedProviderLaunch(unittest.TestCase):
    def check(self,wrapper,mode,with_audio,protocol=None):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'app').mkdir()
            app=root/'app/SkyPilot.LinuxDesk'
            app.write_text(APP);app.chmod(0o700)
            script=ROOT/('launcher/run-skypilot' if wrapper else 'dist-tools/start-skypilot.sh')
            local=root/script.name
            script_text=script.read_text()
            if wrapper:
                fake=root/'opener';fake.write_text(OPENER);fake.chmod(0o700)
                # A test copy changes only the opener executable's fixed path.
                script_text=script_text.replace('/usr/bin/xdg-open',str(fake))
            local.write_text(script_text);local.chmod(0o700)
            env={'PATH':'/usr/bin:/bin','HOME':folder,'DISPLAY':':97','LANG':'C.UTF-8',
                 **FIELDS,'SKYPILOT_AI_EXTRA':'unapproved-option','OPENAI_API_KEY':'unrelated-dummy'}
            if protocol is not None:env["SKYPILOT_AI_PROTOCOL"]=protocol
            remote=mode=="remote" and protocol in (None,"chat-completions","responses")
            if mode: env['SKYPILOT_AI_MODE']=mode
            if not with_audio: del env['SKYPILOT_AI_AUDIO_MODEL']
            proc=subprocess.run([str(local)]+(['--open'] if wrapper else []),cwd=folder,env=env,capture_output=True,text=True,timeout=8)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertEqual(proc.stdout,URL+'\n' if wrapper else 'SKYPILOT_READY '+URL+'\n')
            app_state=json.loads((root/'app-report.json').read_text())
            self.assertEqual(app_state['args'],[])
            for k,v in FIELDS.items():
                self.assertNotIn(v,proc.stdout+proc.stderr)
                if remote:
                    self.assertEqual(app_state['env'].get(k),v if k!='SKYPILOT_AI_AUDIO_MODEL' or with_audio else '')
                else:
                    self.assertNotIn(k,app_state['env'])
            for k in ('SKYPILOT_AI_EXTRA','OPENAI_API_KEY'):
                self.assertNotIn(k,app_state['env'])
            self.assertEqual(app_state['env'].get('SKYPILOT_AI_MODE'),'remote' if remote else 'mock' if mode=='mock' else None)
            if remote:self.assertEqual(app_state['env'].get('SKYPILOT_AI_PROTOCOL'),protocol or 'chat-completions')
            else:self.assertNotIn('SKYPILOT_AI_PROTOCOL',app_state['env'])
            if wrapper:
                opener=json.loads((root/'opener-report.json').read_text())
                self.assertEqual(opener['args'],[URL])
                self.assertFalse(any(k.startswith('SKYPILOT_AI_') or k=='OPENAI_API_KEY' for k in opener['env']))
                self.assertFalse(any(v in json.dumps(opener) for v in FIELDS.values()))

    def test_full_matrix(self):
        for wrapper in (False,True):
            for mode,audio in ((None,True),('mock',True),('remote',True),('remote',False),('unknown',True)):
                with self.subTest(wrapper=wrapper,mode=mode,audio=audio):
                    self.check(wrapper,mode,audio)

    def test_explicit_protocol_gate_and_opener(self):
        for wrapper in (False,True):
            for mode,protocol in [('remote','chat-completions'),('remote','responses'),('remote',''),('remote','auto'),
                                  ('remote','Responses'),('remote','responses\n'),('mock','responses'),('mock:extra','responses'),('remote:responses','responses'),(None,'responses')]:
                with self.subTest(wrapper=wrapper,mode=mode,protocol=protocol):
                    self.check(wrapper,mode,True,protocol)

if __name__=='__main__':unittest.main()
