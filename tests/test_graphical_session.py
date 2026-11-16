"""Owned process tests plus explicit provider fakes; no live desktop operations."""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'config/hypr/UserScripts/4ndr0init.sh'
code=SCRIPT.read_text().split("<<'PY'\n",1)[1].rsplit('\nPY',1)[0]
module=types.ModuleType('graphical_session');exec(compile(code,str(SCRIPT),'exec'),module.__dict__)


class Session(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.root.chmod(0o700)
        self.env={**os.environ,'XDG_RUNTIME_DIR':str(self.root),'HYPRLAND_INSTANCE_SIGNATURE':'test_'+self.root.name,'WAYLAND_DISPLAY':'owned-test-display'}
        patch=mock.patch.dict(os.environ,self.env,clear=True);patch.start();self.addCleanup(patch.stop);self.r=module.Runtime()
    def ready(self):
        self.r.prepare_bus=mock.Mock();self.r.owner=mock.Mock(return_value=True);self.r.processes=mock.Mock(side_effect=lambda name:[123] if name=='waybar' else [124]);self.r.command=mock.Mock(return_value=(0,''));self.r.start=mock.Mock(side_effect=AssertionError('Existing owners must not be replaced'))
    def test_existing_bus_wallpaper_and_bar_owners_are_reused_without_starts(self):
        self.ready();j=self.r.ensure();self.assertEqual(j['status'],'PROVIDERS_OBSERVED_GUI_PENDING');self.r.start.assert_not_called();self.assertEqual(len(j['events']),4)
    def test_missing_providers_start_in_order_and_use_libexec_fallback(self):
        self.r.prepare_bus=mock.Mock();owners=set();started=[];children={};self.r.owner=lambda name:name in owners
        self.r.bus=mock.Mock(return_value=(1,''));self.r.service=mock.Mock(return_value=False)
        self.r.processes=lambda name:[children[name].pid] if name in children else []
        self.r.command=lambda argv,timeout=4:(0,'') if 'awww-daemon' in children else (1,'')
        def start(name,argv):
            child=mock.Mock(pid=600+len(started));child.poll.return_value=None;started.append((name,argv));children[name]=child
            if name=='xdg-desktop-portal-hyprland':owners.add('org.freedesktop.impl.portal.desktop.hyprland')
            if name=='xdg-desktop-portal':owners.add('org.freedesktop.portal.Desktop')
            return child
        self.r.start=start
        with mock.patch.object(module.os.path,'isfile',side_effect=lambda p:p.startswith('/usr/libexec/')),mock.patch.object(module.os,'access',return_value=True):self.r.ensure()
        self.assertEqual([s[0] for s in started],['xdg-desktop-portal-hyprland','xdg-desktop-portal','awww-daemon','waybar']);self.assertTrue(started[0][1][0].startswith('/usr/libexec/'))
    def test_dbus_activation_is_used_before_direct_fallback(self):
        self.r.owner=mock.Mock(side_effect=[False,True]);self.r.bus=mock.Mock(return_value=(0,''));self.r.start=mock.Mock(side_effect=AssertionError('No direct start'))
        self.r.portal('owned.name','fixture.service',[]);self.assertEqual(self.r.events[0]['action'],'DBUS_ACTIVATION_READY');self.assertIn('StartServiceByName',self.r.bus.call_args.args)
    def test_unready_managed_wallpaper_owner_never_spawns_duplicate(self):
        self.ready();self.r.processes=mock.Mock(return_value=[]);self.r.command=mock.Mock(return_value=(1,''));self.r.service=mock.Mock(return_value=True);self.r.wait_ready=mock.Mock(side_effect=ValueError('readiness timed out'))
        with self.assertRaisesRegex(ValueError,'timed out'):self.r.ensure()
        self.r.start.assert_not_called()
    def test_bus_runtime_socket_fallback_is_rechecked_before_import(self):
        sock=socket.socket(socket.AF_UNIX);self.addCleanup(sock.close);sock.bind(str(self.root/'bus'));self.r.bus_ready=mock.Mock(side_effect=[False,True,True]);calls=[];self.r.command=lambda argv,timeout=4:(calls.append(argv) or (0,''))
        self.r.prepare_bus();self.assertEqual(self.r.env['DBUS_SESSION_BUS_ADDRESS'],'unix:path='+str(self.root/'bus'));self.assertEqual(len(calls),2);self.assertIn('HYPRLAND_INSTANCE_SIGNATURE',calls[1]);self.assertNotIn('dbus-launch',[v[0] for v in calls])
    def test_private_bus_reply_is_parsed_without_executing_shell_text(self):
        self.r.bus_ready=mock.Mock(side_effect=[False,False,True]);calls=[]
        def command(argv,timeout=4):
            calls.append(argv)
            return (0,"DBUS_SESSION_BUS_ADDRESS='unix:path=/private/bus';\nDBUS_SESSION_BUS_PID=44;\ntouch /never-execute-this\n") if argv[0]=='dbus-launch' else (0,'')
        self.r.command=command
        with mock.patch.object(module.shutil,'which',return_value='/bin/dbus-launch'):self.r.prepare_bus()
        self.assertEqual(self.r.env['DBUS_SESSION_BUS_PID'],'44');self.assertEqual([x[0] for x in calls],['dbus-launch','dbus-update-activation-environment','systemctl'])
    def test_check_mode_never_imports_activates_starts_or_creates_files(self):
        self.r.bus_ready=mock.Mock(return_value=True);self.r.owner=mock.Mock(return_value=True);self.r.processes=mock.Mock(return_value=[]);self.r.command=mock.Mock(return_value=(0,''));self.r.service=mock.Mock(return_value=False)
        with mock.patch.object(module,'Runtime',return_value=self.r),mock.patch.object(sys,'argv',['4ndr0init.sh','--check']),mock.patch.object(subprocess,'Popen',side_effect=AssertionError('No process start')),contextlib.redirect_stdout(io.StringIO()) as output:self.assertEqual(module.main(),0)
        self.assertEqual(json.loads(output.getvalue())['status'],'OBSERVED');self.assertEqual(list(self.root.iterdir()),[])
    def test_other_initializer_lock_prevents_any_start_or_import(self):
        with (self.root/'hypr-graphical-start.lock').open('wb') as lock:
            os.chmod(lock.name,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);self.r.ensure=mock.Mock(side_effect=AssertionError('No initialization'))
            with mock.patch.object(module,'Runtime',return_value=self.r),mock.patch.object(sys,'argv',['4ndr0init.sh']),self.assertRaisesRegex(ValueError,'owns startup'):module.main()
    def spawn(self,name,signature=None):
        ready=self.root/('ready-'+str(len(list(self.root.iterdir()))));code="import ctypes,signal,sys,time;from pathlib import Path;ctypes.CDLL(None).prctl(15,sys.argv[1].encode(),0,0,0);Path(sys.argv[2]).touch();time.sleep(30)"
        p=subprocess.Popen([sys.executable,'-c',code,name,str(ready)],env={**self.env,'HYPRLAND_INSTANCE_SIGNATURE':signature or self.env['HYPRLAND_INSTANCE_SIGNATURE']},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def stop():
            if p.poll() is None:p.kill()
            p.wait(timeout=3)
        self.addCleanup(stop);deadline=time.monotonic()+2
        while not ready.exists() and time.monotonic()<deadline:time.sleep(.01)
        self.assertTrue(ready.exists());return p
    def test_actual_proc_inventory_is_current_compositor_only_and_rejects_duplicates(self):
        foreign=self.spawn('waybar','foreign-session');own=self.spawn('waybar');self.assertEqual(self.r.processes('waybar'),[own.pid]);second=self.spawn('waybar')
        with self.assertRaisesRegex(ValueError,'Multiple'):self.r.processes('waybar')
        self.assertTrue(all(p.poll() is None for p in [foreign,own,second]))
    def test_actual_cleanup_only_terminates_owned_child_preserving_existing_process(self):
        foreign=self.spawn('existing-provider');own=self.spawn('owned-provider');self.r.children=[own];self.assertEqual(self.r.cleanup(),[]);self.assertIsNotNone(own.poll());self.assertIsNone(foreign.poll())
    def test_sigterm_unwinds_owned_children_and_restores_signal_handler(self):
        own=self.spawn('owned-provider');foreign=self.spawn('existing-provider');self.r.children=[own]
        before=signal.getsignal(signal.SIGTERM)
        self.r.ensure=lambda:os.kill(os.getpid(),signal.SIGTERM)
        with mock.patch.object(module,'Runtime',return_value=self.r),mock.patch.object(sys,'argv',['4ndr0init.sh']),contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as caught:module.main()
        self.assertEqual(caught.exception.code,143);self.assertEqual(signal.getsignal(signal.SIGTERM),before);self.assertIsNotNone(own.poll());self.assertIsNone(foreign.poll())
    def test_real_child_exit_status_and_import_failure_remain_specific(self):
        child=self.r.start('owned-failure',[sys.executable,'-c','raise SystemExit(7)'])
        with self.assertRaises(module.StartupFailure) as caught:self.r.wait_ready(lambda:False,'owned-failure',child)
        self.assertEqual(caught.exception.exit_status,7);self.assertEqual(self.r.cleanup(),[])
        self.r.bus_ready=mock.Mock(return_value=True);self.r.command=mock.Mock(return_value=(9,''))
        with self.assertRaises(module.StartupFailure) as caught:self.r.prepare_bus()
        self.assertEqual(caught.exception.exit_status,9)
    def test_missing_or_autolaunch_bus_address_cannot_start_bus_during_observation(self):
        for address in ['', 'autolaunch:', 'unix:path=/missing;autolaunch:']:
            with mock.patch.dict(os.environ,{'DBUS_SESSION_BUS_ADDRESS':address}):r=module.Runtime()
            self.assertEqual(r.env['DBUS_SESSION_BUS_ADDRESS'],'unix:path='+str(self.root/'bus'))
            r.command=mock.Mock(return_value=(1,''))
            with self.assertRaisesRegex(ValueError,'observation made no changes'):r.check()
            self.assertEqual(len(r.command.call_args_list),1);self.assertEqual(r.command.call_args.args[0][-1],'org.freedesktop.DBus.Peer.Ping')
    def test_unsafe_context_runtime_and_root_refuse_before_control(self):
        with mock.patch.dict(os.environ,{'HYPRLAND_INSTANCE_SIGNATURE':''}),self.assertRaises(ValueError):module.Runtime()
        self.root.chmod(0o777)
        with self.assertRaisesRegex(ValueError,'private'):module.Runtime()
        self.root.chmod(0o700)
        with mock.patch.object(module.os,'geteuid',return_value=0),self.assertRaisesRegex(ValueError,'without sudo'):module.Runtime()
    def test_bash_entrypoint_help_has_common_actions_without_startup(self):
        p=subprocess.run(['bash',str(SCRIPT),'--help'],capture_output=True,text=True,timeout=3);self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout);self.assertEqual(list(self.root.iterdir()),[])


if __name__=='__main__':unittest.main(verbosity=2)
