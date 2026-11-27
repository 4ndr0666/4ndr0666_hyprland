"""Preserve the actual personal modules while repairing selected startup/UI routes."""
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
ROOT=Path(__file__).resolve().parents[1];FIX=ROOT/'tests/fixtures/personal-paths/current-desktop'
spec=importlib.util.spec_from_file_location('desktop_repairs',ROOT/'scripts/build_personal_path_update.py');repairs=importlib.util.module_from_spec(spec);spec.loader.exec_module(repairs)
class CurrentDesktopTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="desktop ' route ");self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name);self.home=self.base/'home with spaces';self.home.mkdir()
    def lua(self,raw,startup=False):
        module=self.base/'module.lua';module.write_bytes(raw);harness=self.base/'harness.lua'
        if startup:
            harness.write_text('hl={on=function(event,fn) assert(event=="hyprland.start");fn() end,exec_cmd=function(cmd)print(cmd)end};dofile(arg[1])\n')
        else:
            harness.write_text('hl={dsp={exec_cmd=function(c)return c end,focus=function()return{}end,layout=function()return{}end},bind=function(key,cmd)if type(cmd)=="string" then print(key.."\\t"..cmd)end end};_G.user_defaults={term="kitty"};dofile(arg[1])\n')
        lua=shutil.which('texlua') or shutil.which('lua');self.assertTrue(lua)
        run=subprocess.run([lua,str(harness),str(module)],env={**os.environ,'HOME':str(self.home)},capture_output=True,text=True,timeout=10);self.assertEqual(run.returncode,0,run.stderr);return run.stdout.splitlines()
    def test_current_startup_retains_personal_apps_manual_lock_and_one_wallpaper_owner(self):
        before=(FIX/'configs/Startup_Apps.lua').read_bytes();after=repairs.current_startup(before)
        old=self.lua(before,True);new=self.lua(after,True)
        self.assertNotIn('awww-daemon --format xrgb',new);self.assertEqual(len(new),len(old)-1)
        unchanged=[s for s in old if s not in ['awww-daemon --format xrgb','nm-tray']]
        self.assertEqual([s for s in new if not s.startswith("sh -c 'if command -v nm-tray")],unchanged)
        self.assertFalse(any('LockScreen.sh' in s for s in new));self.assertIn(b'local lock =',after)
        command=next(s for s in new if s.startswith('sh -c'));args=shlex.split(command)
        providers=self.base/'providers';providers.mkdir();marker=self.base/'tray-called'
        for available in [False,True]:
            if available:
                path=providers/'nm-tray';path.write_text('#!/bin/sh\nprintf called > "$MARKER"\n');path.chmod(0o700)
            run=subprocess.run(['/bin/sh',*args[1:]],env={'PATH':str(providers),'MARKER':str(marker)},capture_output=True,text=True,timeout=5)
            self.assertEqual(run.returncode,0,run.stderr);self.assertEqual(marker.exists(),available)
    def test_real_lua_preserves_every_other_personal_command(self):
        before=(FIX/'UserConfigs/UserKeybinds.lua').read_bytes();after=repairs.current_user_bindings(before)
        old=dict(s.split('\t',1) for s in self.lua(before));new=dict(s.split('\t',1) for s in self.lua(after))
        changed={key for key in old if old[key]!=new[key]};self.assertEqual(changed,{'SUPER + SHIFT + F8','SUPER + F10','SUPER + SHIFT + F10'});self.assertEqual(set(old),set(new))
        self.assertEqual(shlex.split(new['SUPER + SHIFT + F8']),['kitty','-e',str(self.home/'.local/bin/4ndr0pac')])
        self.assertEqual(shlex.split(new['SUPER + F10']),['mpv','--player-operation-mode=pseudo-gui'])
        self.assertEqual(shlex.split(new['SUPER + SHIFT + F10']),[str(self.home/'.local/bin/wofi_media.sh')])
        self.assertEqual(shlex.split(new['SUPER + F2']),['kitty','-e','lf']);self.assertIn(b'/home/git/clone/4ndr0666/scr/media/dorkmaster/dorkmaster.py',after)
    def test_both_clickable_hint_variants_launch_matching_tools(self):
        providers=self.base/'bin';providers.mkdir();log=self.base/'calls.json'
        stub='''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
if name=='pidof':raise SystemExit(1)
if name=='notify-send':raise SystemExit(0)
if name=='yad':print('key|op|'+os.environ['SELECTION']);raise SystemExit(0)
Path(os.environ['CALLS']).write_text(json.dumps({'name':name,'args':sys.argv[1:]}))
'''
        for name in ['pidof','pkill','yad','notify-send','kitty','mpv','4ndr0pac','wofi_media.sh','vidcut']:
            p=providers/name;p.write_text(stub);p.chmod(0o700)
        local=self.home/'.local/bin';local.mkdir(parents=True)
        for name in ['4ndr0pac','wofi_media.sh','vidcut']:(local/name).symlink_to(providers/name)
        cases=[('UserScripts/KeyHints.sh',repairs.current_personal_hints,['lf','4ndr0pac','mpv','wofi_media.sh','vidcut']),('scripts/KeyHints.sh',repairs.current_system_hints,['LF','4ndr0pac','MPV','wofi_media.sh','Vidcut'])]
        for name,transform,targets in cases:
            script=self.base/('personal.sh' if name.startswith('User') else 'system.sh');script.write_bytes(transform((FIX/name).read_bytes()))
            for target in targets:
                if log.exists():log.unlink()
                run=subprocess.run(['bash',str(script)],env={**os.environ,'HOME':str(self.home),'PATH':str(providers)+':'+os.environ['PATH'],'SELECTION':target,'CALLS':str(log)},capture_output=True,text=True,timeout=10)
                self.assertEqual(run.returncode,0,run.stderr);deadline=time.monotonic()+3
                while True:
                    try:
                        entry=json.loads(log.read_text());break
                    except (FileNotFoundError,json.JSONDecodeError):
                        if time.monotonic()>=deadline:raise
                        time.sleep(0.01)
                if target.lower()=='lf':self.assertEqual(entry,{'name':'kitty','args':['-e','lf']})
                elif target=='4ndr0pac':self.assertEqual(entry,{'name':'kitty','args':['-e',str(local/'4ndr0pac')]})
                elif target.lower()=='mpv':self.assertEqual(entry,{'name':'mpv','args':['--player-operation-mode=pseudo-gui']})
                else:self.assertEqual(entry,{'name':target.lower() if target=='Vidcut' else target,'args':[]})
    def test_literal_transforms_reject_unsupported_input(self):
        for transform in [repairs.current_startup,repairs.current_user_bindings,repairs.current_personal_hints,repairs.current_system_hints]:
            with self.assertRaises(ValueError):transform(b'unknown replacement input\n')
if __name__=='__main__':unittest.main(verbosity=2)
