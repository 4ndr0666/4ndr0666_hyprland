import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import runpy
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_native_idle_update as builder
from waybar_idle_migration import Jsonc
spec=importlib.util.spec_from_file_location('startup_fixtures',ROOT/'tests/test_idle_startup_update.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Receiving(unittest.TestCase):
    def invoke(self,*args):
        out,err=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as error:code=error.code
        self.last_output=out.getvalue();value=json.JSONDecoder().raw_decode(self.last_output)[0] if self.last_output.strip() else {}
        return code,value,err.getvalue()
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['NATIVE_IDLE_ARTIFACT']) if os.environ.get('NATIVE_IDLE_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('NATIVE_IDLE_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        fixture.Receiving.setUp(self);self.waybar=self.home/'.config/waybar';shutil.copytree(ROOT/'config/waybar',self.waybar,symlinks=True)
        for name in ['Modules','ModulesCustom']:(self.waybar/name).write_bytes(builder.parent.blob(builder.parent.BASE,'config/waybar/'+name))
        (self.root/'scripts/Hypridle.sh').write_bytes(builder.parent.blob(builder.parent.BASE,'config/hypr/scripts/Hypridle.sh'));(self.root/'scripts/Hypridle.sh').chmod(0o755)
        config=self.waybar/'config';config.write_bytes(config.read_bytes().replace(b'"idle_inhibitor"',b'"custom/hypridle"'))
        self.bin=self.home/'bin';self.bin.mkdir()
        for name in ['waybar','hyprlock']:
            path=self.bin/name;path.write_text('#!/bin/sh\ntouch "$HOME/SHOULD_NOT_RUN"\nexit 99\n');path.chmod(0o755)
        self.env['PATH']=str(self.bin)+':'+os.environ['PATH'];self.before=self.inventory()
    def inventory(self):
        out={}
        for p in (self.home/'.config').rglob('*'):
            if p.is_symlink():out[str(p.relative_to(self.home))]=('link',os.readlink(p))
            elif p.is_file():out[str(p.relative_to(self.home))]=('file',p.read_bytes(),p.stat().st_mode&0o777)
        return out
    def report(self,j):
        archive=next((self.home/'.local/state/gup-r7').glob('native-idle-review-*/*.tar.gz'))
        with tarfile.open(archive) as t:
            self.assertTrue(all(m.isfile() for m in t));blobs={m.name:t.extractfile(m).read() for m in t}
        import hashlib
        self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(),self.last_output)
        pins={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin);pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'});return json.loads(blobs['report.json'])
    def test_complete_file_migration_preserves_every_other_user_byte_and_all_styles(self):
        actual_run=subprocess.run
        def syntax_only(argv,*args,**kwargs):
            self.assertEqual(argv,['bash','-n']);return actual_run(argv,*args,**kwargs)
        with mock.patch.object(subprocess,'run',side_effect=syntax_only):code,j,err=self.invoke()
        self.assertEqual(code,0,err);after=self.inventory();changed={p for p in set(after)|set(self.before) if after.get(p)!=self.before.get(p)}
        active=str((self.waybar/'config').resolve().relative_to(self.home))
        self.assertEqual(changed,{'.config/hypr/configs/Startup_Apps.lua','.config/hypr/scripts/IdleSession.py','.config/hypr/scripts/Hypridle.sh','.config/waybar/Modules','.config/waybar/ModulesCustom',active})
        self.assertFalse((self.home/'SHOULD_NOT_RUN').exists());r=self.report(j);self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['installed']),6);self.assertTrue(r['active_graph']['native_references'])
        value=Jsonc((self.waybar/'Modules').read_text()).root['value']['idle_inhibitor'];self.assertEqual(value['on-click-right'],'hyprlock');self.assertNotIn('on-click',value)
    def test_repeat_receipt_and_real_file_rollback_preserve_the_original_tree(self):
        code,j,err=self.invoke();self.assertEqual(code,0,err);installed=self.inventory();journal=str(Path(j['transaction'])/'journal.json')
        code,j,err=self.invoke();self.assertEqual(code,0,err);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(installed,self.inventory())
        code,j,err=self.invoke('--rollback',journal);self.assertEqual(code,0,err);self.assertEqual(self.inventory(),self.before)
    def test_unknown_right_click_and_critical_duplicate_refuse_before_any_config_write(self):
        modules=self.waybar/'Modules';raw=modules.read_bytes()
        for key in ['"on-click-right":"personal-tool",','"format":"one","format":"two",']:
            modules.write_bytes(raw.replace(b'"idle_inhibitor": {',b'"idle_inhibitor": {'+key.encode()));before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
        self.assertFalse((self.home/'SHOULD_NOT_RUN').exists())
    def test_internal_active_layout_symlink_is_preserved_and_its_target_is_updated(self):
        config=self.waybar/'config';raw=config.read_bytes();config.unlink();target=self.waybar/'configs/personal current';target.write_bytes(raw);config.symlink_to('configs/personal current')
        code,j,err=self.invoke();self.assertEqual(code,0,err);self.assertTrue(config.is_symlink());self.assertEqual(os.readlink(config),'configs/personal current');self.assertNotIn('custom/hypridle',target.read_text())
    def test_external_links_and_cyclic_includes_are_preserved(self):
        config=self.waybar/'config';raw=config.read_bytes();config.unlink();outside=self.home/'private';outside.write_bytes(raw);config.symlink_to(outside);before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);self.assertEqual(outside.read_bytes(),raw)
        config.unlink();config.write_bytes(raw);custom=self.waybar/'UserModules';custom.write_text('{"include":"config"}');before=self.inventory();code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_plan_changes_no_config_and_later_edits_block_rollback(self):
        code,j,err=self.invoke('--plan');self.assertEqual(code,0,err);self.assertEqual(j['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before)
        code,j,err=self.invoke();self.assertEqual(code,0,err);path=self.waybar/'Modules';path.write_bytes(path.read_bytes()+b'\n// later personal edit\n');before=self.inventory();code,j,err=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_observed_native_two_bar_profile_remains_byte_identical_during_full_install(self):
        raw=(ROOT/'tests/fixtures/personal-paths/idle-origin-desktop/native-summitsplit.jsonc').read_bytes();path=self.waybar/'configs/[TOP & BOT] SummitSplit';path.write_bytes(raw)
        code,j,err=self.invoke();self.assertEqual(code,0,err);self.assertEqual(path.read_bytes(),raw)
        report=self.report(j);compat=report['active_graph']['unchanged_compatibility_syntax'];self.assertEqual(compat[str(path)],['unchanged-terminal-root-comma']);self.assertTrue(report['protected_preserved'])
    def test_refusal_collects_multiple_bounded_layout_failures_before_any_config_change(self):
        a=self.waybar/'configs/[TOP & BOT] SummitSplit';b=self.waybar/'configs/[BOT] Simple'
        a.write_text('{"broken-one":');b.write_text('{"broken-two":');before=self.inventory()
        code,j,err=self.invoke();self.assertEqual(code,1);self.assertEqual(before,self.inventory());report=self.report(j)
        errors={row['path']:row['error'] for row in report['preflight_errors']};self.assertIn(str(a),errors);self.assertIn(str(b),errors)


if __name__=='__main__':unittest.main(verbosity=2)
