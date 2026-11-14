"""Exact captured-file receiver tests for personal Hyprland path repair."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
ROOT=Path(__file__).resolve().parents[1];FIX=ROOT/'tests/fixtures/personal-paths'
spec=importlib.util.spec_from_file_location('personal_builder',ROOT/'scripts/build_personal_path_update.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
class PersonalReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory(prefix='personal-builder-');cls.script=Path(cls.shared.name)/'update.py'
        cls.ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip();cls.kit=builder.build(cls.ref,cls.script)
    @classmethod
    def tearDownClass(cls):cls.shared.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='personal receiver ');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/'home with spaces';self.hypr=self.home/'.config/hypr';self.hypr.mkdir(parents=True)
        for p in FIX.rglob('*'):
            if p.is_file() and p.name!='capture-manifest.json':
                target=self.hypr/p.relative_to(FIX);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes());target.chmod(0o755 if p.parent.name=='UserScripts' else 0o644)
        (self.hypr/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        (self.hypr/'UserConfigs').mkdir();(self.hypr/'UserConfigs/UserKeybinds.lua').write_text('personal keybindings untouched\n')
        (self.hypr/'monitors.lua').write_text('personal geometry untouched\n');(self.hypr/'workspaces.lua').write_text('free policy untouched\n')
        self.ns=runpy.run_path(str(self.script),run_name='personal_fixture');self.data=self.ns['PERSONAL'];self.before=self.inventory()
    def inventory(self):
        return {str(p.relative_to(self.hypr)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.hypr.rglob('*') if p.is_file()}
    def invoke(self,*args):
        out=io.StringIO();err=io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,{'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state')}),mock.patch.object(sys,'argv',[str(self.script),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            status=self.ns['personal_main'](self.data['metadata'],self.data['config'])
        return status,out.getvalue(),err.getvalue()
    def test_captured_tree_repair_has_only_seven_reviewed_destinations(self):
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);result=json.loads(out);self.assertEqual(result['status'],'INSTALLED_ACCEPTANCE_PENDING')
        after=self.inventory();changed={n for n in set(self.before)|set(after) if self.before.get(n)!=after.get(n)}
        self.assertEqual(changed,{n.removeprefix('.config/hypr/') for n in self.data['metadata']['files']})
        self.assertNotIn(b'hl.exec_cmd("awww-daemon --format xrgb")',(self.hypr/'configs/Startup_Apps.lua').read_bytes())
        self.assertIn(b'hl.exec_cmd(UserScripts .. "/4ndr0init.sh")',(self.hypr/'configs/Startup_Apps.lua').read_bytes())
        self.assertIn(b'hl.exec_cmd("nm-tray")',(self.hypr/'configs/Startup_Apps.lua').read_bytes())
        self.assertEqual(after['hyprland.lua'],self.before['hyprland.lua']);self.assertEqual(after['UserConfigs/UserKeybinds.lua'],self.before['UserConfigs/UserKeybinds.lua'])
        self.assertIn(b"CURSOR='Bibata-Modern-Ice'",(self.hypr/'UserScripts/gtkthemes').read_bytes())
        self.assertEqual(after['alacritty/alacritty.toml'],self.before['alacritty/alacritty.toml'])
        self.assertEqual(after['UserScripts/alacritty4ndr066'],self.before['UserScripts/alacritty4ndr066'])
        evidence=result['personal_path_evidence'];self.assertTrue(Path(evidence['archive']).is_file())
        self.assertEqual(self.inventory(),after) # provider collection has no config side effects
    def test_repeat_has_no_new_install_transaction(self):
        self.assertEqual(self.invoke()[0],0);before=self.inventory();state=self.home/'.local/state/gup-r7/user-tool-update';count=len(list(state.glob('user-tools-*')))
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),before);self.assertEqual(len(list(state.glob('user-tools-*'))),count)
    def test_unknown_user_edit_stops_before_any_repair_or_probe(self):
        (self.hypr/'UserScripts/asroot').write_text('user newer launcher\n');before=self.inventory()
        rc,out,err=self.invoke();self.assertEqual(rc,1);self.assertIn('unreviewed personal file',err);self.assertEqual(self.inventory(),before);self.assertFalse(list((self.home/'.local/state/gup-r7').glob('personal-path-audit-*')))
    def test_plan_preserves_configuration_and_does_not_collect(self):
        rc,out,err=self.invoke('--plan');self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before);self.assertNotIn('personal_path_evidence',out)
    def test_rollback_restores_all_original_bytes_modes_and_absence(self):
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);journal=Path(json.loads(out)['transaction'])/'journal.json'
        rc,out,err=self.invoke('--rollback',str(journal));self.assertEqual(rc,0,err);self.assertEqual(self.inventory(),self.before)
    def test_second_write_failure_recovers_all_originals(self):
        original=self.ns['atomic_file'];count=0
        def fail(*args,**kwargs):
            nonlocal count
            count+=1
            if count==2:raise OSError('injected second publication failure')
            return original(*args,**kwargs)
        with mock.patch.dict(self.ns['main'].__globals__,{'atomic_file':fail}):rc,out,err=self.invoke()
        self.assertEqual(rc,1);self.assertEqual(json.loads(out)['status'],'RESTORED');self.assertEqual(self.inventory(),self.before)
    def test_probe_failure_reports_applied_state_and_keeps_backups(self):
        def fail(*args):raise OSError('injected read-only audit failure')
        with mock.patch.dict(self.ns['personal_main'].__globals__,{'collect_personal_paths':fail}):rc,out,err=self.invoke()
        self.assertEqual(rc,3);result=json.loads(out);self.assertEqual(result['status'],'INSTALLED_ACCEPTANCE_PENDING');self.assertIn('audit_error',result);self.assertTrue((Path(result['transaction'])/'journal.json').exists());self.assertNotEqual(self.inventory(),self.before)
    def test_help_and_no_package_flag(self):
        for args,expected in [(['--help'],0),(['--install-dependencies'],2)]:
            r=subprocess.run([sys.executable,'-B',str(self.script),*args],capture_output=True,text=True,timeout=10);self.assertEqual(r.returncode,expected,r.stderr)
        self.assertEqual(self.inventory(),self.before)
    def test_both_canonical_and_original_name_repair_rebuild_identically(self):
        other=Path(self.temp.name)/'repeat.py';builder.build(self.ref,other);self.assertEqual(other.read_bytes(),self.script.read_bytes())
if __name__=='__main__':unittest.main(verbosity=2)
