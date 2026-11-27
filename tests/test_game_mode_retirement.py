"""Retirement and actual packaged receiver tests without a desktop side effect."""
import contextlib
import hashlib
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import build_game_mode_retirement_update as builder
spec = importlib.util.spec_from_file_location('control_fixtures', ROOT/'tests/test_lua_controls.py')
fixtures = importlib.util.module_from_spec(spec); spec.loader.exec_module(fixtures)

PROBE = '''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(['hyprctl',*a])+'\\n')
if a==['configerrors']:print('' if not os.environ.get('CONFIG_ERRORS') else 'existing user config error')
elif a==['-j','binds']:
 print('{}' if os.environ.get('BAD_BINDS') else json.dumps([{'key':'O','modmask':72,'dispatcher':'exec','arg':str(h/'.config/hypr/scripts/ChangeBlur.sh'),'submap':''}]))
elif a[:2]==['-j','getoption']:
 key=a[2].split('.')[-1]
 print(json.dumps({'error':'missing'} if os.environ.get('BAD_OPTION') else {'bool':True} if key=='enabled' and os.environ.get('NATIVE_BOOL') else {'int':{'enabled':1,'size':5,'passes':2}[key]}))
else:print('FORBIDDEN ACTION',file=sys.stderr);sys.exit(90)
'''


