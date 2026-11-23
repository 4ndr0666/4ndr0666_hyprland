"""Actual shell menus and real Lua evaluation with explicitly inert GUI/compositor providers."""
import importlib.util,json,os,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_key_hints_update as builder
spec=importlib.util.spec_from_file_location('key_actions',ROOT/'config/hypr/scripts/KeyHintActions.py');actions=importlib.util.module_from_spec(spec);spec.loader.exec_module(actions)
SNAP=dict(signature='fixture',display='wayland-fixture',address='0xabc',pid=42,workspace=3)
PROVIDER=r'''#!/usr/bin/python3
import os,sys,json
from pathlib import Path
h=Path(os.environ['HOME']);n=Path(sys.argv[0]).name;a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps([n,*a])+'\n')
if n==os.environ.get('FAIL'):sys.exit(23)
if n=='yad':
 (h/'dialog-args').write_text(json.dumps(a));print(os.environ.get('ROW',''),end='');sys.exit(int(os.environ.get('DIALOG_RC','0')))
if n=='rofi':
 (h/'search-items').write_bytes(sys.stdin.buffer.read());sys.exit(int(os.environ.get('DIALOG_RC','0')))
if n=='keybinds_parser.py':print('SUPER + Q — Close');sys.exit(int(os.environ.get('PARSER_RC','0')))
if n=='hyprctl':
 if a==['-j','activewindow']:print(json.dumps(dict(address='0xabc',pid=42)))
 elif a==['-j','activeworkspace']:print('{"id":3}')
 elif a==['configerrors']:print(os.environ.get('CONFIG_ERRORS','') or (os.environ.get('POST_ERRORS','') if (h/'eval-seen').exists() else ''))
 elif a and a[0]=='eval':(h/'eval-seen').touch();print(os.environ.get('EVAL_REPLY','ok'))
elif n=='xdg-settings':print(os.environ.get('BROWSER_DESKTOP','fixture-browser.desktop'))
elif n=='wl-copy':(h/'clipboard').write_bytes(sys.stdin.buffer.read())
'''


