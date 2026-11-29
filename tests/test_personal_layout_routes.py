"""Execute captured/repaired callbacks in real Lua with a strict inert API adapter."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_personal_layout_update as builder
HARNESS=r'''
local filename,layout,key=arg[1],arg[2],arg[3]
local bindings={}
if arg[4]=='defaults' then bindings['SUPER + J']={kind='old'};bindings['SUPER + K']={kind='old'} end
local function dispatcher(kind,value) return {kind=kind,value=value} end
local generic=setmetatable({}, {__index=function(_,name) return function(value) return dispatcher(name,value) end end})
hl={dsp=generic,notification={create=function()end}}
hl.dsp.exec_cmd=function(value) return dispatcher('exec',value) end
hl.dsp.layout=function(value) assert(type(value)=='string');return dispatcher('layout',value) end
hl.dsp.window={cycle_next=function(value)
    assert(type(value)=='table' and type(value.next)=='boolean','cycle_next requires the actual next field')
    assert(value.prev==nil,'unsupported prev field')
    return dispatcher('cycle',value.next)
end}
hl.get_config=function(name) assert(name=='general.layout');return layout end
hl.bind=function(chord,action,options) assert(not bindings[chord],'duplicate personal chord');bindings[chord]=action end
hl.unbind=function(chord) assert(chord=='SUPER + J' or chord=='SUPER + K','unexpected unbind');bindings[chord]=nil end
hl.config=function(_) error('Unexpected config mutation for a cycling/ratio action') end
hl.dispatch=function(action)
    assert(type(action)=='table' and action.kind~='exec','Legacy shell fallback must not execute')
    print(action.kind..'\t'..tostring(action.value))
end
assert(loadfile(filename))()
if key=='COUNT' then local n=0;for _ in pairs(bindings) do n=n+1 end;print(n);return end
local selected=assert(bindings[key],key)
if type(selected)=='function' then selected() else hl.dispatch(selected) end
'''


class Routes(unittest.TestCase):
    def setUp(self):
        self.lua = shutil.which('lua5.4') or shutil.which('lua') or shutil.which('texlua')
        self.assertIsNotNone(self.lua, 'Real Lua interpreter required')
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.harness=self.root/'trace.lua';self.harness.write_text(HARNESS)
        self.before=(ROOT/builder.FIX/'UserKeybinds.lua').read_bytes();self.after=builder.translate(self.before)
        self.candidate=self.root/'UserKeybinds.lua';self.candidate.write_bytes(self.after)
    def call(self,path,layout,key,*args):
        return subprocess.run([self.lua,str(self.harness),str(path),layout,key,*args],capture_output=True,text=True,timeout=5,env={**os.environ,'HOME':str(self.root)})
    def test_both_directions_master_and_dwindle_use_the_exact_provider_fields(self):
        for path in [self.candidate,ROOT/'config/hypr/UserConfigs/UserKeybinds.lua']:
            for layout,key,want in [('master','SUPER + J','layout\tcyclenext'),('master','SUPER + K','layout\tcycleprev'),('dwindle','SUPER + J','cycle\ttrue'),('dwindle','SUPER + K','cycle\tfalse')]:
                p=self.call(path,layout,key);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(p.stdout.strip(),want)
    def test_remove_master_and_layout_ratio_steps_are_preserved(self):
        for layout,key,want in [('master','SUPER + SHIFT + I','layout\tremovemaster'),('master','SUPER + M','layout\tmfact +0.3'),('dwindle','SUPER + M','layout\tsplitratio +0.3')]:
            p=self.call(self.candidate,layout,key);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(p.stdout.strip(),want)
        p=self.call(self.candidate,'unsupported-layout','SUPER + M');self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertFalse(p.stdout.strip())
    def test_all_personal_chords_and_launcher_bytes_remain_present(self):
        self.assertEqual(self.before.split(b'-- J/K Global Window Cycling')[0],self.after.split(b'-- J/K Global Window Cycling')[0])
        before=self.root/'before.lua';before.write_bytes(self.before)
        a=self.call(before,'master','COUNT');b=self.call(self.candidate,'master','COUNT');self.assertEqual(a.returncode,0,a.stdout+a.stderr);self.assertEqual(b.returncode,0,b.stdout+b.stderr);self.assertEqual(a.stdout,b.stdout);self.assertGreater(int(a.stdout),20)
        self.assertEqual(self.before.count(b'hl.bind('),self.after.count(b'hl.bind('))
    def test_original_native_legacy_callbacks_fail_the_same_execution_oracle(self):
        before=self.root/'before.lua';before.write_bytes(self.before)
        for layout,key in [('master','SUPER + J'),('dwindle','SUPER + K'),('master','SUPER + SHIFT + I'),('master','SUPER + M'),('dwindle','SUPER + M')]:
            p=self.call(before,layout,key);self.assertNotEqual(p.returncode,0);self.assertIn('Legacy shell fallback',p.stdout+p.stderr)
    def test_unknown_edit_cannot_be_silently_translated(self):
        with self.assertRaises(ValueError):builder.translate(self.before.replace(b'hyprctl dispatch layoutmsg mfact +0.3',b'hyprctl dispatch layoutmsg mfact +0.5'))
    def test_personal_cycling_replaces_both_defaults_without_duplicate_actions(self):
        for path in [self.candidate,ROOT/'config/hypr/UserConfigs/UserKeybinds.lua']:
            for key,want in [('SUPER + J','cycle\ttrue'),('SUPER + K','cycle\tfalse')]:
                p=self.call(path,'dwindle',key,'defaults');self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(p.stdout.strip(),want)


if __name__=='__main__':unittest.main(verbosity=2)
