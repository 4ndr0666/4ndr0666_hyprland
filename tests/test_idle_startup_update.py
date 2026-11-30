"""Exact-input file-only idle startup update and real shared rollback."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1];FIX=ROOT/'tests/fixtures/personal-paths/idle-origin-desktop'
sys.path.insert(0,str(ROOT/'scripts'))
import build_idle_startup_update as builder


class Receiving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['IDLE_STARTUP_ARTIFACT']) if os.environ.get('IDLE_STARTUP_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('IDLE_STARTUP_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='idle-update-');self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)/"home user's";self.home.mkdir();self.root=self.home/'.config/hypr'
        for d in ['scripts','configs','UserScripts','UserConfigs']:(self.root/d).mkdir(parents=True)
        self.startup=self.root/'configs/Startup_Apps.lua';self.startup.write_bytes((FIX/'configs/Startup_Apps.lua').read_bytes())
        (self.root/'hyprland.lua').write_bytes((FIX/'hyprland.lua').read_bytes())
        for name in ['hypridle.conf','scripts/Hypridle.sh','UserScripts/4ndr0init.sh','UserConfigs/Startup_Apps.lua','UserConfigs/UserKeybinds.lua']:(self.root/name).write_text('# personal bytes; never execute\n')
        self.before=self.inventory();self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
    def inventory(self):
        return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file() and not p.is_symlink()}
    def invoke(self,*args):
        out,err=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as error:code=error.code
        return code,json.loads(out.getvalue()) if out.getvalue().strip() else {},err.getvalue()
    def test_file_only_apply_preserves_every_other_byte_and_mode(self):
        # Any process/service command during installation is a defect.
        with mock.patch.object(subprocess,'run',side_effect=AssertionError('No application/control command allowed')):
            code,j,err=self.invoke()
        self.assertEqual(code,0,err);after=self.inventory();changed={p for p in set(self.before)|set(after) if self.before.get(p)!=after.get(p)}
        self.assertEqual(changed,{'scripts/IdleSession.py','configs/Startup_Apps.lua'})
        self.assertEqual(after['configs/Startup_Apps.lua'][0],builder.startup(self.before['configs/Startup_Apps.lua'][0]));self.assertEqual(after['scripts/IdleSession.py'][0],(ROOT/'config/hypr/scripts/IdleSession.py').read_bytes())
        self.assertEqual(j['status'],'INSTALLED_ACCEPTANCE_PENDING');self.assertIsNone(j['next_session_command'])
    def test_canonical_variants_retain_their_dropdown_mode(self):
        ref = 'config/hypr/configs/Startup_Apps.lua'
        legacy = builder.blob(builder.BASE, ref)
        current = builder.blob('HEAD', ref)
        for dropdown in (False, True):
            with self.subTest(preloaded=dropdown):
                original = legacy.replace(builder.DROPDOWN_BEFORE, builder.DROPDOWN_AFTER) if dropdown else legacy
                expected = current if dropdown else current.replace(builder.DROPDOWN_AFTER, builder.DROPDOWN_BEFORE)
                self.startup.write_bytes(original)
                code, result, errors = self.invoke()
                self.assertEqual(code, 0, errors)
                self.assertEqual(self.startup.read_bytes(), expected)
                journal = Path(result['transaction'])/'journal.json'
                self.assertEqual(self.invoke('--rollback', str(journal))[0], 0)
                self.assertEqual(self.startup.read_bytes(), original)

    def test_repeat_and_guarded_rollback_restore_every_original_file(self):
        code,j,err=self.invoke();self.assertEqual(code,0,err);installed=self.inventory();journal=str(Path(j['transaction'])/'journal.json')
        code,j,err=self.invoke();self.assertEqual(code,0,err);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),installed)
        code,j,err=self.invoke('--rollback',journal);self.assertEqual(code,0,err);self.assertEqual(self.inventory(),self.before)
    def test_unknown_or_symlink_destination_refuses_all_writes(self):
        self.startup.write_bytes(self.startup.read_bytes()+b'-- personal new edit\n');before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
        self.startup.write_bytes(self.before['configs/Startup_Apps.lua'][0]);target=self.home/'private';target.write_text('preserve me');helper=self.root/'scripts/IdleSession.py';helper.symlink_to(target)
        before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertTrue(helper.is_symlink());self.assertEqual(target.read_text(),'preserve me');self.assertEqual(self.inventory(),before)
    def test_later_edit_blocks_rollback_without_overwriting_it(self):
        code,j,err=self.invoke();self.assertEqual(code,0,err);self.startup.write_bytes(self.startup.read_bytes()+b'-- after installation\n');before=self.inventory();code,j,err=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_plan_and_help_do_not_change_configuration_or_activate_anything(self):
        code,j,err=self.invoke('--plan');self.assertEqual(code,0,err);self.assertEqual(j['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before)
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--help'],env=self.env,capture_output=True,text=True,timeout=8);self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout)
        self.assertEqual(self.inventory(),self.before)
    def test_unreviewed_loader_and_native_host_are_preserved(self):
        p=self.root/'hyprland.lua';p.write_bytes(p.read_bytes()+b'-- local edit\n');before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--plan'],env=self.env,capture_output=True,text=True,timeout=8);self.assertEqual(p.returncode,1);self.assertIn('reviewed theworkpc',p.stderr);self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