class Menus(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name);self.home=self.base/"home user's";self.home.mkdir();self.bin=self.base/'bin';self.bin.mkdir();self.hypr=self.home/'.config/hypr'
        for d in ['scripts','UserScripts','configs','UserConfigs']:(self.hypr/d).mkdir(parents=True)
        (self.hypr/'UserConfigs/Laptops.lua').write_text('-- personal profile\n')
        for n in builder.PINS:
            rel=n.removeprefix('.config/hypr/');p=self.hypr/rel;p.write_bytes(builder.transform(n,(ROOT/builder.FIX/rel).read_bytes()));p.chmod(0o755)
        shutil.copyfile(ROOT/'config/hypr/scripts/KeyHintActions.py',self.hypr/'scripts/KeyHintActions.py')
        for n in ['yad','rofi','hyprctl','notify-send','wl-copy','pidof','pgrep','pkill','kitty','swaync-client','gtk-launch','xdg-settings']:
            p=self.bin/n;p.write_text(PROVIDER);p.chmod(0o755)
        for n in ['LockScreen.sh','Wlogout.sh','4ndr0666_Quick_Settings.sh','RofiCalc.sh','KeyboardLayout.sh','Tak0-Per-Window-Switch.sh','Dropterminal.sh']:
            p=self.hypr/('UserScripts' if n=='RofiCalc.sh' else 'scripts')/n;p.write_text(PROVIDER);p.chmod(0o755)
        (self.hypr/'scripts/keybinds_parser.py').write_text(PROVIDER)
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':/usr/bin:/bin','HYPRLAND_INSTANCE_SIGNATURE':'fixture','WAYLAND_DISPLAY':'wayland-fixture','PYTHONDONTWRITEBYTECODE':'1'}
    def invoke(self,script='UserScripts/KeyHints.sh',**env):
        return subprocess.run(['bash',str(self.hypr/script)],env={**self.env,**env},capture_output=True,text=True,timeout=10)
    def calls(self):return [json.loads(s) for s in (self.home/'calls').read_text().splitlines()] if (self.home/'calls').exists() else []
    def reset(self):
        for n in ['calls','eval-seen']:(self.home/n).unlink(missing_ok=True)
    def rows(self):
        a=json.loads((self.home/'dialog-args').read_text());i=a.index('--timeout-indicator=bottom')+1;return list(zip(a[i::3],a[i+1::3],a[i+2::3]))
    def select(self,target,script='UserScripts/KeyHints.sh',**env):
        self.invoke(script);row=next(r for r in self.rows() if r[2]==target);self.reset();p=self.invoke(script,ROW='|'.join(row),**env);return p
    def test_preserves_all_personal_rows_except_authorized_notification_entry(self):
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);actual=self.rows();old=(ROOT/builder.FIX/'UserScripts/KeyHints.sh').read_text().split('declare -a KEYBINDS=(',1)[1].split('\n)',1)[0]
        shell='KEYBINDS=(\n'+old+'\n)\nprintf "%s\\0" "${KEYBINDS[@]}"';r=subprocess.run(['bash','-c',shell],capture_output=True,timeout=5);self.assertEqual(r.returncode,0,r.stderr);flat=r.stdout.decode().split('\0')[:-1];before=list(zip(flat[::3],flat[1::3],flat[2::3]));before=[('Menu',b,'(swaync-client)') if c=='(makoctl)' else (a,b,c) for a,b,c in before];self.assertEqual(actual,before)
    def test_searchable_keybinds_preserve_live_parser_order_and_stop_on_failure(self):
        p=self.invoke('scripts/KeyBinds.sh');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual((self.home/'search-items').read_text(),'SUPER + Q — Close\n');call=next(c for c in self.calls() if c[0]=='keybinds_parser.py');self.assertEqual(call[1],'--runtime');self.assertTrue(call[-1].endswith('/UserConfigs/UserKeybinds.lua'));self.assertFalse(any(c[0] in ['pgrep','pidof','pkill'] for c in self.calls()))
        self.reset();p=self.invoke('scripts/KeyBinds.sh',PARSER_RC='23');self.assertEqual(p.returncode,23);self.assertFalse(any(c[0]=='rofi' for c in self.calls()))
        for rc in [1,2]:
            self.reset();p=self.invoke('scripts/KeyBinds.sh',DIALOG_RC=str(rc));self.assertEqual(p.returncode,0 if rc==1 else rc)
    def test_no_global_process_control_or_action_on_cancel_error_forged_or_header_output(self):
        for rc,row,expected in [(1,'forged|launch|4ndr0pac',0),(252,'',0),(2,' F2|File Manager|(lf)',2),(0,'forged|launch|4ndr0pac',1),(0,'a\nb|c|d',1)]:
            self.reset();p=self.invoke(DIALOG_RC=str(rc),ROW=row);self.assertEqual(p.returncode,expected,p.stderr);self.assertFalse(any(c[0] in ['pidof','pgrep','pkill','kitty','wl-copy','swaync-client'] or c[:2]==['hyprctl','eval'] for c in self.calls()))
        self.reset();p=self.invoke('UserScripts/Fkeyhints.sh');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual([c[0] for c in self.calls()],['yad'])
        for rc in [1,252,23]:
            self.reset();p=self.invoke('UserScripts/Fkeyhints.sh',DIALOG_RC=str(rc));self.assertEqual(p.returncode,0 if rc in [1,252] else rc)
    def test_lock_logout_quicksettings_and_calculator_use_actual_helpers(self):
        for target,provider in [('(LockScreen.sh)','LockScreen.sh'),('(Wlogout.sh)','Wlogout.sh'),('(Kool_Quick_Settings.sh)','4ndr0666_Quick_Settings.sh'),('(RofiCalc.sh)','RofiCalc.sh')]:
            p=self.select(target);self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(any(c[0]==provider for c in self.calls()),self.calls());self.assertFalse(any(c[0] in ['hyprlock','wlogout'] for c in self.calls()))
    def test_swaync_panel_is_menu_only_and_browser_uses_default_desktop_id(self):
        p=self.select('(swaync-client)');self.assertEqual(p.returncode,0,p.stderr);self.assertIn(['swaync-client','-t','-sw'],self.calls());p=self.select('(xdg-open)');self.assertEqual(p.returncode,0,p.stderr);self.assertIn(['gtk-launch','fixture-browser.desktop'],self.calls());p=self.select('(xdg-open)',BROWSER_DESKTOP='../../untrusted.desktop');self.assertEqual(p.returncode,1);self.assertFalse(any(c[0]=='gtk-launch' for c in self.calls()))
    def test_keyboard_and_dropdown_calls_supply_required_arguments(self):
        for tool,arg in [('KeyboardLayout.sh','switch'),('Tak0-Per-Window-Switch.sh','toggle'),('Dropterminal.sh','kitty')]:
            p=self.select('('+tool+')');self.assertEqual(p.returncode,0,p.stderr);self.assertIn([tool,arg],self.calls())
    def test_all_declared_legacy_actions_route_to_fixed_lua_backend(self):
        for target in [*actions.ACTIONS,'workspaceopt allfloat','splitratio 0.3','hyprctl exit']:
            p=self.select('('+target+')');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(sum(c[:2]==['hyprctl','eval'] for c in self.calls()),1,self.calls());self.assertFalse(any(c[:2]==['hyprctl','dispatch'] for c in self.calls()))
        p=self.select('(ChangeLayout.sh)');self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(any(c[:2]==['hyprctl','eval'] for c in self.calls()))
    def test_existing_configuration_errors_refuse_eval_and_zero_exit_error_reply_fails(self):
        p=self.select('(killactive)',CONFIG_ERRORS='pre-existing error');self.assertEqual(p.returncode,1);self.assertFalse(any(c[:2]==['hyprctl','eval'] for c in self.calls()));p=self.select('(killactive)',EVAL_REPLY='error: invalid dispatcher');self.assertEqual(p.returncode,1);self.assertNotIn('APPLIED',p.stdout)
        p=self.select('(killactive)',POST_ERRORS='action diagnostic');self.assertEqual(p.returncode,1);self.assertNotIn('APPLIED',p.stdout)
    def test_headers_do_nothing_trailing_separator_works_and_failed_clipboard_never_claims_copy(self):
        self.invoke();header=next(r for r in self.rows() if not r[1]);self.reset();p=self.invoke(ROW='|'.join(header));self.assertEqual(p.returncode,0);self.assertFalse(any(c[0]=='wl-copy' for c in self.calls()))
        self.invoke();row=next(r for r in self.rows() if r[2]=='(lf)');self.reset();p=self.invoke(ROW='|'.join(row)+'|');self.assertEqual(p.returncode,0,p.stderr);self.assertIn(['kitty','-e','lf'],self.calls())
        p=self.select('(On/Off)',FAIL='wl-copy');self.assertEqual(p.returncode,23);self.assertFalse(any(c[0]=='notify-send' and 'Clipboard Injected' in c for c in self.calls()))


