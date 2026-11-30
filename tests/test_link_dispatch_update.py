"""Verify the native four-file payload without launching user applications."""
import os
from pathlib import Path
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_link_dispatch_update as builder
from local_bin_transforms import repair_dmenuhandler


class Receiver(unittest.TestCase):
    invoke=receiver.Receiver.invoke
    report=receiver.Receiver.report

    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory();cls.addClassCleanup(temp.cleanup)
        artifact=os.environ.get('LINK_DISPATCH_ARTIFACT')
        cls.artifact=Path(artifact) if artifact else Path(temp.name)/'update.py'
        if not artifact:builder.build('HEAD',cls.artifact)

    def setUp(self):
        fixture=os.environ.get('LOCAL_BIN_NATIVE_FIXTURE')
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)/'home with spaces'
        self.root=self.home
        for name in builder.PINS:
            path=self.home/builder.BIN/name;path.parent.mkdir(parents=True,exist_ok=True)
            if fixture:
                raw=(Path(fixture)/name).read_bytes()
                raw=repair_dmenuhandler(raw) if name=='dmenuhandler' else raw
            else:
                raw=builder.blob('282ce65bfbad4a6fd39cf2949f1368fe7f456cf1',
                                 'config/4ndr0tools/dispatch/'+name)
            path.write_bytes(raw)
            path.chmod(0o755)
        loader=self.home/'.config/hypr/hyprland.lua';loader.parent.mkdir(parents=True)
        loader.write_bytes((receiver.ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        protected=self.home/'.config/4ndr0tools/transmission/stig_compat.py';protected.parent.mkdir(parents=True)
        protected.write_bytes((receiver.ROOT/'config/4ndr0tools/transmission/stig_compat.py').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
        self.before=self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.home.rglob('*')
                if p.is_file() and not p.is_symlink() and not p.is_relative_to(self.home/'.local/state')}

    def test_scope_plan_apply_repeat_rollback_and_conflicting_edits(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        code,result=self.invoke();self.assertEqual(code,0,self.error)
        report=self.report();paths={builder.BIN+name for name in builder.PINS}|{builder.HELPER}
        self.assertEqual(set(report['installed']),paths)
        self.assertTrue(report['protected_preserved'])
        after=self.inventory()
        changed={name for name in set(after)|set(self.before) if after.get(name)!=self.before.get(name)}
        expected = paths if os.environ.get('LOCAL_BIN_NATIVE_FIXTURE') else {builder.HELPER}
        self.assertEqual(changed,expected)
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(),after)
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        path=self.home/'.local/bin/wl-handler';path.write_bytes(path.read_bytes()+b'# personal edit\n')
        before=self.inventory();self.assertEqual(self.invoke()[0],1);self.assertEqual(self.inventory(),before)

    def test_upgrade_from_preceding_installed_dispatcher_changes_only_helper(self):
        previous='282ce65bfbad4a6fd39cf2949f1368fe7f456cf1'
        paths={builder.HELPER}|{builder.BIN+name for name in builder.PINS}
        for name in paths:
            p=self.home/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(builder.blob(previous,'config/4ndr0tools/dispatch/'+p.name))
            p.chmod(0o644 if name==builder.HELPER else 0o755)
        before=self.inventory()
        code,result=self.invoke();self.assertEqual(code,0,self.error)
        after=self.inventory()
        self.assertEqual({name for name in set(before)|set(after) if before.get(name)!=after.get(name)},{builder.HELPER})
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.inventory(),before)

    def test_symlink_target_and_later_edit_are_preserved(self):
        target=self.home/builder.HELPER;target.parent.mkdir(parents=True)
        private=self.home/'private';private.write_text('preserve');target.symlink_to(private)
        before=self.inventory();self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),before);self.assertTrue(target.is_symlink())
        target.unlink();code,result=self.invoke();self.assertEqual(code,0,self.error)
        target.write_bytes(target.read_bytes()+b'# local edit\n');before=self.inventory()
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],1)
        self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
