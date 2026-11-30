"""Actual Linux process and CLI ownership tests; systemctl is explicitly faked."""
import json
import ctypes
import importlib.util
import os
from pathlib import Path
import signal
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]


class IdleSession(unittest.TestCase):
    def setUp(self):
        # Reap only our recorded orphaned fixture daemons after their launch CLI exits.
        ctypes.CDLL(None).prctl(36,1,0,0,0)
        self.tmp=tempfile.TemporaryDirectory(prefix='idle-session-');self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir()
        self.runtime=self.home/'runtime';self.runtime.mkdir(mode=0o700)
        self.config=self.home/'.config/hypr';(self.config/'scripts').mkdir(parents=True)
        self.script=self.config/'scripts/IdleSession.py';self.script.write_bytes((ROOT/'config/hypr/scripts/IdleSession.py').read_bytes())
        (self.config/'hypridle.conf').write_text('# native policy preserved\n')
        self.env={**os.environ,'HOME':str(self.home),'XDG_RUNTIME_DIR':str(self.runtime),'HYPRLAND_INSTANCE_SIGNATURE':'fixture_'+self.home.parent.name,'WAYLAND_DISPLAY':'wayland-17','PATH':str(self.bin)+':/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'}
        self.children=[];self.addCleanup(self.cleanup_processes)
        code='''#!/usr/bin/python3
import ctypes,json,os,sys,time
from pathlib import Path
p=Path(os.environ['HOME'])/'spawn-calls'
with p.open('a') as f:f.write(json.dumps({'pid':os.getpid(),'args':sys.argv[1:]})+'\\n')
if os.environ.get('EARLY_EXIT'):sys.exit(7)
ctypes.CDLL(None).prctl(15,b'hypridle',0,0,0)
(Path(os.environ['HOME'])/('ready-'+str(os.getpid()))).touch()
time.sleep(40)
'''
        p=self.bin/'hypridle';p.write_text(code);p.chmod(0o755)
        p=self.bin/'systemctl';p.write_text('''#!/usr/bin/python3
import os,sys,json
from pathlib import Path
a=sys.argv[1:]
assert a[0]=='--user' and a[1]=='show' and a[-2:]==['--','hypridle.service'],a
assert not any(v in a for v in ['start','stop','restart','enable','disable','kill']),a
with (Path(os.environ['HOME'])/'manager-calls').open('a') as f:f.write(json.dumps(a)+'\\n')
mode=os.environ.get('UNIT_MODE','missing')
if mode=='failure':print('unavailable',file=sys.stderr);sys.exit(1)
if mode=='malformed':print('garbage');sys.exit(0)
if mode=='oversize':print('x'*70000);sys.exit(0)
print('Id=hypridle.service');print('LoadState='+('not-found' if mode=='missing' else 'masked' if mode=='masked' else 'loaded'))
if mode=='missing':sys.exit(1)
print('ActiveState='+('active' if mode=='active' else 'inactive'))
print('SubState='+('running' if mode=='active' else 'dead'));print('UnitFileState='+('enabled' if mode in ['active','enabled'] else 'disabled'))
pid=os.environ.get('UNIT_PID','0');print('MainPID='+pid)
if pid!='0':print('ControlGroup='+Path('/proc',pid,'cgroup').read_text().strip().split(':',2)[-1])
''');p.chmod(0o755)
    def spawn_rows(self):
        p=self.home/'spawn-calls';return [json.loads(v) for v in p.read_text().splitlines()] if p.exists() else []
    def cleanup_processes(self):
        # Only fixture-recorded processes from this private test HOME.
        for row in self.spawn_rows():
            try:
                raw=Path('/proc',str(row['pid']),'environ').read_bytes()
                if ('HOME='+str(self.home)).encode()+b'\0' in raw:
                    os.kill(row['pid'],signal.SIGTERM)
                    if row['pid'] not in [p.pid for p in self.children]:
                        try:os.waitpid(row['pid'],0)
                        except ChildProcessError:pass
            except (OSError,ProcessLookupError):pass
        for child in self.children:
            if child.poll() is None:child.terminate()
            child.communicate(timeout=3)
    def spawn(self,**env):
        count=len(self.spawn_rows());child=subprocess.Popen([str(self.bin/'hypridle')],env={**self.env,**env},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);self.children.append(child)
        deadline=time.monotonic()+2
        while (len(self.spawn_rows())<=count or not (self.home/('ready-'+str(child.pid))).exists()) and time.monotonic()<deadline:time.sleep(.01)
        self.assertGreater(len(self.spawn_rows()),count);self.assertTrue((self.home/('ready-'+str(child.pid))).exists());return child
    def wait_for_fixture_ready(self,pids):
        # execve can expose the script basename in /proc before Python runs.
        # STARTED_PENDING is process observation, not our fake's log readiness.
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            if all((self.home/('ready-'+str(pid))).exists() for pid in pids):return
            time.sleep(.01)
        self.fail('Owned provider fixture did not acknowledge startup')
    def invoke(self,action='start',**env):
        p=subprocess.run([sys.executable,'-B',str(self.script),action],env={**self.env,**env},capture_output=True,text=True,timeout=10)
        result=json.loads(p.stdout)
        if result.get('state')=='STARTED_PENDING':self.wait_for_fixture_ready(result['pids'])
        return p,result
    def test_enabled_service_has_sole_startup_authority_without_control_action(self):
        child=self.spawn();p,j=self.invoke(UNIT_MODE='active',UNIT_PID=str(child.pid));self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(j['ownership'],'user-service');self.assertEqual(len(self.spawn_rows()),1);self.assertIsNone(child.poll())
    def test_pending_enabled_service_is_not_raced_by_direct_spawn(self):
        p,j=self.invoke(UNIT_MODE='enabled');self.assertEqual(p.returncode,3);self.assertEqual(j['state'],'MANAGED_PENDING');self.assertFalse(self.spawn_rows())
    def test_fresh_install_spawns_once_with_quoted_home_and_preserves_policy(self):
        before=(self.config/'hypridle.conf').read_bytes();p,j=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(j['state'],'STARTED_PENDING');self.assertEqual(self.spawn_rows()[0]['args'],['-c',str(self.config/'hypridle.conf')]);p,j=self.invoke();self.assertEqual(j['state'],'RUNNING');self.assertEqual(len(self.spawn_rows()),1);self.assertEqual((self.config/'hypridle.conf').read_bytes(),before)
    def test_foreign_compositor_does_not_block_direct_start_or_get_signaled(self):
        foreign=self.spawn(HYPRLAND_INSTANCE_SIGNATURE='other_session');p,j=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(j['state'],'STARTED_PENDING');self.assertEqual(len(self.spawn_rows()),2);self.assertIsNone(foreign.poll())
    def test_duplicates_are_reported_without_any_kill_or_third_spawn(self):
        a=self.spawn();b=self.spawn();p,j=self.invoke('status',UNIT_MODE='active',UNIT_PID=str(b.pid));self.assertEqual(p.returncode,3);self.assertEqual(j['state'],'DUPLICATE');self.assertEqual(set(j['pids']),{a.pid,b.pid});self.assertIsNone(a.poll());self.assertIsNone(b.poll());self.assertEqual(len(self.spawn_rows()),2)
    def test_other_session_service_is_not_reused_or_replaced(self):
        foreign=self.spawn(HYPRLAND_INSTANCE_SIGNATURE='other_session');p,j=self.invoke(UNIT_MODE='active',UNIT_PID=str(foreign.pid));self.assertEqual(p.returncode,3);self.assertEqual(j['state'],'MANAGED_UNCONFIRMED');self.assertEqual(len(self.spawn_rows()),1);self.assertIsNone(foreign.poll())
    def test_failed_malformed_masked_or_oversize_manager_never_launches(self):
        for mode in ['failure','malformed','masked','oversize']:
            with self.subTest(mode=mode):
                p,j=self.invoke(UNIT_MODE=mode);self.assertEqual(p.returncode,3);self.assertEqual(j['state'],'UNAVAILABLE');self.assertFalse(self.spawn_rows())
    def test_missing_session_and_linked_runtime_or_config_refuse_before_spawn(self):
        p,j=self.invoke(HYPRLAND_INSTANCE_SIGNATURE='');self.assertEqual(p.returncode,3);self.assertFalse(self.spawn_rows())
        other=self.home/'other';other.mkdir(mode=0o700);link=self.home/'runtime-link';link.symlink_to(other);p,j=self.invoke(XDG_RUNTIME_DIR=str(link));self.assertEqual(p.returncode,3);self.assertFalse(self.spawn_rows())
        conf=self.config/'hypridle.conf';conf.unlink();conf.symlink_to(self.home/'private');p,j=self.invoke();self.assertEqual(p.returncode,3);self.assertFalse(self.spawn_rows())
    def test_concurrent_start_checks_create_only_one_daemon(self):
        children=[subprocess.Popen([sys.executable,'-B',str(self.script),'start'],env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(3)]
        try:
            pids=set()
            for p in children:
                out,err=p.communicate(timeout=12);self.assertEqual(p.returncode,0,out+err);pids.update(json.loads(out).get('pids',[]))
            self.assertTrue(pids);self.wait_for_fixture_ready(pids)
            self.assertEqual(len(self.spawn_rows()),1)
        finally:
            for p in children:
                if p.poll() is None:p.terminate();p.communicate(timeout=3)
    def test_lua_startup_preserves_other_launches_and_quotes_reviewed_helpers(self):
        lua=shutil.which('texlua') or shutil.which('lua');self.assertTrue(lua)
        harness=self.home/'harness.lua';harness.write_text('hl={on=function(_,fn)fn()end,exec_cmd=function(cmd)print(cmd)end};dofile(arg[1])\n')
        old=subprocess.check_output(['git','show','e86a5adc51f9892c64d5e5a00c1376410828c1f2:config/hypr/configs/Startup_Apps.lua'],cwd=ROOT)
        oldfile=self.home/'before.lua';oldfile.write_bytes(old)
        before=subprocess.check_output([lua,str(harness),str(oldfile)],env=self.env,text=True).splitlines()
        after=subprocess.check_output([lua,str(harness),str(ROOT/'config/hypr/configs/Startup_Apps.lua')],env=self.env,text=True).splitlines()
        expected = before.copy()
        idle = expected.index('hypridle')
        self.assertEqual(shlex.split(after[idle]), ['python3', str(self.config/'scripts/IdleSession.py'), 'start'])
        expected[idle] = after[idle]
        dropdown = next(i for i, command in enumerate(expected) if command.endswith('/Dropterminal.sh kitty &'))
        self.assertEqual(shlex.split(after[dropdown]), [str(self.config/'scripts/Dropterminal.sh'), '--preload', 'kitty'])
        expected[dropdown] = after[dropdown]
        self.assertEqual(after, expected)
    def test_post_launch_inventory_failure_reports_the_retained_child(self):
        spec=importlib.util.spec_from_file_location('idle_failure_fixture',self.script);api=importlib.util.module_from_spec(spec);spec.loader.exec_module(api)
        child=self.spawn()
        with mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(api,'inventory',return_value={'state':'NOT_RUNNING'}),mock.patch.object(api,'processes',side_effect=PermissionError('fixture inventory denied')),mock.patch.object(api.subprocess,'Popen',return_value=child):
            result=api.ensure(api.session())
        self.assertEqual(result['state'],'START_UNCONFIRMED');self.assertEqual(result['pids'],[child.pid]);self.assertIn('was launched and retained',result['reason']);self.assertIsNone(child.poll())


if __name__=='__main__':unittest.main(verbosity=2)
