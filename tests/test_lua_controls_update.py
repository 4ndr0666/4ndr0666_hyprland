"""Actual bundled entrypoint rehearsal; never invoke an effect or selector."""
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
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_lua_controls_update as builder
spec=importlib.util.spec_from_file_location('control_fixtures',ROOT/'tests/test_lua_controls.py');fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)

class Receiving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['CONTROLS_ARTIFACT']) if os.environ.get('CONTROLS_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('CONTROLS_ARTIFACT'):
            cls.ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip();builder.build(cls.ref,cls.artifact)

    def setUp(self):
        fixtures.Controls.setUp(self)
        for name in ['Animations.sh','ChangeBlur.sh','MonitorProfiles.sh']:
            (self.scripts/name).write_bytes((ROOT/'tests/fixtures/personal-paths/lua-controls-desktop/scripts'/name).read_bytes())
        (self.scripts/'LuaControls.py').unlink()
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        (self.root/'workspaces.lua').write_text('-- personal workspace policy\nreturn true\n')
        (self.root/'UserConfigs/UserSettings.lua').write_text('-- personal values\nreturn true\n')
        self.before=self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file()}

    def invoke(self,*args,**env):
        output,error=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,{**self.env,**env},clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(output),contextlib.redirect_stderr(error):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as e:code=e.code
        return code,output.getvalue(),error.getvalue()

    def report(self,output):
        name=next(line.removeprefix('Return archive: ') for line in output.splitlines() if line.startswith('Return archive: '));archive=Path(name)
        self.assertEqual(archive.name,archive.parent.name+'.tar.gz')
        with tarfile.open(archive) as t:blobs={m.name:t.extractfile(m).read() for m in t if m.isfile()}
        import hashlib
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin)
        return json.loads(blobs['report.json']),archive

    def test_apply_only_four_helpers_nonactivating_doctor_and_preserve_all_data(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err+out);r,archive=self.report(out)
        after=self.inventory();changed={n for n in set(self.before)|set(after) if self.before.get(n)!=after.get(n)}
        self.assertEqual(changed,{'scripts/Animations.sh','scripts/ChangeBlur.sh','scripts/MonitorProfiles.sh','scripts/LuaControls.py'})
        self.assertTrue(r['profile_data_preserved']);self.assertEqual(r['data_before'],r['data_after'])
        self.assertEqual(len(r['file_journal']['rows']),4)
        self.assertEqual(r['doctor_observation']['compile_only']['stdout'].strip(),'ok')
        self.assertEqual(r['doctor_observation']['blur_passes'],2)
        calls=fixtures.Controls.calls(self)
        self.assertTrue(calls)
        self.assertFalse(any(a[0]=='rofi' or a[:2]==['hyprctl','reload'] or any('hl.config' in v for v in a) for a in calls))
        self.assertFalse((self.home/'effect').exists())

    def test_repeat_uses_unique_evidence_name_and_no_new_helper_transaction(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);first,path1=self.report(out);after=self.inventory()
        count=len(list((self.home/'.local/state/gup-r7/user-tool-update').glob('user-tools-*')))
        code,out,err=self.invoke();self.assertEqual(code,0,err);second,path2=self.report(out)
        self.assertEqual(second['installation']['status'],'ALREADY_REPAIRED');self.assertNotEqual(path1.name,path2.name)
        self.assertEqual(self.inventory(),after)
        self.assertEqual(len(list((self.home/'.local/state/gup-r7/user-tool-update').glob('user-tools-*'))),count)

    def test_plan_has_no_probes_or_user_data_changes(self):
        code,out,err=self.invoke('--plan');self.assertEqual(code,0,err)
        self.assertEqual(json.loads(out)['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before)
        self.assertFalse((self.home/'calls').exists())

    def test_unknown_helper_or_backend_collision_stops_all_writes(self):
        for name in ['ChangeBlur.sh','LuaControls.py']:
            p=self.scripts/name;before=p.read_bytes() if p.exists() else None;p.write_text('new personal helper\n')
            inventory=self.inventory();code,out,err=self.invoke();self.assertEqual(code,1,out+err)
            r,archive=self.report(out);self.assertEqual(self.inventory(),inventory);self.assertNotIn('doctor',r)
            if before is None:p.unlink()
            else:p.write_bytes(before)

    def test_guarded_rollback_restores_originals_and_backend_absence(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);r,_=self.report(out)
        journal=Path(r['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal));self.assertEqual(code,0,err)
        self.assertEqual(self.inventory(),self.before)

    def test_doctor_failure_keeps_installed_state_and_recovery_record(self):
        code,out,err=self.invoke(EVAL_FAIL='1');self.assertEqual(code,3,err+out);r,_=self.report(out)
        self.assertEqual(r['installation']['status'],'INSTALLED_ACCEPTANCE_PENDING')
        self.assertEqual(r['doctor']['exit'],1);self.assertTrue(r['profile_data_preserved'])
        self.assertTrue((Path(r['installation']['transaction'])/'journal.json').exists())
        for name in ['UserConfigs/UserAnimations.lua','monitors.lua','workspaces.lua']:
            self.assertEqual(self.inventory()[name],self.before[name])

if __name__=='__main__':unittest.main(verbosity=2)
