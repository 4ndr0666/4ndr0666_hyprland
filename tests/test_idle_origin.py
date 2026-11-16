"""Actual read-only collector subprocess with explicit manager/provider fixtures."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(os.environ.get('IDLE_ORIGIN_ARTIFACT',str(ROOT/'scripts/collect_idle_origin.py')))
FILES=['.config/hypr/hyprland.lua','.config/hypr/hypridle.conf','.config/hypr/scripts/Hypridle.sh',
       '.config/hypr/configs/Startup_Apps.lua','.config/hypr/UserConfigs/Startup_Apps.lua',
       '.config/hypr/UserScripts/4ndr0init.sh','.config/waybar/ModulesCustom']


class IdleOrigin(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='idle-origin-test-');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir()
        for name in FILES:
            p=self.home/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#!/bin/sh\ntouch "$HOME/SHOULD_NOT_RUN"\n')
        self.child=subprocess.Popen([sys.executable,'-c',"import ctypes,time,os;from pathlib import Path;ctypes.CDLL(None).prctl(15,b'hypridle',0,0,0);Path(os.environ['HOME']+'/fixture-ready').write_text(str(os.getpid()));time.sleep(60)"],env={**os.environ,'HOME':str(self.home),'HYPRLAND_INSTANCE_SIGNATURE':'fixture_123','PASSWORD':'never-export-this'},stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        self.addCleanup(self.stop_fixture)
        deadline=time.monotonic()+3
        while not (self.home/'fixture-ready').exists() and self.child.poll() is None and time.monotonic()<deadline:time.sleep(.01)
        self.assertTrue((self.home/'fixture-ready').exists())
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':/usr/bin:/bin','FIXTURE_PID':str(self.child.pid),'PYTHONDONTWRITEBYTECODE':'1'}
        p=self.bin/'systemctl';p.write_text('''#!/usr/bin/python3
import json,os,sys,time
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
assert 'show' in a and '--' in a and not any(v in a for v in ['start','stop','restart','enable','disable','kill']),a
assert not any(v in a for v in ['--property=Environment','--property=ExecStart']),a
with (h/'calls').open('a') as f:f.write(json.dumps(['systemctl',*a])+'\\n')
if os.environ.get('STALL_MANAGER'):(h/'manager-ready').write_text(str(os.getpid()));time.sleep(30)
if os.environ.get('MANAGER_FAIL'):print('manager unavailable',file=sys.stderr);sys.exit(7)
if os.environ.get('MALFORMED_UNIT'):print('not properties');sys.exit(0)
if os.environ.get('OVERSIZE'):print('x'*2000000);sys.exit(0)
print('Id='+a[-1]);print('LoadState='+('not-found' if os.environ.get('NOTFOUND') else 'loaded'))
if os.environ.get('NOTFOUND'):sys.exit(1)
print('ActiveState=active');print('SubState=running');print('MainPID='+os.environ['FIXTURE_PID']);print('Leader=0');print('Restart=on-failure')
''');p.chmod(0o755)
        p=self.bin/'hyprctl';p.write_text('''#!/usr/bin/python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:]
with (Path(os.environ['HOME'])/'calls').open('a') as f:f.write(json.dumps(['hyprctl',*a])+'\\n')
if a==['version']:print('Hyprland fixture')
elif a==['-j','instances']:print('[]')
elif a==['configerrors']:print('')
else:print('FORBIDDEN',file=sys.stderr);sys.exit(90)
''');p.chmod(0o755)
        self.before=self.inventory()
    def stop_fixture(self):
        if self.child.poll() is None:
            self.child.terminate()
            try:self.child.communicate(timeout=2)
            except subprocess.TimeoutExpired:self.child.kill();self.child.communicate()
    def inventory(self):
        return {name:('link',os.readlink(self.home/name)) if (self.home/name).is_symlink() else ('file',(self.home/name).read_bytes(),(self.home/name).stat().st_mode&0o777) for name in FILES if (self.home/name).exists() or (self.home/name).is_symlink()}
    def invoke(self,*args,**env):return subprocess.run([sys.executable,'-B',str(SCRIPT),*args],env={**self.env,**env},capture_output=True,text=True,timeout=20)
    def report(self,out):
        archive=Path(next(v.removeprefix('Return archive: ') for v in out.splitlines() if v.startswith('Return archive: ')))
        with tarfile.open(archive) as t:
            ms=t.getmembers();self.assertTrue(all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in ms));blobs={m.name:t.extractfile(m).read() for m in ms}
        pins={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin);pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'});self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(),out)
        return json.loads(blobs['report.json']),archive,blobs
    def test_actual_collector_keeps_fixture_running_and_calls_only_show_and_readonly_hyprctl(self):
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);r,_,blobs=self.report(p.stdout)
        self.assertEqual(self.before,self.inventory());self.assertIsNone(self.child.poll());self.assertFalse((self.home/'SHOULD_NOT_RUN').exists())
        self.assertTrue(any(v['pid']==self.child.pid for v in r['processes']['matches']));self.assertNotIn('never-export-this',json.dumps(r));self.assertEqual(r['collector_sha256'],hashlib.sha256(SCRIPT.read_bytes()).hexdigest())
        self.assertEqual(r['units'][0]['properties']['MainPID'],str(self.child.pid));self.assertEqual(len(r['commands']),3)
        for name in FILES:self.assertEqual(blobs['source/'+name],(self.home/name).read_bytes())
    def test_repeat_has_unique_archives_and_no_configuration_mutation(self):
        a=self.invoke();_,p1,_=self.report(a.stdout);b=self.invoke();_,p2,_=self.report(b.stdout);self.assertNotEqual(p1,p2);self.assertEqual(self.inventory(),self.before);self.assertIsNone(self.child.poll())
    def test_manager_failure_malformed_and_oversized_data_remain_truthful(self):
        for option in ['MANAGER_FAIL','MALFORMED_UNIT','OVERSIZE']:
            with self.subTest(option=option):
                p=self.invoke(**{option:'1'});self.assertEqual(p.returncode,3,p.stderr);r,_,_=self.report(p.stdout);self.assertEqual(r['status'],'COLLECTED_WITH_UNAVAILABLE_QUERIES');self.assertIsNone(self.child.poll());self.assertEqual(self.before,self.inventory())
    def test_missing_unit_is_observed_not_falsely_reported_active(self):
        p=self.invoke(NOTFOUND='1');self.assertEqual(p.returncode,0,p.stderr);r,_,_=self.report(p.stdout);self.assertTrue(all(u['observation']=='NOT_FOUND' for u in r['units']))
    def test_linked_and_missing_sources_are_metadata_only(self):
        target=self.home/'private';target.write_text('TOP-SECRET');p=self.home/FILES[0];p.unlink();p.symlink_to(target);(self.home/FILES[1]).unlink();before=self.inventory()
        result=self.invoke();self.assertEqual(result.returncode,0,result.stderr);r,_,blobs=self.report(result.stdout);self.assertEqual(before,self.inventory());self.assertEqual(r['sources'][FILES[0]]['kind'],'symlink');self.assertEqual(r['sources'][FILES[1]]['kind'],'absent');self.assertNotIn(b'TOP-SECRET',b''.join(blobs.values()))
    def test_cgroup_manager_selection_and_unit_option_injection_refusal(self):
        api=runpy.run_path(str(SCRIPT),run_name='trusted_unit_parser_test');parse=api['infer_unit']
        self.assertEqual(parse('0::/user.slice/user-'+str(os.getuid())+'.slice/user@'+str(os.getuid())+'.service/app.slice/hypridle.service'),[('user','hypridle.service')])
        self.assertEqual(parse('0::/user.slice/session-3.scope'),[('system','session-3.scope')]);self.assertEqual(parse('0::/-malicious.service'),[]);self.assertEqual(parse('0::/x.service;stop'),[])
    def test_help_and_untrusted_output_directory_preserve_target(self):
        p=self.invoke('--help');self.assertEqual(p.returncode,0);self.assertFalse((self.home/'.local').exists())
        (self.home/'.local').symlink_to(self.bin);p=self.invoke();self.assertEqual(p.returncode,2);self.assertEqual(self.before,self.inventory());self.assertIsNone(self.child.poll())
    def test_cancellation_drains_owned_query_not_existing_fixture(self):
        p=subprocess.Popen([sys.executable,'-B',str(SCRIPT)],env={**self.env,'STALL_MANAGER':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        marker=self.home/'manager-ready'
        try:
            deadline=time.monotonic()+3
            while (not marker.exists() or not marker.stat().st_size) and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(marker.exists());pid=int(marker.read_text());p.terminate();p.communicate(timeout=4);self.assertEqual(p.returncode,130);self.assertFalse((Path('/proc')/str(pid)).exists());self.assertIsNone(self.child.poll());self.assertEqual(self.before,self.inventory())
        finally:
            if p.poll() is None:p.kill();p.communicate()

if __name__=='__main__':unittest.main(verbosity=2)
