"""Actual guarded two-file wallpaper repair; no effect or desktop action may execute."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_wallpaper_picker_update as builder
spec=importlib.util.spec_from_file_location('file_receiver_fixture',ROOT/'tests/test_screenshot_cli_update.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Receiver(unittest.TestCase):
    invoke=fixture.Receiver.invoke
    report=fixture.Receiver.report
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact=Path(os.environ['WALLPAPER_PICKER_UPDATE_ARTIFACT']) if os.environ.get('WALLPAPER_PICKER_UPDATE_ARTIFACT') else Path(cls.temp.name)/'update.py'
        if not os.environ.get('WALLPAPER_PICKER_UPDATE_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.temp_home=tempfile.TemporaryDirectory();self.addCleanup(self.temp_home.cleanup);self.home=Path(self.temp_home.name)/"home user's";self.root=self.home/'.config/hypr'
        pins=json.loads((ROOT/'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json').read_text())
        for name in pins['paths']:
            p=self.home/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('protected '+name+'\n')
        module=self.root/'configs/TouchpadControl.lua';module.write_bytes((ROOT/'config/hypr/configs/TouchpadControl.lua').read_bytes());module.chmod(0o644)
        for name in builder.PINS:
            p=self.home/name;p.write_bytes((ROOT/builder.FIX/name.removeprefix('.config/hypr/')).read_bytes());p.chmod(0o755 if name.endswith('.sh') else 0o644)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'PYTHONDONTWRITEBYTECODE':'1'};self.before=self.inventory()
    def inventory(self):
        return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in (self.home/'.config').rglob('*') if p.is_file() and not p.is_symlink()}
    def test_exact_coupled_install_preserves_target_selection_and_every_other_file(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['next_session_command'],'"$HOME/.config/hypr/UserScripts/WallpaperSelect.sh"');after=self.inventory();self.assertEqual({k for k in self.before.keys() | after.keys() if after.get(k)!=self.before.get(k)},set(builder.PINS))
        for name in builder.PINS:self.assertEqual(after[name][1],self.before[name][1]);self.assertEqual(after[name][0],(ROOT/'config/hypr'/name.removeprefix('.config/hypr/')).read_bytes())
        self.assertEqual(after['.config/hypr/UserConfigs/Laptops.lua'],self.before['.config/hypr/UserConfigs/Laptops.lua']);r=self.report();self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['protected_before']),399);self.assertEqual(len(r['file_journal']['rows']),4);self.assertEqual(r['runtime'],'NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING')
    def test_repeat_and_rollback_restore_both_exact_originals(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);journal=str(Path(j['transaction'])/'journal.json');after=self.inventory();code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),after);code,j=self.invoke('--rollback',journal);self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
    def test_unknown_edit_in_either_target_refuses_both_writes(self):
        for name in builder.PINS:
            p=self.home/name;raw=p.read_bytes() if p.exists() else None;p.write_bytes((raw or b'')+b'-- new user edit\n')
            before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
            if raw is None:p.unlink()
            else:p.write_bytes(raw)
    def test_plan_and_later_user_edit_leave_config_untouched(self):
        code,j=self.invoke('--plan');self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
        code,j=self.invoke();self.assertEqual(code,0,self.error);p=self.root/'UserScripts/WallpaperRandom.sh';p.write_bytes(p.read_bytes()+b'-- later edit\n');before=self.inventory();code,j=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_symlink_and_nonexecutable_entrypoint_refuse_without_other_changes(self):
        p=self.root/'UserScripts/WallpaperSelect.sh';raw=p.read_bytes();p.unlink();private=self.home/'private';private.write_bytes(raw);p.symlink_to(private);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertTrue(p.is_symlink());self.assertEqual(private.read_bytes(),raw);self.assertEqual(self.inventory(),before)
        p.unlink();p.write_bytes(raw);p.chmod(0o644);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