class Retirement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(); cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact = Path(os.environ['GAME_MODE_ARTIFACT']) if os.environ.get('GAME_MODE_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('GAME_MODE_ARTIFACT'):
            builder.build('HEAD', cls.artifact)

    def setUp(self):
        fixtures.Controls.setUp(self)
        for name in ['GameMode.sh', '4ndr0666_Quick_Settings.sh']:
            raw = subprocess.check_output(['git', '-C', str(ROOT), 'show', builder.BASE+':config/hypr/scripts/'+name], timeout=30)
            (self.scripts/name).write_bytes(raw); (self.scripts/name).chmod(0o755)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        (self.root/'workspaces.lua').write_text('-- personal workspace policy\nreturn true\n')
        (self.bin/'hyprctl').write_text(PROBE)
        (self.bin/'pidof').write_text('#!/bin/sh\nexit 1\n'); (self.bin/'pidof').chmod(0o755)
        self.before = self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file()}

    def invoke(self, *args, **env):
        output, error = io.StringIO(), io.StringIO()
        with mock.patch.object(socket, 'gethostname', return_value='theworkpc'), mock.patch.object(Path, 'home', return_value=self.home), mock.patch.dict(os.environ, {**self.env, **env}, clear=True), mock.patch.object(sys, 'argv', [str(self.artifact), *args]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            try:runpy.run_path(str(self.artifact), run_name='__main__'); code=0
            except SystemExit as e:code=e.code
        return code, output.getvalue(), error.getvalue()

    def report(self, output):
        path = Path(next(v.removeprefix('Return archive: ') for v in output.splitlines() if v.startswith('Return archive: ')))
        self.assertEqual(path.name, path.parent.name+'.tar.gz')
        with tarfile.open(path) as t:blobs = {m.name:t.extractfile(m).read() for m in t}
        pins = {}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1); self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin); pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'})
        return json.loads(blobs['report.json']),path

    def test_only_two_files_retired_and_blur_capture_never_runs_an_effect(self):
        code,out,err = self.invoke(); self.assertEqual(code,0,out+err); r,_ = self.report(out)
        after=self.inventory(); changed={n for n in set(after)|set(self.before) if self.before.get(n)!=after.get(n)}
        self.assertEqual(changed,{'scripts/GameMode.sh','scripts/4ndr0666_Quick_Settings.sh'})
        self.assertEqual(len(r['file_journal']['rows']),2); self.assertTrue(r['profile_data_preserved'])
        self.assertEqual(r['blur_options'],{'enabled':1,'size':5,'passes':2}); self.assertEqual(r['matching_bindings'][0]['modmask'],72)
        self.assertTrue(all(c['exit']==0 for c in r['commands']))
        self.assertFalse(any('eval' in c['argv'] or 'dispatch' in c['argv'] or 'reload' in c['argv'] for c in r['commands']))

    def test_retired_entry_and_stale_menu_selection_are_inert_other_options_preserved(self):
        code,out,err=self.invoke(); self.assertEqual(code,0,err)
        calls=(self.home/'calls').read_bytes()
        p=subprocess.run(['bash',str(self.scripts/'GameMode.sh')],env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr); self.assertIn('retired',p.stderr); self.assertEqual((self.home/'calls').read_bytes(),calls)
        rofi='''#!/usr/bin/env python3
import os,sys
from pathlib import Path
Path(os.environ['HOME'],'menu-captured').write_text(sys.stdin.read())
print('Toggle Game Mode')
'''
        (self.bin/'rofi').write_text(rofi)
        p=subprocess.run(['bash',str(self.scripts/'4ndr0666_Quick_Settings.sh')],env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(p.returncode,0,p.stderr); self.assertEqual((self.home/'calls').read_bytes(),calls)
        observed=(self.home/'menu-captured').read_text().splitlines()
        old=self.before['scripts/4ndr0666_Quick_Settings.sh'][0].decode().split('cat <<EOF\n',1)[1].split('\nEOF',1)[0].splitlines()
        self.assertEqual(observed,[v for v in old if v!='Toggle Game Mode'])

    def test_repeat_unique_receipt_and_guarded_rollback(self):
        code,out,err=self.invoke(); self.assertEqual(code,0,err); first,path1=self.report(out); after=self.inventory()
        code,out,err=self.invoke(); self.assertEqual(code,0,err); second,path2=self.report(out)
        self.assertNotEqual(path1.name,path2.name); self.assertEqual(second['installation']['status'],'ALREADY_RETIRED'); self.assertEqual(self.inventory(),after)
        journal=Path(first['installation']['transaction'])/'journal.json'
        code,out,err=self.invoke('--rollback',str(journal)); self.assertEqual(code,0,err); self.assertEqual(self.inventory(),self.before)

    def test_unknown_menu_or_helper_stops_before_any_write(self):
        for name in ['GameMode.sh','4ndr0666_Quick_Settings.sh']:
            p=self.scripts/name;old=p.read_bytes();p.write_text('personal edit\n');before=self.inventory()
            code,out,err=self.invoke(); self.assertEqual(code,1,out+err); r,_=self.report(out)
            self.assertEqual(self.inventory(),before); self.assertNotIn('commands',r)
            p.write_bytes(old)

    def test_plan_cannot_probe_or_change_files(self):
        code,out,err=self.invoke('--plan'); self.assertEqual(code,0,err); self.assertEqual(json.loads(out)['status'],'PLAN_READY')
        self.assertEqual(self.inventory(),self.before); self.assertFalse((self.home/'calls').exists())

    def test_invalid_native_probes_keep_truthful_installed_state_and_backups(self):
        for env in [{'BAD_BINDS':'1'},{'BAD_OPTION':'1'},{'CONFIG_ERRORS':'1'}]:
            code,out,err=self.invoke(**env); self.assertEqual(code,3,out+err); r,_=self.report(out)
            self.assertIn(r['installation']['status'],['INSTALLED_ACCEPTANCE_PENDING','ALREADY_RETIRED'])
            self.assertTrue(r['profile_data_preserved']); self.assertEqual((self.scripts/'GameMode.sh').read_bytes(),(ROOT/'config/hypr/scripts/GameMode.sh').read_bytes())

    def test_actual_native_boolean_format_through_packaged_entrypoint(self):
        code,out,err=self.invoke(NATIVE_BOOL='1'); self.assertEqual(code,0,out+err); r,_=self.report(out)
        self.assertIs(r['blur_options']['enabled'],True); self.assertEqual(r['blur_options']['size'],5)
        self.assertTrue(r['profile_data_preserved']); self.assertNotIn('probe_error',r)

    def test_exact_saved_native_readings_and_strict_type_boundaries(self):
        namespace=runpy.run_path(str(self.artifact),run_name='replay_parser_only')
        parse=namespace['native_blur_options']
        captured=json.loads((ROOT/'tests/fixtures/personal-paths/game-mode-retirement/native-blur-options.json').read_text())['commands']
        # The previous implementation demonstrably rejects this unchanged native
        # JSON because enabled is bool. Do not turn missing int into zero/false.
        values=[json.loads(c['stdout']) for c in captured]
        self.assertTrue(any(type(v.get('int')) is not int for v in values))
        self.assertEqual(parse(captured),{'enabled':True,'size':5,'passes':2})
        def commands(enabled,size=5,passes=2):
            return [{'stdout':json.dumps(v)} for v in [enabled,{'int':size},{'int':passes}]]
        self.assertIs(parse(commands({'bool':False}))['enabled'],False)
        self.assertIs(parse(commands({'int':0}))['enabled'],False)
        self.assertIs(parse(commands({'int':1}))['enabled'],True)
        for args in [({'bool':1},),({'int':True},),({'int':2},),({'bool':True,'int':1},),({'error':'bad','bool':True},),({'bool':True},True),({'bool':True},5,'2'),({'bool':True},-1),({'bool':True},5,-1)]:
            with self.assertRaises(ValueError):parse(commands(*args))
        with self.assertRaises(ValueError):parse([])


if __name__ == '__main__':unittest.main(verbosity=2)
