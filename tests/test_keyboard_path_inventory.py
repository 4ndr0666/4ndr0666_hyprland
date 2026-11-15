"""Actual standalone collector subprocess; no scripts, layouts or listeners activated."""
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(os.environ.get('KEYBOARD_COLLECTOR_ARTIFACT',str(ROOT/'scripts/collect_keyboard_path_review.py')))
HYPR=r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:];h=Path(os.environ['HOME'])
if os.environ.get('STALL'):
 import time
 (h/'query-ready').write_text(str(os.getpid()));time.sleep(30)
with (h/'calls').open('a') as f:f.write(json.dumps(a)+'\n')
if os.environ.get('CMD_FAIL') and a==['configerrors']:print('unavailable',file=sys.stderr);sys.exit(7)
if a==['version']:print('Hyprland0.57 fixture')
elif a==['configerrors']:print('')
elif a==['-j','devices']:
 if os.environ.get('OVERSIZE'):print('X'*2000000)
 elif os.environ.get('BAD_JSON'):print('not JSON')
 else:print(json.dumps({'keyboards':[{'name':"user's café keyboard",'layout':'us,de','variant':',','active_layout_index':0,'main':True}]}))
elif a==['-j','binds']:print(json.dumps([{'modmask':9,'key':'SHIFT_L','description':'switch keyboard layout globally'},{'modmask':9,'key':'ALT_L','description':'switch keyboard layout per-window'}]))
elif a==['-j','instances']:print(json.dumps([{'instance':'fixture_123_456','pid':123}]))
else:print('FORBIDDEN',file=sys.stderr);sys.exit(90)
'''


class Collector(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='kbr-');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.root=self.home/'.config/hypr';self.root.mkdir(parents=True)
        names=['hyprland.lua','configs/Keybinds.lua','configs/SystemSettings.lua','configs/Startup_Apps.lua',
               'UserConfigs/Startup_Apps.lua','UserConfigs/UserSettings.lua','UserConfigs/UserKeybinds.lua','UserConfigs/Laptops.lua',
               'UserScripts/4ndr0init.sh','scripts/KeyboardLayout.sh','scripts/Tak0-Per-Window-Switch.sh','scripts/KeybindsLayoutInit.sh','scripts/TouchPad.sh']
        for name in names:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#!/bin/sh\ntouch "$HOME/SHOULD_NOT_EXECUTE"\n' if name.endswith('.sh') else '-- preserved source\nreturn true\n')
        self.cache=self.home/'.cache/kb_layout_per_window';self.cache.parent.mkdir();self.cache.write_text('0x123:us\n')
        self.bin=self.home/'bin';self.bin.mkdir();p=self.bin/'hyprctl';p.write_text(HYPR);p.chmod(0o755)
        self.runtime=self.home/'run';sockpath=self.runtime/'hypr/fixture_123_456/.socket2.sock';sockpath.parent.mkdir(parents=True)
        self.sock=socket.socket(socket.AF_UNIX);self.sock.bind(str(sockpath));self.addCleanup(self.sock.close)
        self.env=dict(os.environ,HOME=str(self.home),PATH=str(self.bin)+':/usr/bin:/bin',XDG_RUNTIME_DIR=str(self.runtime),HYPRLAND_INSTANCE_SIGNATURE='fixture_123_456',PYTHONDONTWRITEBYTECODE='1')
        self.before=self.inventory()

    def inventory(self):return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file()}
    def invoke(self,*args,**env):return subprocess.run([sys.executable,'-B',str(SCRIPT),*args],env={**self.env,**env},capture_output=True,text=True,timeout=25)
    def report(self,output):
        archive=Path(next(v.removeprefix('Return archive: ') for v in output.splitlines() if v.startswith('Return archive: ')))
        self.assertEqual(archive.name,archive.parent.name+'.tar.gz')
        with tarfile.open(archive) as t:
            members=t.getmembers();self.assertTrue(all(m.isfile() and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts for m in members));blobs={m.name:t.extractfile(m).read() for m in members}
        pins={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            pin,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),pin);pins[name]=pin
        self.assertEqual(set(pins),set(blobs)-{'SHA256SUMS'})
        printed=next(v.removeprefix('SHA256: ') for v in output.splitlines() if v.startswith('SHA256: '));self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),printed)
        return json.loads(blobs['report.json']),archive,blobs

    def test_actual_cli_captures_literal_files_cache_and_read_only_commands(self):
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);r,_,blobs=self.report(p.stdout)
        self.assertEqual(r['status'],'COLLECTED');self.assertEqual(self.inventory(),self.before);self.assertEqual(self.cache.read_text(),'0x123:us\n')
        self.assertFalse((self.home/'SHOULD_NOT_EXECUTE').exists());self.assertTrue(r['event_socket']['is_socket'])
        self.assertEqual(len(r['commands']),5);self.assertEqual(len(r['files']),13)
        for relative,(raw,mode) in self.before.items():self.assertEqual(blobs['files/'+relative],raw);self.assertEqual(r['files'][relative]['mode'],mode)
        for c in r['commands']:
            self.assertEqual(c['exit'],0);self.assertFalse(any(v in c['argv'] for v in ['dispatch','eval','reload','switchxkblayout']))
        self.assertEqual(r['collector_sha256'],hashlib.sha256(SCRIPT.read_bytes()).hexdigest())

    def test_repeat_has_unique_archive_and_never_rewrites_user_inputs(self):
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);_,one,_=self.report(p.stdout)
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);_,two,_=self.report(p.stdout)
        self.assertNotEqual(one,two);self.assertEqual(self.inventory(),self.before)

    def test_linked_and_missing_inputs_are_reported_without_following_or_execution(self):
        p=self.root/'scripts/TouchPad.sh';p.unlink();private=self.home/'private';private.write_text('never export this')
        p.symlink_to(private);missing=self.root/'UserConfigs/UserSettings.lua';missing.unlink()
        c=self.invoke();self.assertEqual(c.returncode,0,c.stderr);r,_,blobs=self.report(c.stdout)
        self.assertEqual(r['files']['scripts/TouchPad.sh']['kind'],'symlink');self.assertNotIn('files/scripts/TouchPad.sh',blobs)
        self.assertEqual(r['files']['UserConfigs/UserSettings.lua']['kind'],'absent');self.assertEqual(private.read_text(),'never export this')

    def test_failed_malformed_or_oversized_commands_still_return_truthful_evidence(self):
        for env in [{'CMD_FAIL':'1'},{'BAD_JSON':'1'},{'OVERSIZE':'1'}]:
            p=self.invoke(**env);self.assertEqual(p.returncode,3,p.stdout+p.stderr);r,_,_=self.report(p.stdout)
            self.assertEqual(r['status'],'COLLECTED_WITH_COMMAND_ERRORS');self.assertEqual(self.inventory(),self.before)
            for c in r['commands']:self.assertLessEqual(len(c.get('stdout','').encode())+len(c.get('stderr','').encode()),1048576)
            if 'BAD_JSON' in env:self.assertTrue(next(c for c in r['commands'] if c['argv'][-1]=='devices')['schema_error'])

    def test_owned_legacy_listener_is_identified_but_left_running(self):
        target=self.root/'scripts/Tak0-Per-Window-Switch.sh';target.write_text('#!/bin/bash\nsleep 30\n:\n')
        child=subprocess.Popen(['bash',str(target),'--listener'],env=self.env,start_new_session=True)
        def stop():
            try:os.killpg(child.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            child.wait(timeout=3)
        self.addCleanup(stop)
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);r,_,_=self.report(p.stdout)
        self.assertIsNone(child.poll());matches=r['owned_legacy_listeners']['matches'];self.assertTrue(any(v['pid']==child.pid for v in matches),matches)
        self.assertTrue(all(v['script']==str(target.resolve()) for v in matches));self.assertFalse((self.home/'SHOULD_NOT_EXECUTE').exists())

    def test_help_and_untrusted_output_directory_never_modify_configuration(self):
        p=self.invoke('--help');self.assertEqual(p.returncode,0,p.stderr);self.assertFalse((self.home/'calls').exists());self.assertFalse((self.home/'.local').exists())
        outside=self.home/'outside';outside.mkdir();(self.home/'.local').symlink_to(outside,target_is_directory=True)
        p=self.invoke();self.assertEqual(p.returncode,2,p.stderr);self.assertEqual(list(outside.iterdir()),[]);self.assertEqual(self.inventory(),self.before)

    def test_cancellation_drains_only_owned_query_and_preserves_inputs(self):
        child=subprocess.Popen([sys.executable,'-B',str(SCRIPT)],env={**self.env,'STALL':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            deadline=time.monotonic()+5
            while not (self.home/'query-ready').exists() and time.monotonic()<deadline:time.sleep(0.02)
            self.assertTrue((self.home/'query-ready').exists())
            query_pid=int((self.home/'query-ready').read_text());child.send_signal(signal.SIGTERM)
            out,err=child.communicate(timeout=5);self.assertEqual(child.returncode,130,out+err)
            with self.assertRaises(ProcessLookupError):os.kill(query_pid,0)
            self.assertEqual(self.inventory(),self.before);self.assertFalse((self.home/'SHOULD_NOT_EXECUTE').exists())
        finally:
            if child.poll() is None:child.kill();child.wait(timeout=3)


if __name__=='__main__':unittest.main(verbosity=2)
