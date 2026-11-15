"""Exercise the pinned receiving entrypoint, its real helper and guarded recovery."""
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
import build_keyboard_global_update as builder
spec=importlib.util.spec_from_file_location('global_fixtures',ROOT/'tests/test_keyboard_global.py');fixtures=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixtures)


class Receiving(unittest.TestCase):
    calls=fixtures.KeyboardGlobal.calls
    switches=fixtures.KeyboardGlobal.switches
    put=fixtures.KeyboardGlobal.put

    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['KEYBOARD_GLOBAL_UPDATE_ARTIFACT']) if os.environ.get('KEYBOARD_GLOBAL_UPDATE_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('KEYBOARD_GLOBAL_UPDATE_ARTIFACT'):builder.build('HEAD',cls.artifact)

    def setUp(self):
        fixtures.KeyboardGlobal.setUp(self);self.root=self.home/'.config/hypr';self.root.mkdir(parents=True)
        for d in ['scripts','configs','UserConfigs','UserScripts','animations','Monitor_Profiles']:(self.root/d).mkdir()
        self.helper=self.root/'scripts/KeyboardLayout.sh';self.helper.write_bytes((ROOT/builder.FIX/'scripts/KeyboardLayout.sh').read_bytes());self.helper.chmod(0o755)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        for name in ['configs/Keybinds.lua','configs/SystemSettings.lua','configs/Startup_Apps.lua','UserConfigs/Startup_Apps.lua','UserConfigs/UserSettings.lua','UserConfigs/UserKeybinds.lua','UserConfigs/UserAnimations.lua','UserScripts/4ndr0init.sh','scripts/Tak0-Per-Window-Switch.sh','scripts/KeybindsLayoutInit.sh','scripts/TouchPad.sh','animations/user.lua','Monitor_Profiles/user.lua','monitors.lua','workspaces.lua']:
            (self.root/name).write_text('# protected personal bytes\n')
        cache=self.home/'.cache/kb_layout_per_window';cache.parent.mkdir();cache.write_text('0x123:"us"\n')
        p=self.bin/'hyprctl';p.write_text(fixtures.FAKE.replace("if a in [['devices','-j'],['-j','devices']]:","if a==['configerrors']:print('');sys.exit(0)\nif a in [['devices','-j'],['-j','devices']]:"));p.chmod(0o755)
        self.put([fixtures.keyboard('logitech-k360','us','')]);self.before=self.inventory()
    def inventory(self):return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file()}
    def invoke(self,*args):
        out,err=io.StringIO(),io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as e:code=e.code
        return code,out.getvalue(),err.getvalue()
    def report(self,out):
        archive=Path(next(v.removeprefix('Return archive: ') for v in out.splitlines() if v.startswith('Return archive: ')))
        with tarfile.open(archive) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        import hashlib
        pins={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin);pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'});return json.loads(blobs['report.json']),archive,blobs
    def test_only_global_helper_changes_and_read_only_receipt_is_literal(self):
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,blobs=self.report(out);after=self.inventory()
        self.assertEqual({k for k in set(after)|set(self.before) if after.get(k)!=self.before.get(k)},{'scripts/KeyboardLayout.sh'})
        self.assertEqual(blobs['helper-before/KeyboardLayout.sh'],self.before['scripts/KeyboardLayout.sh'][0]);self.assertTrue(r['helper_capture_consistent']);self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['file_journal']['rows']),1)
        self.assertEqual(r['global_status']['stdout'],'us\n');self.assertFalse(self.switches());self.assertEqual(self.calls(),[['devices','-j'],['configerrors']]);self.assertEqual((self.home/'.cache/kb_layout_per_window').read_text(),'0x123:"us"\n')
    def test_repeat_unique_receipts_and_guarded_rollback(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);r,p1,_=self.report(out);installed=self.inventory()
        code,out,err=self.invoke();self.assertEqual(code,0,err);r2,p2,_=self.report(out);self.assertNotEqual(p1,p2);self.assertEqual(r2['installation']['status'],'ALREADY_REPAIRED');self.assertEqual(installed,self.inventory())
        code,out,err=self.invoke('--rollback',str(Path(r['installation']['transaction'])/'journal.json'));self.assertEqual(code,0,err);self.assertEqual(self.inventory(),self.before)
    def test_unreviewed_helper_or_loader_stops_all_source_writes(self):
        for target in [self.helper,self.root/'hyprland.lua']:
            original=target.read_bytes();target.write_bytes(original+b'\n# user edit\n');before=self.inventory()
            code,out,err=self.invoke();self.assertEqual(code,1,out+err);r,_,_=self.report(out);self.assertEqual(r['installation']['status'],'PRECHECK_STOPPED');self.assertEqual(self.inventory(),before);self.assertFalse(self.calls());target.write_bytes(original)
    def test_plan_does_not_install_or_query(self):
        code,out,err=self.invoke('--plan');self.assertEqual(code,0,out+err);self.assertEqual(self.inventory(),self.before);self.assertFalse(self.calls())
    def test_linked_helper_is_preserved_not_invoked(self):
        original=self.home/'private';original.write_text('never run');self.helper.unlink();self.helper.symlink_to(original)
        code,out,err=self.invoke();self.assertEqual(code,1,out+err);self.assertTrue(self.helper.is_symlink());self.assertEqual(original.read_text(),'never run');self.assertFalse(self.calls())
    def test_rollback_refuses_later_personal_edits(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);r,_,_=self.report(out)
        self.helper.write_text('#!/bin/bash\n# new personal edit\n');before=self.inventory()
        code,out,err=self.invoke('--rollback',str(Path(r['installation']['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_real_cli_help_and_unreviewed_host_plan_preserve_target(self):
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--help'],env=self.env,capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout)
        # This workspace is intentionally not the native desktop host.
        self.assertNotEqual(socket.gethostname().split('.',1)[0],'theworkpc')
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--plan'],env=self.env,capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,1,p.stdout+p.stderr);self.assertIn('reviewed desktop/Pi',p.stderr);self.assertEqual(self.inventory(),self.before);self.assertFalse(self.calls())

if __name__=='__main__':unittest.main(verbosity=2)