class Lua(unittest.TestCase):
    def setUp(self):self.patch=mock.patch.dict(os.environ,{'HYPRLAND_INSTANCE_SIGNATURE':'fixture','WAYLAND_DISPLAY':'wayland-fixture'});self.patch.start();self.addCleanup(self.patch.stop)
    def test_stale_or_injected_context_is_rejected_before_generating_lua(self):
        for changes in [dict(signature='other'),dict(display='other'),dict(address='0xabc";error(1)'),dict(pid=True),dict(workspace='3')]:
            with self.assertRaises(ValueError):actions.code('killactive',{**SNAP,**changes})
        with self.assertRaises(ValueError):actions.code('unknown',SNAP)
    def test_real_lua_all_action_payloads_and_stale_window_workspace_guards(self):
        interpreter=next((shutil.which(n) for n in ['lua','lua5.4','texlua'] if shutil.which(n)),None);self.assertIsNotNone(interpreter,'Real Lua required')
        prelude='''local function d(name) return function(arg) return {name=name,arg=arg} end end
hl={dsp={window={close=d("close"),fullscreen=d("fullscreen"),float=d("float"),set_prop=d("set_prop"),pseudo=d("pseudo"),cycle_next=d("cycle_next")},layout=d("layout"),focus=d("focus"),exit=d("exit")},get_window=function() return {pid=42,workspace={id=3}} end,get_active_workspace=function() return {id=3} end,get_workspace_windows=function() return {{address="0xabc"},{address="0xdef"}} end,get_config=function() return "master" end,config=function() print("CONFIG") end,dispatch=function(d) print("DISPATCH",d.name,type(d.arg)=="string" and d.arg or "") end}
'''
        prelude += 'hl.get_active_window=function() return {address="0xabc",pid=42} end\n'
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'test.lua'
            for action in [*actions.ACTIONS,*actions.EXTRA]:
                f.write_text(prelude+actions.code(action,SNAP));r=subprocess.run([interpreter,str(f)],capture_output=True,text=True,timeout=5);self.assertEqual(r.returncode,0,(action,r.stderr));self.assertTrue('DISPATCH' in r.stdout or 'CONFIG' in r.stdout)
            for wrong in [prelude.replace('pid=42','pid=99'),prelude.replace('workspace={id=3}','workspace={id=4}')]:
                f.write_text(wrong+actions.code('killactive',SNAP));r=subprocess.run([interpreter,str(f)],capture_output=True,text=True,timeout=5);self.assertNotEqual(r.returncode,0);self.assertNotIn('DISPATCH',r.stdout)
            for override in [
                'hl.dispatch=function(d) assert(d.name=="focus"); return {ok=false,error="focus rejected"} end',
                'hl.get_active_window=function() return {address="0xdef",pid=99} end',
            ]:
                f.write_text(prelude + override + '\n' + actions.code('layoutmsg removemaster', SNAP))
                result = subprocess.run([interpreter, str(f)], capture_output=True, text=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('removemaster', result.stdout)


if __name__=='__main__':unittest.main(verbosity=2)
