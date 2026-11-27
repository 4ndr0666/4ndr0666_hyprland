"""Exercise file-only installation and rollback with exact desktop inputs."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_bashmount_update as builder


@unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'),'Exact local-bin fixture unavailable')
class Receiver(unittest.TestCase):
    invoke=receiver.Receiver.invoke
    report=receiver.Receiver.report

    @classmethod
    def setUpClass(cls):
        t=tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        artifact=os.environ.get('BASHMOUNT_UPDATE_ARTIFACT')
        cls.artifact=Path(artifact) if artifact else Path(t.name)/'update.py'
        if not artifact:
            builder.build('HEAD',cls.artifact)

    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name)/'home with spaces'
        fixture=Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])
        for name,pin in builder.PINS.items():
            body=(fixture/Path(name).name).read_bytes() if name.startswith('.local/bin/') else builder.blob(
                'f8bc31155872f40a7dc0c1832ddd028c5525b81d','config/hypr/UserScripts/bashMountScript.sh')
            self.assertEqual(hashlib.sha256(body).hexdigest(),pin)
            target=self.home/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(body)
            target.chmod(0o755)
        loader=self.home/'.config/hypr/hyprland.lua'
        loader.write_bytes((receiver.ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.config=self.home/'.config/bashmount/config'
        self.config.parent.mkdir(parents=True)
        self.config.write_text('filemanager() { lf "$1"; }\n')
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
        self.before=self.files()

    def files(self):
        return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777)
                for root in (self.home/'.config',self.home/'.local/bin')
                for p in root.rglob('*') if p.is_file()}

    def test_six_file_update_plan_repeat_and_guarded_rollback(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.files(),self.before)
        code,data=self.invoke()
        self.assertEqual(code,0,self.error)
        after=self.files()
        updated=set(builder.PINS)|{builder.BACKEND+name for name in ('launch.py','bashmount','COPYING')}
        self.assertEqual({name for name in after if after[name]!=self.before.get(name)},updated)
        self.assertEqual(after['.config/bashmount/config'],self.before['.config/bashmount/config'])
        self.assertTrue(self.report()['protected_preserved'])
        self.assertIsNone(data['next_session_command'])
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.files(),after)
        self.assertEqual(self.invoke('--rollback',str(Path(data['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.files(),self.before)

    def test_newer_launcher_is_preserved_before_any_application(self):
        file=self.home/'.local/bin/mounter'
        file.write_bytes(file.read_bytes()+b'# personal edit\n')
        before=self.files()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.files(),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
