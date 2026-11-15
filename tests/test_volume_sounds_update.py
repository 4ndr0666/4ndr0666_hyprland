"""Receiving entrypoint with literal helper captures and no audio action."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_volume_sounds_update as builder
spec=importlib.util.spec_from_file_location('audio_fixtures',ROOT/'tests/test_volume_sounds.py');fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)


class Receiving(unittest.TestCase):
    state=fixtures.Audio.state

    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['VOLUME_SOUNDS_ARTIFACT']) if os.environ.get('VOLUME_SOUNDS_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('VOLUME_SOUNDS_ARTIFACT'):builder.build('HEAD',cls.artifact)

    def setUp(self):
        fixtures.Audio.setUp(self);self.root=self.scripts.parent
        for name in ['Volume.sh','Sounds.sh']:
            (self.scripts/name).write_bytes((ROOT/'tests/fixtures/personal-paths/volume-sounds-desktop/scripts'/name).read_bytes())
        for name in ['MediaCtrl.sh','Backlight.sh']:
            p=self.scripts/name;p.write_bytes(builder.parent.blob(builder.BASE,'config/hypr/scripts/'+name));p.chmod(0o755)
        for name in ['UserConfigs','animations','Monitor_Profiles']:(self.root/name).mkdir()
        for name in ['UserConfigs/UserAnimations.lua','monitors.lua','workspaces.lua']:(self.root/name).write_text('-- personal data\nreturn true\n')
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        p=self.bin/'hyprctl';p.write_text('#!/bin/sh\n[ "$1" = configerrors ] || exit 88\nprintf "\\n"\n');p.chmod(0o755)
        self.before=self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file()}

    def invoke(self,*args,**env):
        out,err=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,{**self.env,**env},clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as e:code=e.code
        return code,out.getvalue(),err.getvalue()

    def report(self,out):
        archive=Path(next(v.removeprefix('Return archive: ') for v in out.splitlines() if v.startswith('Return archive: ')));self.assertEqual(archive.name,archive.parent.name+'.tar.gz')
        with tarfile.open(archive) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        import hashlib
        pins={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin);pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'});return json.loads(blobs['report.json']),archive,blobs

    def test_four_helpers_change_literal_before_bodies_and_no_audio_actions(self):
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,blobs=self.report(out);after=self.inventory()
        self.assertEqual({k for k in set(after)|set(self.before) if after.get(k)!=self.before.get(k)},{'scripts/Volume.sh','scripts/Sounds.sh','scripts/MediaCtrl.sh','scripts/Backlight.sh'})
        for name in ['Volume.sh','Sounds.sh','MediaCtrl.sh','Backlight.sh']:self.assertEqual(blobs['helper-before/'+name],self.before['scripts/'+name][0])
        self.assertEqual(len(r['file_journal']['rows']),4);self.assertTrue(r['helper_capture_consistent']);self.assertTrue(r['profile_data_preserved']);self.assertTrue(r['mutating_dependencies_present']);self.assertTrue(r['sound_player_present'])
        self.assertEqual(r['observations']['speaker']['command']['stdout'],'50 %\n');self.assertEqual(r['observations']['volume_feedback_file']['status'],'RESOLVED')
        calls=fixtures.Audio.calls(self);self.assertTrue(calls)
        self.assertFalse(any(c[0]=='pamixer' and any(v in c for v in ['-i','-d','-m','-u']) or c[0] in ['notify-send','pw-play','paplay','aplay'] for c in calls))
        self.assertFalse((self.runtime/'hypr-volume').exists())

    def test_repeat_unique_evidence_and_guarded_rollback(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);first,path1,_=self.report(out);after=self.inventory()
        code,out,err=self.invoke();self.assertEqual(code,0,err);second,path2,_=self.report(out)
        self.assertNotEqual(path1,path2);self.assertEqual(second['installation']['status'],'ALREADY_REPAIRED');self.assertEqual(after,self.inventory())
        journal=Path(first['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal));self.assertEqual(code,0,err);self.assertEqual(self.inventory(),self.before)

    def test_unknown_personal_input_stops_all_writes_and_is_returned_for_review(self):
        raw=b'#!/bin/sh\n# new personal theme setting\n';(self.scripts/'Sounds.sh').write_bytes(raw);before=self.inventory()
        code,out,err=self.invoke();self.assertEqual(code,1,out+err);r,_,blobs=self.report(out)
        self.assertEqual(before,self.inventory());self.assertEqual(blobs['helper-before/Sounds.sh'],raw);self.assertNotIn('observations',r);self.assertEqual(fixtures.Audio.calls(self),[])

    def test_linked_helper_preserved_without_capture_or_install(self):
        path=self.scripts/'Sounds.sh';path.unlink();target=self.home/'private-file';target.write_text('preserved');path.symlink_to(target)
        code,out,err=self.invoke();self.assertEqual(code,1,out+err);r,_,blobs=self.report(out)
        self.assertNotIn('helper-before/Sounds.sh',blobs);self.assertTrue(path.is_symlink());self.assertEqual(target.read_text(),'preserved')
        self.assertEqual((self.scripts/'Volume.sh').read_bytes(),self.before['scripts/Volume.sh'][0]);self.assertNotIn('observations',r)

    def test_plan_never_queries_or_writes_and_rollback_preserves_later_edit(self):
        code,out,err=self.invoke('--plan');self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before);self.assertEqual(fixtures.Audio.calls(self),[])
        code,out,err=self.invoke();self.assertEqual(code,0,err);r,_,_=self.report(out)
        (self.scripts/'Volume.sh').write_text('later personal edit\n');before=self.inventory();journal=Path(r['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal));self.assertEqual(code,1,out+err);self.assertEqual(self.inventory(),before)

    def test_failed_audio_read_preserves_installed_state_and_sound_lookup_is_read_only(self):
        code,out,err=self.invoke(READ_FAIL='1');self.assertEqual(code,3,out+err);r,_,_=self.report(out)
        self.assertEqual(r['installation']['status'],'INSTALLED_ACCEPTANCE_PENDING');self.assertTrue(r['profile_data_preserved']);self.assertEqual(r['observations']['speaker']['status'],'READ_FAILED')
        self.assertEqual(r['observations']['volume_feedback_file']['status'],'RESOLVED')
        self.assertFalse(any(c[0] in ['pw-play','paplay','aplay'] for c in fixtures.Audio.calls(self)))


if __name__=='__main__':unittest.main(verbosity=2)
