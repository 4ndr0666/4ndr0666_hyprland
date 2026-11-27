"""Verify the guarded update using the exact captured workstation launchers."""

import hashlib
import os
from pathlib import Path
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_newsboat_update as builder


@unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'), 'Exact local-bin fixture unavailable')
class Receiver(unittest.TestCase):
    invoke = receiver.Receiver.invoke
    report = receiver.Receiver.report

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        artifact = os.environ.get('NEWSBOAT_UPDATE_ARTIFACT')
        cls.artifact = Path(artifact) if artifact else Path(temporary.name)/'update.py'
        if not artifact:
            builder.build('HEAD', cls.artifact)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='newsboat-receiver-')
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)/'target home'
        (self.home/builder.BIN).mkdir(parents=True)
        fixture = Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])
        for name, pin in builder.PINS.items():
            file = self.home/name
            original = (fixture/file.name).read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(),pin)
            file.write_bytes(original)
            file.chmod(0o755)
        loader = self.home/'.config/hypr/hyprland.lua'
        loader.parent.mkdir(parents=True)
        loader.write_bytes((receiver.ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.queue = self.home/'.local/share/newsboat/queue'
        self.queue.parent.mkdir(parents=True)
        self.queue.write_bytes(b'https://example.invalid/keep "original name.mp3"\n')
        self.env = {**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),
                    'PYTHONDONTWRITEBYTECODE':'1'}
        self.before = self.files()

    def files(self):
        return {str(path.relative_to(self.home)):(path.read_bytes(),path.stat().st_mode&0o777)
                for folder in (self.home/'.config',self.home/'.local/bin',self.home/'.local/share')
                for path in folder.rglob('*') if path.is_file()}

    def test_receiving_plan_apply_repeat_and_rollback(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.files(),self.before)
        code, result = self.invoke()
        self.assertEqual(code,0,self.error)
        self.assertIsNone(result['next_session_command'])
        after = self.files()
        updated = set(builder.PINS) | {builder.BACKEND}
        self.assertEqual({name for name in after if after[name]!=self.before.get(name)},updated)
        report = self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(set(report['installed']),updated)
        self.assertEqual(after[builder.BACKEND][1],0o644)
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.files(),after)
        journal = str(Path(result['transaction'])/'journal.json')
        self.assertEqual(self.invoke('--rollback',journal)[0],0,self.error)
        self.assertEqual(self.files(),self.before)

    def test_receiving_refuses_unreviewed_local_launcher(self):
        original = self.home/builder.BIN/'qndl'
        original.write_bytes(original.read_bytes()+b'# newer edit\n')
        current = self.files()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.files(),current)
        self.assertEqual(self.report()['installation']['status'],'PRECHECK_STOPPED')


if __name__=='__main__':
    unittest.main(verbosity=2)
