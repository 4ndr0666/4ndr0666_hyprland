"""Native-file receiver tests; no clipboard, GUI or process-control operation allowed."""
import importlib.util
import base64
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_key_hints_update as builder
spec=importlib.util.spec_from_file_location('safe_file_receiver',ROOT/'tests/test_screenshot_cli_update.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Receiver(unittest.TestCase):
    invoke=fixture.Receiver.invoke
    report=fixture.Receiver.report
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact=Path(os.environ['KEY_HINTS_UPDATE_ARTIFACT']) if os.environ.get('KEY_HINTS_UPDATE_ARTIFACT') else Path(cls.temp.name)/'update.py'
        if not os.environ.get('KEY_HINTS_UPDATE_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.temp_home=tempfile.TemporaryDirectory();self.addCleanup(self.temp_home.cleanup)
        self.home=Path(self.temp_home.name)/"home user's";self.root=self.home/'.config/hypr'
        pins=json.loads((ROOT/'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json').read_text())
        for name in pins['paths']:
            p=self.home/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('protected '+name+'\n')
        module=self.root/'configs/TouchpadControl.lua';module.write_bytes((ROOT/'config/hypr/configs/TouchpadControl.lua').read_bytes());module.chmod(0o644)
        for name in builder.PINS:
            p=self.home/name;p.write_bytes((ROOT/builder.FIX/name.removeprefix('.config/hypr/')).read_bytes());p.chmod(0o755)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'};self.before=self.inventory()
    def inventory(self):return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in (self.home/'.config').rglob('*') if p.is_file() and not p.is_symlink()}
    def test_apply_preserves_all399_other_paths_and_active_shortcuts(self):
        raw = self.artifact.read_bytes()
        encoded = re.search(rb'\nDATA=json.loads\(base64.b64decode\("([A-Za-z0-9+/=]+)"\)\)', raw)[1]
        metadata = json.loads(base64.b64decode(encoded))['metadata']
        self.assertEqual(set(metadata['menu_pins']), set(builder.PINS))
        self.assertTrue(all(metadata['files'][name] == {} for name in builder.PINS))
        self.assertNotIn(b'/home/git/clone/', raw)
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory()
        self.assertEqual({k for k in after if after[k]!=self.before.get(k)},set(builder.PINS)|{builder.MODULE})
        for name in builder.PINS:self.assertEqual(after[name],(builder.transform(name,(ROOT/builder.FIX/name.removeprefix('.config/hypr/')).read_bytes()),0o755))
        self.assertEqual(after[builder.MODULE],((ROOT/'config/hypr/scripts/KeyHintActions.py').read_bytes(),0o644));r=self.report();self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['protected_before']),399);self.assertEqual(len(r['file_journal']['rows']),5);self.assertEqual(r['runtime'],'NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING');self.assertIsNone(j['next_session_command'])
    def test_repeat_and_rollback_restore_both_exact_originals(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);journal=str(Path(j['transaction'])/'journal.json');after=self.inventory();code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),after);code,j=self.invoke('--rollback',journal);self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
    def test_unknown_edits_in_either_target_refuse_both_writes(self):
        for name in builder.PINS:
            p=self.home/name;raw=p.read_bytes();p.write_bytes(raw+b'# user edit\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);p.write_bytes(raw)
        p=self.home/builder.MODULE;p.write_text('# existing user module\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_plan_and_later_edit_preserve_config(self):
        code,j=self.invoke('--plan');self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before);code,j=self.invoke();self.assertEqual(code,0,self.error);p=self.home/next(iter(builder.PINS));p.write_bytes(p.read_bytes()+b'# newer edit\n');before=self.inventory();code,j=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_linked_nonexecutable_and_wrong_loader_conflicts_refuse(self):
        p=self.home/next(iter(builder.PINS));raw=p.read_bytes();p.unlink();private=self.home/'private';private.write_bytes(raw);p.symlink_to(private);code,j=self.invoke();self.assertEqual(code,1);self.assertTrue(p.is_symlink());self.assertEqual(private.read_bytes(),raw)
        p.unlink();os.link(private,p);code,j=self.invoke();self.assertEqual(code,1);p.unlink();p.write_bytes(raw);p.chmod(0o644);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);p.chmod(0o755)
        (self.root/'hyprland.lua').write_text('-- newer loader\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
