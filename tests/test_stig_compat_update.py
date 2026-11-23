"""Guarded file application without executing the package or daemon."""
import os
from pathlib import Path
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_stig_compat_update as builder


class Receiver(unittest.TestCase):
    invoke=receiver.Receiver.invoke
    report=receiver.Receiver.report
    inventory=receiver.Receiver.inventory

    @classmethod
    def setUpClass(cls):
        t=tempfile.TemporaryDirectory()
        cls.addClassCleanup(t.cleanup)
        value=os.environ.get('STIG_COMPAT_ARTIFACT')
        cls.artifact=Path(value) if value else Path(t.name)/'update.py'
        if not value:
            builder.build('HEAD',cls.artifact)

    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name)/'home with spaces'
        self.root=self.home/'.config'
        manager=self.home/builder.MANAGER
        manager.parent.mkdir(parents=True)
        manager.write_bytes(builder.blob(builder.BASE,'config/4ndr0tools/transmission/manager.py'))
        loader=self.home/'.config/hypr/hyprland.lua'
        loader.parent.mkdir()
        loader.write_bytes((receiver.ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
        self.before=self.inventory()

    def test_two_file_scope_repeat_rollback_and_local_edit_refusal(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        code,result=self.invoke()
        self.assertEqual(code,0,self.error)
        report=self.report()
        self.assertEqual(set(report['installed']),{builder.MANAGER,builder.ADAPTER})
        self.assertTrue(report['protected_preserved'])
        after=self.inventory()
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(),after)
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        manager=self.home/builder.MANAGER
        manager.write_bytes(manager.read_bytes()+b'# local edit\n')
        before=self.inventory()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
