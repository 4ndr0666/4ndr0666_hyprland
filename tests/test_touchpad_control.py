"""Real Lua controller and Bash→fake IPC→real Lua integration; no live input."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(os.environ.get('TOUCHPAD_HELPER',str(ROOT/'config/hypr/scripts/TouchPad.sh')))
PROFILE=ROOT/'config/hypr/UserConfigs/Laptops.lua'
MODULE=ROOT/'config/hypr/configs/TouchpadControl.lua'
BASH=shutil.which('bash')
HARNESS=r'''
local bindings={}
local name=(os.getenv('FIXTURE_NAME') or 'fixture-pad'):gsub(' ','-')
local devices={{name=name,type='pointer'}}
if os.getenv('DEVICE_KIND')=='missing' then devices={}
elseif os.getenv('DEVICE_KIND')=='keyboard' then devices[1].type='keyboard'
elseif os.getenv('DEVICE_KIND')=='duplicate' then devices[2]={name=name,type='pointer'} end
local fail=false
hl={dsp={exec_cmd=function(value)return value end}}
hl.bind=function(key,action) bindings[key]=action end
hl.get_devices=function()return devices end
hl.device=function(row)
 assert(type(row.name)=='string' and type(row.enabled)=='boolean')
 if fail then fail=false;error('injected setter failure') end
 local stream=assert(io.open(os.getenv('FIXTURE_CALLS'),'a'));stream:write(row.name..'\t'..tostring(row.enabled)..'\n');stream:close()
end
assert(loadfile(arg[1]))()
local provider
if arg[3]=='scenario' then provider=assert(loadfile(os.getenv('FIXTURE_ROOT')..'/.config/hypr/configs/TouchpadControl.lua'))() end
local profile_file=assert(io.open(arg[1],'rb'));local profile_text=profile_file:read('*a');profile_file:close()
local function reset_controller()
 local raw=provider.register()
 _G.__4ndr0666_touchpad_control_v1=function(action,override) return raw(action,override,profile_text) end
end
if arg[3]=='scenario' then
 reset_controller()
 local f=assert(loadfile(arg[2],'t',setmetatable({fail_next=function()fail=true end,forget_api=function()hl.get_devices=nil end,reset_controller=reset_controller,provider=provider},{__index=_G})))
 f()
else
 local f=assert(loadfile(arg[2]));local ok,msg=pcall(f)
 if ok then print('ok') else print('error: '..tostring(msg)) end
end
'''
PROVIDER=r'''#!/usr/bin/python3
import json,os,subprocess,sys,time
from pathlib import Path
h=Path(os.environ['FIXTURE_ROOT']);a=sys.argv[1:]
assert a[:3]==['-i','fixture_123_4','eval'],a
with (h/'ipc.jsonl').open('a') as f:f.write(json.dumps(a)+'\n')
if os.environ.get('TRANSPORT_FAIL'):print('transport failed');sys.exit(7)
if os.environ.get('STALL'):time.sleep(20)
if os.environ.get('BAD_ACK'):print('error: rejected with exit0');sys.exit(0)
(h/'eval.lua').write_text(a[3])
p=subprocess.run([os.environ['FIXTURE_LUA'],str(h/'harness.lua'),str(h/'Laptops.lua'),str(h/'eval.lua')],capture_output=True,text=True,timeout=3)
print(p.stdout,end='');print(p.stderr,file=sys.stderr,end='');sys.exit(p.returncode)
'''


class Touchpad(unittest.TestCase):
    def setUp(self):
        self.lua = shutil.which('lua5.4') or shutil.which('lua') or shutil.which('texlua')
        self.assertIsNotNone(self.lua, 'Real Lua interpreter required')
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.bin=self.root/'bin';self.bin.mkdir()
        (self.root/'harness.lua').write_text(HARNESS)
        raw=PROFILE.read_text();assert raw.count('local Touchpad_Device = ""')==1
        profile=raw.replace('local Touchpad_Device = ""','local Touchpad_Device = os.getenv("CONFIGURED_DEVICE") or ""')
        (self.root/'Laptops.lua').write_text(profile)
        target=self.root/'.config/hypr/UserConfigs/Laptops.lua';target.parent.mkdir(parents=True);target.write_text(profile)
        target=self.root/'.config/hypr/configs/TouchpadControl.lua';target.parent.mkdir(parents=True);target.write_bytes(MODULE.read_bytes())
        self.calls=self.root/'requests';self.env={**os.environ,'HOME':str(self.root),'FIXTURE_ROOT':str(self.root),'FIXTURE_LUA':self.lua,'FIXTURE_CALLS':str(self.calls),'FIXTURE_NAME':'fixture-pad','CONFIGURED_DEVICE':'fixture-pad','HYPRLAND_INSTANCE_SIGNATURE':'fixture_123_4','PATH':str(self.bin)+':/usr/bin:/bin','TOUCHPAD_DEVICE':'','TOUCHPAD_KEYWORD':''}
        p=self.bin/'hyprctl';p.write_text(PROVIDER);p.chmod(0o755)
        p=self.bin/'notify-send';p.write_text('#!/bin/sh\nexit 9\n');p.chmod(0o755)
    def invoke(self,*args,**env):
        return subprocess.run([BASH,str(SCRIPT),*args],env={**self.env,**env},capture_output=True,text=True,timeout=9)
    def scenario(self,code,**env):
        p=self.root/'scenario.lua';p.write_text(code)
        return subprocess.run([self.lua,str(self.root/'harness.lua'),str(self.root/'Laptops.lua'),str(p),'scenario'],env={**self.env,**env},capture_output=True,text=True,timeout=5)
    def requested(self):return self.calls.read_text().splitlines() if self.calls.exists() else []
    def test_shared_controller_toggle_enable_disable_and_no_file_marker(self):
        p=self.scenario('local c=_G.__4ndr0666_touchpad_control_v1; assert(c("toggle")==false); assert(c("toggle")==true); assert(c("disable")==false); assert(c("disable")==false); assert(c("enable")==true)')
        self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual([v.split('\t')[1] for v in self.requested()],['true','false','true','false','false','true']);self.assertFalse((self.root/'touchpad.status').exists())
    def test_setter_failure_does_not_advance_requested_state(self):
        p=self.scenario('fail_next();local ok=pcall(_G.__4ndr0666_touchpad_control_v1,"toggle"); assert(not ok);assert(_G.__4ndr0666_touchpad_control_v1("toggle")==false)')
        self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','false'])
    def test_reload_recreates_default_and_controller_together(self):
        p=self.scenario('assert(_G.__4ndr0666_touchpad_control_v1("toggle")==false); assert(loadfile(arg[1]))(); reset_controller(); assert(_G.__4ndr0666_touchpad_control_v1("toggle")==false)')
        self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','false','true','false'])
    def test_unknown_missing_duplicate_or_nonpointer_target_never_toggles(self):
        for kind in ['missing','duplicate','keyboard']:
            self.calls.unlink(missing_ok=True);p=self.scenario('local ok=pcall(_G.__4ndr0666_touchpad_control_v1,"toggle");assert(not ok)',DEVICE_KIND=kind)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual([r.split('\t')[1] for r in self.requested()],['true'])
        self.calls.unlink();p=self.scenario('forget_api();local ok=pcall(_G.__4ndr0666_touchpad_control_v1,"toggle");assert(not ok)');self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(len(self.requested()),1)
    def test_unconfigured_default_does_not_select_a_mouse_or_change_input(self):
        p=self.invoke(CONFIGURED_DEVICE='');self.assertEqual(p.returncode,1,p.stderr);self.assertIn('not configured',p.stderr);self.assertFalse(self.requested())
    def test_bash_client_uses_eval_and_waits_for_actual_acknowledgement(self):
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout),dict(status='REQUEST_ACCEPTED',action='toggle'));self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','false'])
        rows=[json.loads(s) for s in (self.root/'ipc.jsonl').read_text().splitlines()];self.assertEqual(rows[0][:3],['-i','fixture_123_4','eval']);self.assertNotIn('dispatch',rows[0]);self.assertFalse((self.root/'touchpad.status').exists())
    def test_legacy_explicit_target_and_lua_encoding_are_safe(self):
        name='pad"\\unicode-ä;os.execute("false")'
        p=self.invoke('--disable',TOUCHPAD_DEVICE=name,CONFIGURED_DEVICE='',FIXTURE_NAME=name);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.requested(),[name+'\tfalse'])
        self.calls.unlink();p=self.invoke('--enable',TOUCHPAD_KEYWORD='device:fixture:00-pad:enabled',FIXTURE_NAME='fixture:00-pad',CONFIGURED_DEVICE='');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.requested(),['fixture:00-pad\ttrue'])
    def test_conflicting_or_malformed_overrides_do_not_contact_provider(self):
        for env in [dict(TOUCHPAD_DEVICE='a',TOUCHPAD_KEYWORD='device:b:enabled'),dict(TOUCHPAD_KEYWORD='input:enabled'),dict(TOUCHPAD_DEVICE='bad\nname')]:
            p=self.invoke(**env);self.assertEqual(p.returncode,1);self.assertFalse((self.root/'ipc.jsonl').exists());self.assertFalse(self.requested())
    def test_no_instance_help_and_invalid_args_are_nonmutating(self):
        p=self.invoke(HYPRLAND_INSTANCE_SIGNATURE='');self.assertEqual(p.returncode,1);self.assertFalse((self.root/'ipc.jsonl').exists())
        for args,status in [(('--help',),0),(('--nonsense',),2),(('--enable','extra'),2)]:
            p=self.invoke(*args);self.assertEqual(p.returncode,status,p.stderr);self.assertIn('Usage:',p.stdout+p.stderr);self.assertFalse((self.root/'ipc.jsonl').exists())
    def test_provider_exit_and_zero_exit_error_reply_remain_failures(self):
        p=self.invoke(TRANSPORT_FAIL='1');self.assertEqual(p.returncode,7,p.stderr);self.assertFalse(self.requested())
        p=self.invoke(BAD_ACK='1');self.assertEqual(p.returncode,1,p.stderr);self.assertFalse(self.requested())
    def test_deadline_is_bounded_and_no_success_is_reported(self):
        p=self.invoke(STALL='1');self.assertEqual(p.returncode,124,p.stderr);self.assertIn('timed out',p.stderr);self.assertNotIn('REQUEST_ACCEPTED',p.stdout);self.assertFalse(self.requested())
    def test_profile_projection_uses_real_lua_and_never_replays_effects(self):
        code = r'''local text = '--[[ hl.device({name="wrong",enabled=true}) ]]\n' ..
        'local name="fixture" .. "-pad"; hl.exec_cmd("must-not-run"); hl.env("X","Y"); hl.device({name=name,enabled=false}); return true'
        local name, initial=provider.configured(text);assert(name=='fixture-pad' and initial==false)
        local control=provider.register();assert(control('toggle',nil,text)==true)'''
        p=self.scenario(code);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','true'])
    def test_ambiguous_profile_requires_explicit_target_and_rejects_os_execution(self):
        code=r'''local text='hl.device({name="fixture-pad",enabled=true});hl.device({name="other",enabled=true})'
        local c=provider.register();assert(not pcall(c,'toggle',nil,text));assert(c('disable','fixture-pad',text)==false)
        assert(not pcall(provider.configured,'os.execute("must-not-run")'))'''
        p=self.scenario(code);self.assertEqual(p.returncode,0,p.stdout+p.stderr)
        self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','false'])
    def test_helper_rejects_missing_module_before_any_input_request(self):
        (self.root/'.config/hypr/configs/TouchpadControl.lua').unlink()
        p=self.invoke(CONFIGURED_DEVICE='');self.assertEqual(p.returncode,1,p.stderr);self.assertFalse(self.requested())
    def test_personal_profile_symlink_is_read_without_changing_it(self):
        profile=self.root/'.config/hypr/UserConfigs/Laptops.lua';raw=profile.read_bytes();profile.unlink()
        target=self.root/'personal.lua';target.write_bytes(raw);profile.symlink_to(target)
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(profile.is_symlink());self.assertEqual(target.read_bytes(),raw)
    def test_oversized_or_fifo_profile_cannot_trigger_a_request(self):
        profile=self.root/'.config/hypr/UserConfigs/Laptops.lua';profile.write_bytes(b'x'*16385)
        p=self.invoke(CONFIGURED_DEVICE='');self.assertEqual(p.returncode,1,p.stderr);self.assertFalse(self.requested())
        profile.unlink();os.mkfifo(profile);p=self.invoke(CONFIGURED_DEVICE='');self.assertEqual(p.returncode,1,p.stderr);self.assertFalse(self.requested())
    def test_explicit_override_remains_usable_without_a_profile(self):
        (self.root/'.config/hypr/UserConfigs/Laptops.lua').unlink()
        p=self.invoke('--disable',CONFIGURED_DEVICE='',TOUCHPAD_DEVICE='fixture-pad')
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.requested(),['fixture-pad\tfalse'])
    def test_missing_ipc_provider_retains_exit127(self):
        (self.bin/'hyprctl').unlink();(self.bin/'python3').symlink_to('/usr/bin/python3')
        p=self.invoke(PATH=str(self.bin));self.assertEqual(p.returncode,127,p.stderr);self.assertFalse(self.requested())
    def test_old_runtime_marker_is_preserved_and_not_treated_as_device_state(self):
        runtime=self.root/'runtime';runtime.mkdir();marker=runtime/'touchpad.status';marker.write_text('false\n')
        p=self.invoke(XDG_RUNTIME_DIR=str(runtime));self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(marker.read_text(),'false\n');self.assertEqual([r.split('\t')[1] for r in self.requested()],['true','false'])


if __name__=='__main__':unittest.main(verbosity=2)
