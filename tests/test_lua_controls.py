"""Real Lua compilation plus isolated CLI/profile/IPC recovery tests."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

HYPR = r'''#!/usr/bin/env python3
import json,os,subprocess,sys
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(['hyprctl',*a])+'\n')
if a[:2]==['-j','getoption']:
 if os.environ.get('BAD_OPTION'):print('{"error":"missing option"}')
 elif os.environ.get('DOT_UNSUPPORTED') and '.' in a[-1]:print('not an option')
 else:print(json.dumps({'int':int(os.environ.get('PASSES','2'))}))
elif a[0]=='eval':
 if os.environ.get('EVAL_FAIL'):print('Lua error: rejected')
 else:
  source=h/'evaluation.lua'
  source.write_text('hl={config=function(v) local f=assert(io.open(os.getenv("HOME").."/effect","w")); f:write(v.decoration.blur.size,",",v.decoration.blur.passes); f:close() end}\n'+a[1]+'\n')
  p=subprocess.run([os.environ['REAL_LUA'],str(source)],capture_output=True,text=True)
  print('ok' if p.returncode==0 else 'Lua error: '+p.stderr.strip())
elif a[0]=='reload':
 p=h/'reloads';n=int(p.read_text())+1 if p.exists() else 1;p.write_text(str(n))
 if os.environ.get('EXTERNAL_EDIT') and n==1:(h/'.config/hypr/UserConfigs/UserAnimations.lua').write_text('later personal edit\n')
 if os.environ.get('BLOCK_RELOAD') and n==1:
  import time
  (h/'signal-ready').write_text(str(os.getpid()));time.sleep(30)
 print('Lua error: reload failed' if os.environ.get('RELOAD_FAIL_ONCE') and n==1 else 'ok')
elif a[0]=='configerrors':
 n=int((h/'reloads').read_text()) if (h/'reloads').exists() else 0
 print('profile semantic error' if os.environ.get('CONFIG_FAIL_ONCE') and n==1 else '')
else:print('ok')
'''
ROFI = r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);items=sys.stdin.read()
with (h/'calls').open('a') as f:f.write(json.dumps(['rofi',*sys.argv[1:]])+'\n')
(h/'menu-input').write_text(items)
if os.environ.get('CANCEL'):sys.exit(1)
if os.environ.get('ROFI_ERROR'):print('bad theme',file=sys.stderr);sys.exit(1)
message=sys.argv[sys.argv.index('-mesg')+1]
print(os.environ.get('CONFIRM','Keep') if message.startswith('Keep') else os.environ.get('CHOICE','02 small'))
'''


class Controls(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="Lua controls user's ");self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's café";self.root=self.home/'.config/hypr';self.scripts=self.root/'scripts';self.scripts.mkdir(parents=True)
        for n in ['LuaControls.py','Animations.sh','MonitorProfiles.sh','ChangeBlur.sh']:
            shutil.copy2(ROOT/'config/hypr/scripts'/n,self.scripts/n)
        for n in ['UserConfigs','animations','Monitor_Profiles']:(self.root/n).mkdir()
        self.original=b'-- original personal profile\nreturn true\n'
        self.target=self.root/'UserConfigs/UserAnimations.lua';self.target.write_bytes(self.original);self.target.chmod(0o640)
        (self.root/'monitors.lua').write_bytes(self.original)
        self.selected=b'error("profile body must not execute during validation")\nreturn true\n'
        for d in ['animations','Monitor_Profiles']:
            (self.root/d/'02 small.lua').write_bytes(self.selected)
            (self.root/d/"10 user's.lua").write_text('return true\n')
        rofi=self.home/'.config/rofi';rofi.mkdir()
        for n in ['config-Animations.rasi','config-Monitors.rasi']:(rofi/n).write_text('configuration {}\n')
        self.bin=self.home/'bin';self.bin.mkdir()
        for name,raw in [('hyprctl',HYPR),('rofi',ROFI),('notify-send','#!/bin/sh\nexit "${NOTIFY_FAIL:-0}"\n')]:
            p=self.bin/name;p.write_text(raw);p.chmod(0o755)
        lua=next((shutil.which(n) for n in ['lua','lua5.4','texlua'] if shutil.which(n)),None)
        self.assertIsNotNone(lua,'Real Lua interpreter required')
        self.env=dict(os.environ,HOME=str(self.home),XDG_STATE_HOME=str(self.home/'.local/state'),PATH=str(self.bin)+':/usr/bin:/bin',REAL_LUA=lua)
        spec=importlib.util.spec_from_file_location('controls',self.scripts/'LuaControls.py');self.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.module)

    def invoke(self,action,**env):
        names={'animations':'Animations.sh','monitors':'MonitorProfiles.sh','blur':'ChangeBlur.sh'}
        argv=['bash',str(self.scripts/names[action])] if action in names else [sys.executable,'-B',str(self.scripts/'LuaControls.py'),action]
        return subprocess.run(argv,env={**self.env,**env},capture_output=True,text=True,timeout=25)

    def calls(self):
        p=self.home/'calls';return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def journals(self):
        return list((self.home/'.local/state').glob('hypr-lua-controls/*/profile-*/journal.json'))

    def test_blur_real_lua_payload_and_colon_fallback(self):
        for passes,expected in [('2','2,1'),('1','5,2')]:
            r=self.invoke('blur',PASSES=passes,DOT_UNSUPPORTED='1');self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual((self.home/'effect').read_text(),expected)
        self.assertTrue(any(a[:2]==['hyprctl','eval'] for a in self.calls()))
        self.assertFalse(any('dispatch' in a for a in self.calls()))

    def test_invalid_read_or_zero_exit_lua_error_cannot_notify_success(self):
        for env in [{'BAD_OPTION':'1'},{'EVAL_FAIL':'1'}]:
            r=self.invoke('blur',**env);self.assertEqual(r.returncode,1);self.assertFalse((self.home/'effect').exists())

    def test_cancel_and_rofi_failure_do_not_refresh_or_replace(self):
        for env,code in [({'CANCEL':'1'},0),({'ROFI_ERROR':'1'},1),({'CHOICE':'../../escape'},1)]:
            r=self.invoke('animations',**env);self.assertEqual(r.returncode,code,r.stderr)
            self.assertEqual(self.target.read_bytes(),self.original)
        self.assertFalse(any(a==['hyprctl','reload'] for a in self.calls()))
        self.assertFalse(self.journals())

    def test_animation_apply_preserves_mode_and_private_backup_and_repeat(self):
        r=self.invoke('animations',NOTIFY_FAIL='9');self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(self.target.read_bytes(),self.selected);self.assertEqual(self.target.stat().st_mode&0o777,0o640)
        j=self.journals()[0];self.assertEqual(json.loads(j.read_text())['phase'],'ACCEPTED');self.assertEqual((j.parent/'before.lua').read_bytes(),self.original)
        self.assertEqual(self.invoke('animations').returncode,0)
        self.assertEqual(self.target.read_bytes(),self.selected)
        self.assertFalse((self.home/'effect').exists()) # loadfile compiled the body; never called it
        self.assertFalse(any(any('Refresh' in v for v in a) for a in self.calls()))

    def test_actual_lua_syntax_failure_preserves_target(self):
        (self.root/'animations/02 small.lua').write_text('this is not valid Lua !!!\n')
        r=self.invoke('animations');self.assertEqual(r.returncode,1);self.assertEqual(self.target.read_bytes(),self.original)
        self.assertFalse((self.home/'reloads').exists())

    def test_reload_failure_and_semantic_errors_restore_exact_file(self):
        for env in [{'RELOAD_FAIL_ONCE':'1'},{'CONFIG_FAIL_ONCE':'1'}]:
            (self.home/'reloads').unlink(missing_ok=True)
            r=self.invoke('animations',**env);self.assertEqual(r.returncode,1,r.stderr)
            self.assertEqual(self.target.read_bytes(),self.original)
            self.assertEqual(self.target.stat().st_mode&0o777,0o640)
            self.assertEqual(json.loads(max(self.journals(),key=lambda p:p.stat().st_mtime_ns).read_text())['phase'],'RESTORED')

    def test_later_edit_is_preserved_and_recovery_remains_explicit(self):
        r=self.invoke('animations',EXTERNAL_EDIT='1',CONFIG_FAIL_ONCE='1');self.assertEqual(r.returncode,1)
        self.assertEqual(self.target.read_text(),'later personal edit\n')
        self.assertEqual(json.loads(self.journals()[0].read_text())['phase'],'RECOVERY_REQUIRED')
        self.assertIn('later profile edit preserved',r.stderr.lower())

    def test_monitor_keep_and_revert_preserve_profile_data(self):
        target=self.root/'monitors.lua'
        r=self.invoke('monitors',CONFIRM='Revert');self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(target.read_bytes(),self.original)
        self.assertEqual(json.loads(self.journals()[0].read_text())['phase'],'RESTORED')
        r=self.invoke('monitors',CONFIRM='Keep');self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(target.read_bytes(),self.selected)
        self.assertEqual((self.root/'Monitor_Profiles/02 small.lua').read_bytes(),self.selected)

    def test_monitor_confirmation_timeout_reverts(self):
        m=self.module
        state=self.home/'test-state';state.mkdir()
        with mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(m,'menu',side_effect=['02 small',subprocess.TimeoutExpired(['rofi'],15)]):
            result=m.profile('monitors',state)
        self.assertEqual(result['status'],'RESTORED');self.assertEqual((self.root/'monitors.lua').read_bytes(),self.original)

    def test_source_symlink_supported_destination_symlink_preserved(self):
        outside=self.home/'linked profile.lua';outside.write_bytes(self.selected)
        p=self.root/'animations/02 small.lua';p.unlink();p.symlink_to(outside)
        self.assertEqual(self.invoke('animations').returncode,0)
        self.target.unlink();self.target.symlink_to(outside)
        r=self.invoke('animations');self.assertEqual(r.returncode,1);self.assertTrue(self.target.is_symlink());self.assertEqual(outside.read_bytes(),self.selected)

    def test_doctor_never_executes_profile_or_recovers_unconfirmed_layout(self):
        m=self.module
        with mock.patch.dict(os.environ,self.env,clear=True):
            state=m.state_directory()
            folder=state/'profile-interrupted';folder.mkdir()
            target=self.root/'monitors.lua';before=m.identity(target);target.write_bytes(self.selected)
            journal={'kind':'monitors','root':str(m.ROOT),'uid':os.getuid(),'before':before,'after':m.identity(target),'phase':'WAITING_CONFIRMATION'}
            m.atomic(folder/'before.lua',self.original,0o600);m.save(folder/'journal.json',journal)
        r=self.invoke('doctor');self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(target.read_bytes(),self.selected);self.assertFalse((self.home/'reloads').exists())
        r=self.invoke('blur');self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(target.read_bytes(),self.original);self.assertEqual(json.loads((folder/'journal.json').read_text())['phase'],'RESTORED')

    def test_shared_lock_refuses_concurrent_control(self):
        m=self.module
        with mock.patch.dict(os.environ,self.env,clear=True):state=m.state_directory()
        import fcntl
        with (state/'controls.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            r=self.invoke('blur')
        self.assertEqual(r.returncode,1);self.assertFalse((self.home/'effect').exists())

    def test_owned_command_timeout_is_bounded(self):
        started=time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):self.module.run([sys.executable,'-c','import time; time.sleep(30)'],timeout=.05)
        self.assertLess(time.monotonic()-started,4)

    def test_missing_dedicated_theme_uses_existing_rofi_default(self):
        (self.home/'.config/rofi/config-Animations.rasi').unlink()
        r=self.invoke('animations');self.assertEqual(r.returncode,0,r.stderr)
        self.assertFalse(any('-config' in args for args in self.calls() if args[0]=='rofi'))

    def test_absent_target_is_created_and_failed_activation_restores_absence(self):
        self.target.unlink()
        r=self.invoke('animations',CONFIG_FAIL_ONCE='1');self.assertEqual(r.returncode,1)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.invoke('animations').returncode,0)
        self.assertEqual(self.target.read_bytes(),self.selected)

    def test_prepublication_external_edit_is_not_rolled_back_or_left_blocking(self):
        m=self.module;state=self.home/'test-state';state.mkdir();original_save=m.save
        def inject(path,data):
            original_save(path,data)
            if data.get('phase')=='PREPARED':self.target.write_text('new user edit\n')
        with mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(m,'menu',return_value='02 small'),mock.patch.object(m,'save',side_effect=inject):
            with self.assertRaises(m.ControlError):m.profile('animations',state)
        self.assertEqual(self.target.read_text(),'new user edit\n')
        self.assertFalse((self.home/'reloads').exists())
        journal=next(state.glob('profile-*/journal.json'))
        self.assertEqual(json.loads(journal.read_text())['phase'],'UNCHANGED_CONFLICT')
        m.recover_interrupted(state)
        self.assertEqual(self.target.read_text(),'new user edit\n')

    def test_sigterm_during_activation_restores_file_and_drains_owned_command(self):
        import signal
        child=subprocess.Popen(['bash',str(self.scripts/'Animations.sh')],env={**self.env,'BLOCK_RELOAD':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            deadline=time.monotonic()+5
            while not (self.home/'signal-ready').exists() and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue((self.home/'signal-ready').exists())
            child.send_signal(signal.SIGTERM)
            stdout,stderr=child.communicate(timeout=5)
            self.assertEqual(child.returncode,1,stdout+stderr)
            self.assertEqual(self.target.read_bytes(),self.original)
            self.assertEqual(json.loads(self.journals()[0].read_text())['phase'],'RESTORED')
        finally:
            if child.poll() is None:child.kill();child.communicate()
            marker=self.home/'signal-ready'
            if marker.exists():
                pid=int(marker.read_text())
                cmdline=Path('/proc')/str(pid)/'cmdline'
                if cmdline.exists() and str(self.bin).encode() in cmdline.read_bytes():
                    with contextlib.suppress(ProcessLookupError):os.killpg(pid,signal.SIGKILL)

    def test_monitor_readme_is_not_a_selectable_profile(self):
        (self.root/'Monitor_Profiles/README.lua').write_text('return true\n')
        r=self.invoke('monitors',CANCEL='1');self.assertEqual(r.returncode,0,r.stderr)
        self.assertNotIn('README',(self.home/'menu-input').read_text())
        self.assertIn('02 small',(self.home/'menu-input').read_text())

    def test_existing_notification_icon_is_retained(self):
        icon=self.home/'.config/swaync/images/note.png';icon.parent.mkdir(parents=True);icon.write_bytes(b'icon fixture')
        tool=self.bin/'notify-send'
        tool.write_text('#!/usr/bin/env python3\nimport json,os,sys\nfrom pathlib import Path\n(Path(os.environ["HOME"])/"notification").write_text(json.dumps(sys.argv[1:]))\n')
        r=self.invoke('blur');self.assertEqual(r.returncode,0,r.stderr)
        args=json.loads((self.home/'notification').read_text());self.assertIn('-i',args)
        self.assertEqual(args[args.index('-i')+1],str(icon))

    def test_help_works_through_existing_entrypoint(self):
        r=subprocess.run(['bash',str(self.scripts/'Animations.sh'),'--help'],env=self.env,capture_output=True,text=True,timeout=5)
        self.assertEqual(r.returncode,0);self.assertIn('Common commands',r.stdout);self.assertFalse(self.calls())

if __name__=='__main__':unittest.main(verbosity=2)
