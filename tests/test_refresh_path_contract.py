"""Validate finite border effects, safe refresh callers and retired legacy paths."""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_refresh_path_update as builder
STUB='''#!/usr/bin/env python3
import json,os,sys,time
from pathlib import Path
name=Path(sys.argv[0]).name
with open(os.environ['CALLS'],'a') as log:log.write(json.dumps([name,*sys.argv[1:]])+'\\n')
if name=='pgrep':raise SystemExit(1)
if name=='pkill':raise SystemExit(int(os.environ.get('PKILL_RC','1')))
if name=='qs':raise SystemExit(127)
if name in ['waybar','swaync','rofi']:
 while True:time.sleep(1)
if name=='swaync-client':raise SystemExit(int(os.environ.get('CLIENT_RC','0')))
if name=='hyprctl':
 if sys.argv[1]=='version':print('Tag: v0.57.0, commits: 8040');raise SystemExit(0)
 if sys.argv[1]=='configerrors':print(os.environ.get('CONFIG_ERRORS',''));raise SystemExit(0)
 if sys.argv[1]=='eval':Path(os.environ['LUA']).write_text(sys.argv[2])
 print(os.environ.get('IPC_REPLY','ok'));raise SystemExit(int(os.environ.get('IPC_RC','0')))
if name=='RainbowBorders.sh':raise SystemExit(int(os.environ.get('BORDER_RC','0')))
'''
class RefreshPaths(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(prefix="refresh ' paths ");self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name);self.home=self.base/'home with spaces';self.hypr=self.home/'.config/hypr';self.hypr.mkdir(parents=True);self.bin=self.base/'bin';self.bin.mkdir();self.log=self.base/'calls';self.lua=self.base/'payload.lua'
  for name in ['hyprctl','pgrep','pkill','qs','waybar','swaync','rofi','swaync-client','notify-send']:
   p=self.bin/name;p.write_text(STUB);p.chmod(0o700)
  self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':'+os.environ['PATH'],'CALLS':str(self.log),'LUA':str(self.lua)}
 def put(self,name,raw):
  p=self.hypr/name;p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(raw);p.chmod(0o755);return p
 def calls(self):return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []
 def run_script(self,name,*args,**env):
  if self.log.exists():self.log.unlink()
  process=subprocess.Popen(['bash',str(self.hypr/name),*args],env={**self.env,**env},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
  try:
   out,err=process.communicate(timeout=10);return subprocess.CompletedProcess(process.args,process.returncode,out,err)
  finally:
   try:os.killpg(process.pid,signal.SIGTERM)
   except ProcessLookupError:pass
 def test_all_modes_have_real_lua_table_and_reject_zero_exit_errors(self):
  lua = shutil.which('lua5.4') or shutil.which('lua') or shutil.which('texlua')
  self.assertIsNotNone(lua, 'Real Lua interpreter required')
  source=(ROOT/'config/hypr/UserScripts/RainbowBorders.sh').read_bytes()
  self.put('wallust/wallust-hyprland.conf',b'$color0 = rgb(123456)\n$color1 = rgb(abcdef)\n')
  for mode,count,angle in [('wallust_random',2,45),('rainbow',4,45),('gradient_flow',3,90)]:
   self.put('UserScripts/RainbowBorders.sh',source.replace(b'EFFECT_TYPE="wallust_random"',b'EFFECT_TYPE="'+mode.encode()+b'"'))
   result=self.run_script('UserScripts/RainbowBorders.sh');self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(len(self.calls()),1);self.assertEqual(self.calls()[0][1],'eval')
   code='hl={config=function(c)local g=c.general["col.active_border"];assert(type(g)=="table");assert(#g.colors=='+str(count)+');assert(g.angle=='+str(angle)+');for _,v in ipairs(g.colors)do assert(v:match("^rgba%(%x%x%x%x%x%x%x%x%)$"))end end}\n'+self.lua.read_text()
   p=self.base/'check.lua';p.write_text(code);r=subprocess.run([lua,str(p)],capture_output=True,text=True,timeout=5);self.assertEqual(r.returncode,0,r.stderr)
  result=self.run_script('UserScripts/RainbowBorders.sh',IPC_REPLY='error: rejected');self.assertNotEqual(result.returncode,0)
 def test_finite_effect_exits_and_refresh_teardown_errors_propagate(self):
  self.put('UserScripts/RainbowBorders.sh',STUB.encode())
  for name in ['scripts/Refresh.sh','scripts/RefreshNoWaybar.sh']:
   self.put(name,(ROOT/'config/hypr'/name).read_bytes())
   result=self.run_script(name,BORDER_RC='23');self.assertEqual(result.returncode,23,result.stderr)
   pkills=[c for c in self.calls() if c[0]=='pkill'];self.assertTrue(pkills);self.assertTrue(all('-x' in c and '-u' in c for c in pkills))
   result=self.run_script(name,BORDER_RC='0');self.assertEqual(result.returncode,0,result.stderr)
   result=self.run_script(name,PKILL_RC='3');self.assertEqual(result.returncode,3,result.stderr);self.assertFalse(any(c[0] in ['waybar','swaync','RainbowBorders.sh'] for c in self.calls()))
 def test_border_toggle_isolated_lock_and_link_guard(self):
  active=self.put('UserScripts/RainbowBorders.sh',b'#!/bin/sh\nEFFECT_TYPE="wallust_random"\nprintf borders >> "$CALLS"\nexit 0\n')
  self.put('scripts/Refresh.sh',b'#!/bin/sh\nexit 99\n')
  self.put('scripts/RainbowBordersToggle.sh',(ROOT/'config/hypr/scripts/RainbowBordersToggle.sh').read_bytes())
  r=self.run_script('scripts/RainbowBordersToggle.sh','--mode','gradient_flow');self.assertEqual(r.returncode,0,r.stderr);self.assertIn('EFFECT_TYPE="gradient_flow"',active.read_text())
  before=active.read_bytes();lock=self.hypr/'.rainbow-borders.lock'
  with lock.open('a') as stream:
   fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB);r=self.run_script('scripts/RainbowBordersToggle.sh','--disable');self.assertNotEqual(r.returncode,0);self.assertEqual(active.read_bytes(),before)
  target=self.base/'external.sh';target.write_bytes(before);active.unlink();active.symlink_to(target)
  r=self.run_script('scripts/RainbowBordersToggle.sh','--disable');self.assertNotEqual(r.returncode,0);self.assertTrue(active.is_symlink());self.assertEqual(target.read_bytes(),before)
 def test_retired_switcher_never_changes_user_directories(self):
  self.put('scripts/UserConfigsSwitcher.sh',(ROOT/'config/hypr/scripts/UserConfigsSwitcher.sh').read_bytes())
  self.put('UserConfigs/UserSettings.lua',b'personal live module\n');self.put('UserConfigsBak/UserSettings.lua',b'personal backup module\n')
  before={str(p.relative_to(self.hypr)):p.read_bytes() for p in self.hypr.rglob('*') if p.is_file()};r=self.run_script('scripts/UserConfigsSwitcher.sh');self.assertEqual(r.returncode,0);self.assertIn('retired',r.stderr);self.assertEqual({str(p.relative_to(self.hypr)):p.read_bytes() for p in self.hypr.rglob('*') if p.is_file()},before);self.assertEqual(self.calls(),[])
 def rules_setup(self):
  self.put('scripts/update_WindowRules.sh',(ROOT/'config/hypr/scripts/update_WindowRules.sh').read_bytes());target=self.put('configs/WindowRules.lua',b'-- old custom rules\n');target.chmod(0o640);source=self.put('configs/WindowRules-config-v3.lua',b'hl.window_rule({match={class="test"},float=true})\n');return target,source
 def test_rule_native_noop_and_legacy_apply_repeat_preserve_backups_modes(self):
  target,source=self.rules_setup();sentinel=self.put('configs/WindowRules.lua.bak',b'older user backup\n');old=target.read_bytes()
  r=self.run_script('scripts/update_WindowRules.sh');self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(target.read_bytes(),source.read_bytes());self.assertEqual(target.stat().st_mode&0o777,0o640);self.assertEqual(sentinel.read_bytes(),b'older user backup\n')
  backups=list(target.parent.glob('WindowRules.lua.backup.*'));self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),old)
  r=self.run_script('scripts/update_WindowRules.sh');self.assertEqual(r.returncode,0);self.assertEqual(self.calls(),[]);self.assertEqual(list(target.parent.glob('WindowRules.lua.backup.*')),backups)
  source.write_text('old migration source must not overwrite active native module\n');r=self.run_script('scripts/update_WindowRules.sh');self.assertEqual(r.returncode,0);self.assertIn(b'hl.window_rule(',target.read_bytes());self.assertEqual(self.calls(),[])
 def test_rule_failures_keep_active_module_or_committed_backup_truthful(self):
  target,source=self.rules_setup();old=target.read_bytes();outside=self.base/'external.lua';outside.write_bytes(source.read_bytes());source.unlink();source.symlink_to(outside)
  r=self.run_script('scripts/update_WindowRules.sh');self.assertNotEqual(r.returncode,0);self.assertEqual(target.read_bytes(),old)
  source.unlink();source.write_bytes(outside.read_bytes());r=self.run_script('scripts/update_WindowRules.sh',HYPRLAND_INSTANCE_SIGNATURE='test-session',IPC_REPLY='error: rejected');self.assertNotEqual(r.returncode,0);self.assertEqual(target.read_bytes(),source.read_bytes());self.assertTrue(any(p.read_bytes()==old for p in target.parent.glob('WindowRules.lua.backup.*')))
 def test_receiver_preserves_mode_disabled_state_repeats_and_rolls_back(self):
  spec=importlib.util.spec_from_file_location('receiver_fixture',ROOT/'tests/test_personal_path_update.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);C=mod.PersonalReceiverTests;C.setUpClass()
  try:
   for state in ['active','disabled']:
    t=C();t.setUp()
    try:
     all_variants=builder.variants(self.ref)
     for name,entry in all_variants.items():
      path=t.hypr/name
      if name.startswith('UserScripts/RainbowBorders.sh'):
       wanted='UserScripts/RainbowBorders.sh' if state=='active' else 'UserScripts/RainbowBorders.sh.bak'
       if name!=wanted:
        if path.exists():path.unlink()
        continue
       data=(ROOT/'tests/fixtures/personal-paths/refresh-desktop/UserScripts/RainbowBorders.sh').read_bytes().replace(b'EFFECT_TYPE="wallust_random"',b'EFFECT_TYPE="gradient_flow"')
      else:data=(ROOT/'tests/fixtures/personal-paths/refresh-desktop'/name).read_bytes()
      path.parent.mkdir(exist_ok=True,parents=True);path.write_bytes(data);path.chmod(0o755)
     before=t.inventory();artifact=self.base/('update-'+state+'.py');builder.build(self.ref,artifact);ns=runpy.run_path(str(artifact),run_name='fixture_library')
     def invoke(*args):
      out=io.StringIO();err=io.StringIO()
      with patch.object(Path,'home',return_value=t.home),patch.object(socket,'gethostname',return_value='theworkpc'),patch.dict(os.environ,{'HOME':str(t.home),'XDG_STATE_HOME':str(t.home/'.local/state')}),patch.object(sys,'argv',[str(artifact),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):rc=ns['personal_main'](ns['PERSONAL']['metadata'],ns['PERSONAL']['config'])
      return rc,out.getvalue(),err.getvalue()
     rc,out,err=invoke();self.assertEqual(rc,0,err);result=json.loads(out);after=t.inventory();changed={n for n in set(before)|set(after) if before.get(n)!=after.get(n)};self.assertEqual(len(changed),6);self.assertEqual(after[wanted][0].count(b'EFFECT_TYPE="gradient_flow"'),1)
     unwanted='UserScripts/RainbowBorders.sh.bak' if state=='active' else 'UserScripts/RainbowBorders.sh';self.assertNotIn(unwanted,after)
     journal=Path(result['transaction'])/'journal.json';self.assertEqual(invoke()[0],0);self.assertEqual(t.inventory(),after);self.assertEqual(invoke('--rollback',str(journal))[0],0);self.assertEqual(t.inventory(),before)
    finally:t.doCleanups()
  finally:C.tearDownClass()
 def test_native_probe_reports_active_disabled_failure_and_precheck(self):
  spec=importlib.util.spec_from_file_location('native_fixture',ROOT/'tests/test_personal_path_update.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);C=mod.PersonalReceiverTests;C.setUpClass()
  try:
   for case in ['active','disabled','probe-failure','unreviewed']:
    t=C();t.setUp()
    try:
     for name in builder.variants(self.ref):
      path=t.hypr/name
      if name.endswith('RainbowBorders.sh.bak'):continue
      data=(ROOT/'tests/fixtures/personal-paths/refresh-desktop'/name).read_bytes();path.parent.mkdir(exist_ok=True,parents=True);path.write_bytes(data);path.chmod(0o755)
     if case=='disabled':(t.hypr/'UserScripts/RainbowBorders.sh').rename(t.hypr/'UserScripts/RainbowBorders.sh.bak')
     if case=='unreviewed':(t.hypr/'scripts/Refresh.sh').write_text('new user edit\n')
     artifact=self.base/('native-'+case+'.py');builder.build(self.ref,artifact);ns=runpy.run_path(str(artifact),run_name='fixture_library');calls=[]
     def fake(argv,timeout=15):
      calls.append(argv);self.assertIn(argv[0],['hyprctl','bash'])
      if argv[0]=='bash':self.assertEqual(argv[1],str(t.hypr/'UserScripts/RainbowBorders.sh'))
      out='ok\n' if argv[-1]=='reload' else '[]' if argv[-1] in ['binds','instances'] else ''
      return {'argv':argv,'exit':23 if case=='probe-failure' and argv[0]=='bash' else 0,'stdout':out,'stderr':''}
     out=io.StringIO();err=io.StringIO();before=t.inventory()
     with patch.object(Path,'home',return_value=t.home),patch.object(socket,'gethostname',return_value='theworkpc'),patch.dict(os.environ,{'HOME':str(t.home),'XDG_STATE_HOME':str(t.home/'.local/state')}),patch.object(sys,'argv',[str(artifact)]),patch.dict(ns['refresh_native_main'].__globals__,{'bounded_probe':fake}),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):rc=ns['refresh_native_main'](ns['PERSONAL'])
     self.assertEqual(rc,1 if case=='unreviewed' else 3 if case=='probe-failure' else 0,err.getvalue())
     import tarfile
     archive=Path(next(x.removeprefix('Return archive: ') for x in out.getvalue().splitlines() if x.startswith('Return archive: ')))
     with tarfile.open(archive) as tar:blobs={m.name:tar.extractfile(m).read() for m in tar.getmembers()}
     for line in blobs['SHA256SUMS'].decode().splitlines():pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin)
     report=json.loads(blobs['report.json'])
     if case=='unreviewed':self.assertEqual(calls,[]);self.assertEqual(t.inventory(),before)
     elif case=='disabled':self.assertEqual(report['border']['status'],'DISABLED_PRESERVED');self.assertFalse(any(x[0]=='bash' for x in calls));self.assertFalse((t.hypr/'UserScripts/RainbowBorders.sh').exists())
     else:self.assertEqual(report['border']['status'],'ONE_SHOT_FAILED' if case=='probe-failure' else 'ONE_SHOT_IPC_VERIFIED_VISUAL_PENDING')
    finally:t.doCleanups()
  finally:C.tearDownClass()
 def test_bounded_probe_kills_owned_timeout_group_and_qt_capture_is_selective(self):
  artifact=self.base/'probe-library.py';builder.build(self.ref,artifact);ns=runpy.run_path(str(artifact),run_name='fixture_library')
  code='import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(20)"]); time.sleep(20)'
  result=ns['bounded_probe']([sys.executable,'-c',code],timeout=0.2);self.assertTrue(result['timed_out']);self.assertNotEqual(result['exit'],0)
  qt=self.home/'.config/qt5ct/qt5ct.conf';qt.parent.mkdir(exist_ok=True,parents=True);qt.write_text('[Appearance]\nstyle=kvantum\nicon_theme=Colorful-Dark\n[FileDialog]\nrecent_files=PRIVATE_HISTORY_SENTINEL\n')
  prefs=ns['qt_preferences'](self.home);self.assertEqual(prefs['qt5ct/qt5ct.conf']['preferences']['Appearance']['style'],'kvantum');self.assertNotIn('PRIVATE_HISTORY_SENTINEL',json.dumps(prefs))
if __name__=='__main__':unittest.main(verbosity=2)
