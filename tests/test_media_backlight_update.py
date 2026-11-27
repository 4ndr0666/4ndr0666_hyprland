"""Actual bundled receiver; reads only and never activates media or hardware."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_media_backlight_update as builder
spec=importlib.util.spec_from_file_location('media_fixtures',ROOT/'tests/test_media_backlight.py');fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)


class Receiving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['MEDIA_BACKLIGHT_ARTIFACT']) if os.environ.get('MEDIA_BACKLIGHT_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('MEDIA_BACKLIGHT_ARTIFACT'):builder.build('HEAD',cls.artifact)

    def setUp(self):
        fixtures.Controls.setUp(self)
        for name in ['MediaCtrl.sh','Brightness.sh','BrightnessKbd.sh']:
            (self.scripts/name).write_bytes((ROOT/'tests/fixtures/personal-paths/media-backlight-desktop/scripts'/name).read_bytes())
        (self.scripts/'Backlight.sh').unlink()
        for name in ['UserConfigs','animations','Monitor_Profiles']:(self.scripts.parent/name).mkdir()
        for name in ['UserConfigs/UserAnimations.lua','monitors.lua','workspaces.lua']:(self.scripts.parent/name).write_text('-- personal config\nreturn true\n')
        (self.scripts.parent/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        h=self.bin/'hyprctl';h.write_text('#!/bin/sh\n[ "$1" = configerrors ] || exit 88\nprintf "\\n"\n');h.chmod(0o755)
        self.before=self.inventory()

    def inventory(self):
        root=self.scripts.parent
        return {str(p.relative_to(root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in root.rglob('*') if p.is_file()}

    def invoke(self,*args,**env):
        out,err=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,{**self.env,**env},clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as e:code=e.code
        return code,out.getvalue(),err.getvalue()

    def report(self,out):
        path=Path(next(v.removeprefix('Return archive: ') for v in out.splitlines() if v.startswith('Return archive: ')))
        self.assertEqual(path.name,path.parent.name+'.tar.gz')
        with tarfile.open(path) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        import hashlib
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin)
        return json.loads(blobs['report.json']),path

    def test_apply_only_four_helpers_and_read_only_real_entry_scripts(self):
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_=self.report(out)
        after=self.inventory();changed={k for k in set(after)|set(self.before) if after.get(k)!=self.before.get(k)}
        self.assertEqual(changed,{'scripts/MediaCtrl.sh','scripts/Brightness.sh','scripts/BrightnessKbd.sh','scripts/Backlight.sh'})
        self.assertEqual(len(r['file_journal']['rows']),4);self.assertTrue(r['profile_data_preserved'])
        self.assertEqual(r['observations']['screen']['status'],'READABLE');self.assertEqual(r['observations']['keyboard']['command']['stdout'],'50%\n')
        calls=fixtures.Controls.calls(self);self.assertFalse(any('set' in c or c[0]=='notify-send' or c[0]=='playerctl' and c[1]!='status' for c in calls))
        self.assertFalse((self.home/'screen-state').exists());self.assertFalse((self.home/'keyboard-state').exists())

    def test_repeat_unique_receipts_and_guarded_file_rollback(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);first,path1=self.report(out);after=self.inventory()
        code,out,err=self.invoke();self.assertEqual(code,0,err);second,path2=self.report(out)
        self.assertEqual(second['installation']['status'],'ALREADY_REPAIRED');self.assertNotEqual(path1,path2);self.assertEqual(after,self.inventory())
        journal=Path(first['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal));self.assertEqual(code,0,err);self.assertEqual(self.inventory(),self.before)

    def test_unknown_helper_or_new_backend_collision_preserves_everything(self):
        for name in ['Brightness.sh','Backlight.sh']:
            p=self.scripts/name;old=p.read_bytes() if p.exists() else None;p.write_text('new personal helper\n');before=self.inventory()
            code,out,err=self.invoke();self.assertEqual(code,1,out+err);r,_=self.report(out);self.assertEqual(self.inventory(),before);self.assertNotIn('observations',r)
            if old is None:p.unlink()
            else:p.write_bytes(old)

    def test_plan_and_rollback_over_later_edit_are_guarded(self):
        code,out,err=self.invoke('--plan');self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before);self.assertEqual(fixtures.Controls.calls(self),[])
        code,out,err=self.invoke();self.assertEqual(code,0,err);r,_=self.report(out)
        (self.scripts/'Brightness.sh').write_text('later user edit\n')
        before=self.inventory();journal=Path(r['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal));self.assertEqual(code,1,out+err);self.assertEqual(self.inventory(),before)

    def test_bad_read_with_present_device_reports_installed_state_and_data_preservation(self):
        original=Path.iterdir
        def devices(path):
            if str(path)=='/sys/class/backlight':return iter([path/'panel0'])
            if str(path)=='/sys/class/leds':return iter([path/'laptop::kbd_backlight'])
            return original(path)
        with mock.patch.object(Path,'iterdir',devices):code,out,err=self.invoke(READ_FAIL='1')
        self.assertEqual(code,3,out+err);r,_=self.report(out)
        self.assertEqual(r['installation']['status'],'INSTALLED_ACCEPTANCE_PENDING');self.assertTrue(r['profile_data_preserved'])
        self.assertEqual(r['observations']['screen']['status'],'READ_FAILED');self.assertTrue((Path(r['installation']['transaction'])/'journal.json').is_file())

    def test_missing_optional_providers_are_reported_without_installation(self):
        (self.bin/'brightnessctl').unlink();(self.bin/'playerctl').unlink()
        # Hide any actual host optional providers while retaining required tools.
        limited=self.home/'required-bin';limited.mkdir()
        import shutil
        for name in ['bash','python3','dirname']:(limited/name).symlink_to(shutil.which(name))
        (limited/'hyprctl').symlink_to(self.bin/'hyprctl')
        code,out,err=self.invoke(PATH=str(limited));self.assertEqual(code,0,out+err);r,_=self.report(out)
        self.assertTrue(r['profile_data_preserved']);self.assertTrue(all(v['status']=='PROVIDER_UNAVAILABLE' for v in r['observations'].values()))
        self.assertEqual(r['providers']['brightnessctl'],None)


if __name__=='__main__':unittest.main(verbosity=2)
