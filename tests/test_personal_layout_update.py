"""Actual one-file receiver; all other captured config identities are anchors."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_personal_layout_update as builder
spec=importlib.util.spec_from_file_location('receiver_fixture',ROOT/'tests/test_screenshot_cli_update.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Receiver(unittest.TestCase):
    invoke=fixture.Receiver.invoke
    report=fixture.Receiver.report
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact=Path(os.environ['PERSONAL_LAYOUT_ARTIFACT']) if os.environ.get('PERSONAL_LAYOUT_ARTIFACT') else Path(cls.temp.name)/'update.py'
        if not os.environ.get('PERSONAL_LAYOUT_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.temp_home=tempfile.TemporaryDirectory();self.addCleanup(self.temp_home.cleanup);self.home=Path(self.temp_home.name)/"home user's";self.root=self.home/'.config/hypr'
        pins=json.loads((ROOT/builder.FIX/'receipt-pins.json').read_text())
        for name in pins['paths']:
            p=self.home/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('protected '+name+'\n');p.chmod(0o644)
        self.file=self.home/builder.TARGET;self.file.write_bytes((ROOT/builder.FIX/'UserKeybinds.lua').read_bytes())
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'PYTHONDONTWRITEBYTECODE':'1'};self.before=self.inventory()
    def inventory(self):
        return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in (self.home/'.config').rglob('*') if p.is_file() and not p.is_symlink()}
    def test_only_personal_callbacks_change_and_every_other_file_remains_anchored(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory();self.assertEqual({k for k in after if after[k]!=self.before[k]},{builder.TARGET});self.assertEqual(self.file.read_bytes(),builder.translate(self.before[builder.TARGET][0]));self.assertEqual(self.file.stat().st_mode&0o777,0o644)
        r=self.report();self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['protected_before']),401);self.assertEqual(len(r['file_journal']['rows']),1);self.assertEqual(r['runtime'],'NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING')
    def test_repeat_and_guarded_rollback_restore_exact_original(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);journal=str(Path(j['transaction'])/'journal.json');after=self.inventory();code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(after,self.inventory());code,j=self.invoke('--rollback',journal);self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
    def test_unknown_edit_in_target_or_loader_preserves_all_config(self):
        for p in [self.file,self.root/'hyprland.lua']:
            raw=p.read_bytes();p.write_bytes(raw+b'-- new personal edit\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);p.write_bytes(raw)
    def test_later_edit_blocks_rollback_and_plan_writes_no_config(self):
        code,j=self.invoke('--plan');self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
        code,j=self.invoke();self.assertEqual(code,0,self.error);self.file.write_bytes(self.file.read_bytes()+b'-- later edit\n');before=self.inventory();code,j=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_linked_target_is_preserved_without_reading_or_writing_referent(self):
        raw=self.file.read_bytes();self.file.unlink();private=self.home/'private';private.write_bytes(raw);self.file.symlink_to(private);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertTrue(self.file.is_symlink());self.assertEqual(private.read_bytes(),raw);self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
