"""Exercise actual desktop menu consumers with isolated filesystem/app endpoints."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shlex
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / 'tests/fixtures/personal-paths/menu-desktop'
sys.path.insert(0, str(ROOT / 'scripts'))
import build_desktop_path_update as builder

STUB = '''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
with open(os.environ['CALLS'],'a') as f:f.write(json.dumps([name,*sys.argv[1:]])+'\\n')
if name in ['pgrep','pidof']:raise SystemExit(1)
if name=='hyprctl':
 if sys.argv[1:]==['-j','binds']:
  print(os.environ.get('BINDS','[]'));raise SystemExit(int(os.environ.get('IPC_RC','0')))
 if 'activewindow' in sys.argv:
  print('at: 0,0\\nsize: 640,480');raise SystemExit(0)
 print('[]');raise SystemExit(0)
if name=='rofi':
 Path(os.environ['MENU']).write_text(sys.stdin.read())
 print(os.environ.get('CHOICE',''));raise SystemExit(int(os.environ.get('CANCEL','0')))
if name=='xdg-user-dir':print(os.environ['HOME']+'/Pictures');raise SystemExit(0)
if name=='slurp':
 print('0,0 100x100');raise SystemExit(int(os.environ.get('SLURP_RC','0')))
if name=='grim':
 if os.environ.get('GRIM_FAIL'):raise SystemExit(9)
 if sys.argv[-1]=='-':sys.stdout.buffer.write(b'PNG')
 else:Path(sys.argv[-1]).write_bytes(b'PNG')
if name=='wl-copy':sys.stdin.buffer.read();raise SystemExit(int(os.environ.get('COPY_RC','0')))
if name=='PlayWithMPV.sh':raise SystemExit(0)
if name=='Animations.sh':raise SystemExit(23)
'''

class DesktopMenus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
        cls.changes = builder.variants(cls.ref)
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="desktop menu ' ")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home with spaces'
        self.hypr = self.home / '.config/hypr'
        self.hypr.mkdir(parents=True)
        self.bin = Path(self.temp.name) / 'providers'; self.bin.mkdir()
        self.log = Path(self.temp.name) / 'calls'
        self.menu = Path(self.temp.name) / 'menu'
        for n in ['pgrep','pkill','pidof','hyprctl','rofi','kitty','nvim','notify-send','xdg-user-dir','slurp','grim','wl-copy','viewnior','sleep','play-with-mpv']:
            p=self.bin/n;p.write_text(STUB);p.chmod(0o700)
        self.env={**os.environ,'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'.config'),'PATH':str(self.bin)+':'+os.environ['PATH'],'CALLS':str(self.log),'MENU':str(self.menu)}
    def calls(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []
    def run_script(self,name,**values):
        if self.log.exists():self.log.unlink()
        return subprocess.run(['bash',str(self.hypr/name)],env={**self.env,**values},capture_output=True,text=True,timeout=10)
    def put(self,name,raw):
        p=self.hypr/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);p.chmod(0o755 if name.endswith(('.sh','.py')) else 0o644)
    def test_keybind_search_real_parser_live_and_source_fallback(self):
        for n in ['scripts/KeyBinds.sh','scripts/keybinds_parser.py']:self.put(n,self.changes[n][1])
        for n in ['configs/Keybinds.lua','UserConfigs/Laptops.lua']:
            self.put(n,(ROOT/'config/hypr'/n).read_bytes())
        self.put('UserConfigs/UserKeybinds.lua',self.changes['UserConfigs/UserKeybinds.lua'][1])
        live=[{'modmask':64,'key':'F5','description':'Actual browser bridge callback','dispatcher':'exec','arg':'x','submap':''},{'modmask':65,'key':'','keycode':10,'description':'actual workspace','submap':''}]
        r=self.run_script('scripts/KeyBinds.sh',BINDS=json.dumps(live));self.assertEqual(r.returncode,0,r.stderr)
        text=self.menu.read_text();self.assertIn('SUPER+F5 — Actual browser bridge callback',text);self.assertIn('SUPER+SHIFT+code:10',text)
        for values in [{'IPC_RC':'1'},{'BINDS':'not json'}]:
            r=self.run_script('scripts/KeyBinds.sh',**values);self.assertEqual(r.returncode,0,r.stderr)
            text=self.menu.read_text();self.assertIn('SUPER+D — app launcher',text);self.assertIn('SUPER+F5 — Play-with-mpv',text);self.assertNotIn('no keybinds found',text)
    def test_legacy_conf_unbind_rebind_warning_and_json_contract(self):
        spec=importlib.util.spec_from_file_location('parser',ROOT/'config/hypr/scripts/keybinds_parser.py');parser=importlib.util.module_from_spec(spec);spec.loader.exec_module(parser)
        a=Path(self.temp.name)/'defaults.conf';b=Path(self.temp.name)/'user.conf'
        a.write_text('bind = SUPER, A, exec, first\nbind = SUPER, B, exec, old\n')
        b.write_text('unbind = SUPER, A\nbindd = SUPER, B, My override, exec, next\n')
        warnings=[];binds,_=parser.parse_files([str(a),str(b)],warnings)
        self.assertEqual(parser.format_for_rofi(binds),['SUPER+B — My override']);self.assertEqual(warnings,['unbind = SUPER, B'])
        b.write_text('unbind = SUPER, A\nbind = SUPER, A, exec, restored\n');binds,_=parser.parse_files([str(a),str(b)])
        self.assertIn('SUPER+A — exec restored',parser.format_for_rofi(binds))
    def test_quick_settings_paths_retirement_cancellation_and_child_failure(self):
        self.put('scripts/4ndr0666_Quick_Settings.sh',self.changes['scripts/4ndr0666_Quick_Settings.sh'][1])
        self.put('UserConfigs/01-UserDefaults.lua',b'local term = "kitty"\nhl.env("EDITOR", "nvim")\n')
        choices={'Edit User Settings':'UserConfigs/UserSettings.lua','Edit User Workspace Rules':'UserConfigs/WorkSpaceRules.lua','Edit System Default Settings':'configs/SystemSettings.lua'}
        for choice,name in choices.items():
            self.put(name,b'-- user chosen config\n');r=self.run_script('scripts/4ndr0666_Quick_Settings.sh',CHOICE=choice);self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn(['kitty','-e','nvim',str(self.hypr/name)],self.calls());self.assertNotIn('Switch Dark-Light',self.menu.read_text())
        r=self.run_script('scripts/4ndr0666_Quick_Settings.sh',CANCEL='1');self.assertEqual(r.returncode,0);self.assertFalse(any(c[0]=='kitty' for c in self.calls()))
        self.put('scripts/Animations.sh',STUB.encode());r=self.run_script('scripts/4ndr0666_Quick_Settings.sh',CHOICE='Choose Hyprland Animations');self.assertEqual(r.returncode,23,r.stderr)
    def screenshot_setup(self,raw):
        self.put('UserScripts/RofiScreenshot.sh',raw)
        r=self.home/'.config/rofi';r.mkdir(parents=True,exist_ok=True);(r/'wallust').mkdir(exist_ok=True)
        (r/'screenshot.rasi').write_text('USE_ICON=NO\n');(r/'wallust/colors-rofi.rasi').write_text('normal-background: #112233;\nselected-normal-background: #445566;\n')
    def test_screenshot_cancel_fail_and_clipboard_failure(self):
        self.screenshot_setup(self.changes['UserScripts/RofiScreenshot.sh'][1])
        for values in [{'CHOICE':' Capture Area','SLURP_RC':'1'},{'CANCEL':'1'},{'CHOICE':' Cancel'}]:
            r=self.run_script('UserScripts/RofiScreenshot.sh',**values);self.assertEqual(r.returncode,0,r.stderr);self.assertFalse(any(c[0] in ['grim','wl-copy','viewnior'] for c in self.calls()))
        r=self.run_script('UserScripts/RofiScreenshot.sh',CHOICE=' Capture Desktop',GRIM_FAIL='1');self.assertNotEqual(r.returncode,0);self.assertFalse(any(c[0] in ['wl-copy','viewnior'] for c in self.calls()));self.assertFalse(list(self.home.glob('Pictures/screenshots/*.png')))
        r=self.run_script('UserScripts/RofiScreenshot.sh',CHOICE=' Capture Desktop',COPY_RC='8');self.assertNotEqual(r.returncode,0);self.assertEqual(len(list(self.home.glob('Pictures/screenshots/*.png'))),1)
        self.assertFalse(any(c[-1]=='Copied to clipboard.' for c in self.calls()));self.assertTrue(any('clipboard copy failed' in c[-1] for c in self.calls() if c[0]=='notify-send'))
    def test_all_five_capture_modes_preserve_prior_files(self):
        self.screenshot_setup(self.changes['UserScripts/RofiScreenshot.sh'][1])
        earlier = self.home/'Pictures/Screenshots/earlier.png'
        earlier.parent.mkdir(parents=True)
        earlier.write_bytes(b'earlier capture')
        for choice in [' Capture Desktop',' Capture Area',' Capture Window',' Capture in 5s',' Capture in 10s']:
            r=self.run_script('UserScripts/RofiScreenshot.sh',CHOICE=choice);self.assertEqual(r.returncode,0,r.stderr)
            self.assertIn(['wl-copy','--type','image/png'], self.calls())
            menu = next(call for call in self.calls() if call[0] == 'rofi')
            self.assertEqual(menu[menu.index('-mesg')+1], f'Directory :: {self.home}/Pictures/screenshots')
        files=list(self.home.glob('Pictures/screenshots/*.png'));self.assertEqual(len(files),5);self.assertTrue(all(p.read_bytes()==b'PNG' for p in files))
        self.assertEqual(list(earlier.parent.iterdir()), [earlier])
        self.assertEqual(earlier.read_bytes(), b'earlier capture')
    def test_browser_bridge_delegates_to_package_entrypoint_without_mpv_substitution(self):
        self.put('scripts/PlayWithMPV.sh',self.changes['scripts/PlayWithMPV.sh'][1])
        r=self.run_script('scripts/PlayWithMPV.sh');self.assertEqual(r.returncode,0,r.stderr);self.assertIn(['play-with-mpv'],self.calls());self.assertFalse(any(c[0] in ['mpv','mpvplay','sudo','pacman'] for c in self.calls()))
        (self.bin/'play-with-mpv').unlink();r=self.run_script('scripts/PlayWithMPV.sh');self.assertEqual(r.returncode,127);self.assertIn('play-with-mpv-git',r.stderr)
    def test_exact_receiver_apply_repeat_rollback_and_unknown_file(self):
        spec=importlib.util.spec_from_file_location('fixture',ROOT/'tests/test_personal_path_update.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        C=mod.PersonalReceiverTests;C.setUpClass()
        try:
            t=C();t.setUp()
            try:
                for name,(before,after) in self.changes.items():
                    path=t.hypr/name
                    if before is None:
                        if path.exists():path.unlink()
                    else:path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(before);path.chmod(0o755 if name.endswith(('.sh','.py')) else 0o644)
                original=t.inventory();artifact=Path(self.temp.name)/'update.py';builder.build(self.ref,artifact);ns=runpy.run_path(str(artifact),run_name='fixture_library')
                def invoke(*args):
                    out=io.StringIO();err=io.StringIO()
                    with patch.object(socket,'gethostname',return_value='theworkpc'),patch.object(Path,'home',return_value=t.home),patch.dict(os.environ,{'HOME':str(t.home),'XDG_STATE_HOME':str(t.home/'.local/state')}),patch.object(sys,'argv',[str(artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):rc=ns['personal_main'](ns['PERSONAL']['metadata'],ns['PERSONAL']['config'])
                    return rc,out.getvalue(),err.getvalue()
                rc,out,err=invoke();self.assertEqual(rc,0,err);result=json.loads(out);journal=Path(result['transaction'])/'journal.json';after=t.inventory()
                self.assertEqual({n for n in set(original)|set(after) if original.get(n)!=after.get(n)},set(self.changes))
                for name,(_,expected) in self.changes.items():self.assertEqual(after[name][0],expected)
                count=len(list(journal.parent.parent.glob('user-tools-*/journal.json')));self.assertEqual(invoke()[0],0);self.assertEqual(t.inventory(),after);self.assertEqual(len(list(journal.parent.parent.glob('user-tools-*/journal.json'))),count)
                self.assertEqual(invoke('--rollback',str(journal))[0],0);self.assertEqual(t.inventory(),original)
                menu = t.hypr/'UserScripts/RofiScreenshot.sh'
                menu.write_bytes(builder.parent.blob(builder.MENU_BASE, builder.MENU_SCRIPT))
                rc,out,err=invoke();self.assertEqual(rc,0,err)
                self.assertEqual(menu.read_bytes(), self.changes['UserScripts/RofiScreenshot.sh'][1])
                (t.hypr/'scripts/KeyBinds.sh').write_text('user changed\n');before=t.inventory();self.assertEqual(invoke()[0],1);self.assertEqual(t.inventory(),before)
            finally:t.doCleanups()
        finally:C.tearDownClass()

if __name__=='__main__':unittest.main(verbosity=2)
