"""Real Lua and standalone receiver tests for the authorized workspace policy."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures/workspace-pinning'
spec=importlib.util.spec_from_file_location('workspace_builder',ROOT/'scripts/build_workspace_unpin_update.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
sha=lambda b:hashlib.sha256(b).hexdigest()

class WorkspacePolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory(prefix='workspace-builder-')
        cls.script=Path(cls.shared.name)/'update.py'
        cls.ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip()
        cls.meta=builder.build(cls.ref,cls.script)
    @classmethod
    def tearDownClass(cls):cls.shared.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='workspace policy ');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/'home with spaces';self.hypr=self.home/'.config/hypr';(self.hypr/'UserConfigs').mkdir(parents=True)
        self.ns=runpy.run_path(str(self.script),run_name='workspace_fixture')
        self.ws=self.ns['WORKSPACE'];self.hostname='theworkpc'
        for source,target in [('desktop-workspaces.lua','workspaces.lua'),('desktop-user-workspaces.lua','UserConfigs/WorkSpaceRules.lua'),('desktop-hyprland.lua','hyprland.lua')]:
            p=self.hypr/target;p.write_bytes((FIX/source).read_bytes());p.chmod(0o640)
        (self.hypr/'monitors.lua').write_text('display geometry sentinel\n')
        (self.hypr/'UserConfigs/UserKeybinds.lua').write_text('working launcher sentinel\n')
        self.original=self.inventory()
    def inventory(self):
        return {str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.home.rglob('*') if p.is_file() and not p.is_relative_to(self.home/'.local/state')}
    def invoke(self,*args):
        out=io.StringIO();err=io.StringIO()
        with mock.patch.object(socket,'gethostname',return_value=self.hostname),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,{'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state')}),mock.patch.object(sys,'argv',[str(self.script),*args]),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            rc=self.ns['main'](self.ws['config'],lambda c,h:self.ns['select_workspace_config'](self.ws['metadata'],c,h,self.ns['identity'],self.ns['parents']))
        return rc,out.getvalue(),err.getvalue()
    def lua_calls(self,paths):
        lua=shutil.which('texlua') or shutil.which('lua') or shutil.which('lua5.4');self.assertTrue(lua,'real Lua VM required')
        harness=Path(self.temp.name)/'calls.lua'
        harness.write_text('hl={workspace_rule=function(r) print(tostring(r.workspace).."|"..tostring(r.monitor).."|"..tostring(r.gaps_in).."|"..tostring(r.gaps_out).."|"..tostring(r.default)) end}\nfor _,p in ipairs(arg) do dofile(p) end\n')
        p=subprocess.run([lua,str(harness),*[str(x) for x in paths]],capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr);return [r.split('|') for r in p.stdout.splitlines()]
    def test_actual_lua_removes_twenty_placements_preserves_spacing(self):
        files=[self.hypr/'workspaces.lua',self.hypr/'UserConfigs/WorkSpaceRules.lua']
        before=self.lua_calls(files);self.assertEqual(sum(r[1]!='nil' for r in before),20)
        rc,out,err=self.invoke();self.assertEqual(rc,0,err)
        after=self.lua_calls(files);self.assertEqual(len(after),2);self.assertTrue(all(r[1]=='nil' and r[4]=='nil' for r in after))
        self.assertEqual([r for r in before if r[0]=='special:scratchpad'],after)
        gaps={}
        for row in after:
            if row[2]!='nil':gaps['in']=int(row[2])
            if row[3]!='nil':gaps['out']=int(row[3])
        self.assertEqual(gaps,{'in':10,'out':90})
    def test_only_workspace_files_change_geometry_and_keys_remain(self):
        rc,out,err=self.invoke();self.assertEqual(rc,0,err)
        changed={name for name,old in self.original.items() if self.inventory()[name]!=old}
        self.assertEqual(changed,{'.config/hypr/workspaces.lua','.config/hypr/UserConfigs/WorkSpaceRules.lua'})
        self.assertNotIn('inside_hyprland_check_command',json.loads(out))
    def test_repeat_is_noop_without_extra_backups(self):
        self.assertEqual(self.invoke()[0],0);before=self.inventory();state=self.home/'.local/state/gup-r7/user-tool-update';count=len(list(state.iterdir()))
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'ALREADY_UNPINNED');self.assertEqual(self.inventory(),before);self.assertEqual(len(list(state.iterdir())),count)
    def test_canonical_pi_is_noop_with_literal_bytes_retained(self):
        self.hostname='gup-pi4'
        for name in ['workspaces.lua','UserConfigs/WorkSpaceRules.lua','hyprland.lua']:(self.hypr/name).write_bytes((ROOT/'config/hypr'/name).read_bytes())
        before=self.inventory();rc,out,err=self.invoke();self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'ALREADY_UNPINNED');self.assertEqual(self.inventory(),before)
    def test_plan_preserves_all_configuration(self):
        rc,out,err=self.invoke('--plan');self.assertEqual(rc,0,err);self.assertEqual(len(json.loads(out)['changed_paths']),2);self.assertEqual(self.inventory(),self.original)
    def test_unknown_second_file_stops_before_first_file_write(self):
        p=self.hypr/'UserConfigs/WorkSpaceRules.lua';p.write_text('new user policy not in capture\n');before=self.inventory();rc,out,err=self.invoke();self.assertEqual(rc,1);self.assertIn('unreviewed workspace file',err);self.assertEqual(self.inventory(),before)
    def test_unknown_loader_is_preserved(self):
        (self.hypr/'hyprland.lua').write_text('new user loader\n');before=self.inventory();self.assertEqual(self.invoke()[0],1);self.assertEqual(self.inventory(),before)
    def test_current_desktop_loader_real_dispatch_preserves_personal_modules(self):
        loader=self.hypr/'hyprland.lua';loader.write_bytes((FIX/'desktop-current-hyprland.lua').read_bytes())
        before=self.inventory();loader_mode=loader.stat().st_mode
        expected=['UserConfigs.01-UserDefaults','configs.Keybinds','configs.Startup_Apps','UserConfigs.Startup_Apps',
                  'configs.ENVariables','UserConfigs.ENVariables','configs.WindowRules','UserConfigs.WindowRules',
                  'configs.SystemSettings','UserConfigs.UserDecorations','UserConfigs.UserAnimations',
                  'UserConfigs.UserKeybinds','UserConfigs.UserSettings','UserConfigs.Laptops',
                  'monitors','workspaces','UserConfigs.WorkSpaceRules']
        # Execute the captured loader and both actual workspace modules in Lua.
        # Other providers are explicit stubs: their contents are outside this
        # capture. Startup callback is registered, never executed in the fixture.
        harness=Path(self.temp.name)/'loader.lua'
        harness.write_text('''local real_require = require
local stubbed = {'''+','.join(json.dumps(n) for n in expected if n not in ['workspaces','UserConfigs.WorkSpaceRules'])+'''}
for _, name in ipairs(stubbed) do package.preload[name] = function() return true end end
require = function(name) print("module|" .. name); return real_require(name) end
hl = {
  on = function(event, callback) assert(type(callback) == "function"); print("event|" .. event) end,
  exec_cmd = function() error("startup execution forbidden in workspace fixture") end,
  workspace_rule = function(r) print("rule|" .. tostring(r.workspace) .. "|" .. tostring(r.monitor) .. "|" .. tostring(r.gaps_in) .. "|" .. tostring(r.gaps_out) .. "|" .. tostring(r.default)) end
}
dofile(arg[1])
''')
        lua=shutil.which('texlua') or shutil.which('lua') or shutil.which('lua5.4');self.assertTrue(lua,'real Lua VM required')
        def dispatch():
            p=subprocess.run([lua,str(harness),str(loader)],env={**os.environ,'HOME':str(self.home)},capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,0,p.stderr)
            rows=[line.split('|') for line in p.stdout.splitlines()]
            self.assertEqual([r[1] for r in rows if r[0]=='module'],expected)
            self.assertEqual([r for r in rows if r[0]=='event'],[['event','hyprland.start']])
            return [r[1:] for r in rows if r[0]=='rule']
        original_rules=dispatch();self.assertEqual(sum(r[1]!='nil' for r in original_rules),20)
        rc,out,err=self.invoke();self.assertEqual(rc,0,err)
        journal=json.loads((Path(json.loads(out)['transaction'])/'journal.json').read_text())
        self.assertEqual({str(Path(r['path']).relative_to(self.home)) for r in journal['rows'] if r['before']!=r['after']},{'.config/hypr/workspaces.lua','.config/hypr/UserConfigs/WorkSpaceRules.lua'})
        remaining=dispatch();self.assertEqual(remaining,[["special:scratchpad","nil","10","30","nil"],["special:scratchpad","nil","nil","90","nil"]])
        self.assertEqual(remaining,[r for r in original_rules if r[0]=='special:scratchpad'])
        self.assertEqual(loader.read_bytes(),before['.config/hypr/hyprland.lua'][0]);self.assertEqual(loader.stat().st_mode,loader_mode)
        self.assertEqual({n for n,v in before.items() if self.inventory()[n]!=v},{'.config/hypr/workspaces.lua','.config/hypr/UserConfigs/WorkSpaceRules.lua'})
        self.assertEqual(self.invoke()[0],0)
    def test_current_loader_with_unreviewed_edit_is_still_refused(self):
        loader=self.hypr/'hyprland.lua';loader.write_bytes((FIX/'desktop-current-hyprland.lua').read_bytes()+b'\nsource("unreviewed.policy")\n')
        before=self.inventory();rc,out,err=self.invoke();self.assertEqual(rc,1);self.assertIn('unrecognized Lua loader',err);self.assertEqual(self.inventory(),before)
    def test_current_loader_is_preserved_during_workspace_rollback(self):
        (self.hypr/'hyprland.lua').write_bytes((FIX/'desktop-current-hyprland.lua').read_bytes());before=self.inventory()
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);journal=Path(json.loads(out)['transaction'])/'journal.json'
        rc,out,err=self.invoke('--rollback',str(journal));self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'RESTORED');self.assertEqual(self.inventory(),before)
    def test_wrong_host_is_refused(self):
        self.hostname='unrelated-host';self.assertEqual(self.invoke()[0],1);self.assertEqual(self.inventory(),self.original)
    def test_source_symlink_is_refused(self):
        p=self.hypr/'workspaces.lua';other=Path(self.temp.name)/'other.lua';other.write_bytes(p.read_bytes());p.unlink();p.symlink_to(other)
        rc,out,err=self.invoke();self.assertEqual(rc,1);self.assertTrue(p.is_symlink());self.assertEqual(other.read_bytes(),self.original['.config/hypr/workspaces.lua'][0])
    def test_guarded_rollback_restores_bytes_and_modes(self):
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);journal=Path(json.loads(out)['transaction'])/'journal.json'
        rc,out,err=self.invoke('--rollback',str(journal));self.assertEqual(rc,0,err);self.assertEqual(json.loads(out)['status'],'RESTORED');self.assertEqual(self.inventory(),self.original)
    def test_later_user_edit_prevents_rollback_before_any_restore(self):
        rc,out,err=self.invoke();self.assertEqual(rc,0,err);journal=Path(json.loads(out)['transaction'])/'journal.json';(self.hypr/'workspaces.lua').write_text('later edit\n');before=self.inventory()
        self.assertEqual(self.invoke('--rollback',str(journal))[0],1);self.assertEqual(self.inventory(),before)
    def test_second_publication_failure_recovers_originals(self):
        original=self.ns['atomic_file'];count=0
        def fail(*args,**kwargs):
            nonlocal count
            count+=1
            if count==2:raise OSError('injected second write failure')
            return original(*args,**kwargs)
        with mock.patch.dict(self.ns['main'].__globals__,{'atomic_file':fail}):rc,out,err=self.invoke()
        self.assertEqual(rc,1);self.assertEqual(json.loads(out)['status'],'RESTORED');self.assertEqual(self.inventory(),self.original)
    def test_workspace_mode_has_no_optional_tool_dependencies(self):
        with mock.patch.object(shutil,'which',return_value=None),mock.patch('importlib.util.find_spec',side_effect=AssertionError('unexpected Python provider probe')):
            self.assertEqual(self.ns['missing_dependencies'](self.ws['config']),[])
    def test_package_flag_rejected_and_help_available_without_target(self):
        for args,expected in [(['--help'],0),(['--install-dependencies'],2)]:
            p=subprocess.run([sys.executable,'-B',str(self.script),*args],env={**os.environ,'HOME':str(self.home)},capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,expected,p.stderr)
            if not expected:self.assertIn('Common commands',p.stdout)
        self.assertEqual(self.inventory(),self.original)
    def test_builder_is_repeatable_and_author_refs_unchanged(self):
        before=subprocess.check_output(['git','-C',str(ROOT),'show-ref']);other=Path(self.temp.name)/'repeat.py';builder.build(self.ref,other)
        self.assertEqual(other.read_bytes(),self.script.read_bytes());self.assertEqual(subprocess.check_output(['git','-C',str(ROOT),'show-ref']),before)
    def test_rewriter_refuses_to_discard_extra_behavior(self):
        for raw in [b'hl.workspace_rule({ workspace = 1, monitor = "desc:HP", gaps_out = 8 })\n',b'hl.workspace_rule({\n workspace=1,\n monitor="HP"\n})\n']:
            with self.assertRaises(ValueError):builder.strip_reviewed_pinning(raw)

if __name__=='__main__':unittest.main(verbosity=2)
