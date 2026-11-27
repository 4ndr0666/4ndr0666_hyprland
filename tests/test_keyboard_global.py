"""Exercise the real status/switch entrypoint against a stateful IPC provider."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(os.environ.get('KEYBOARD_GLOBAL_ARTIFACT',str(ROOT/'config/hypr/scripts/KeyboardLayout.sh')))
FAKE=r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(a)+'\n')
data=json.loads((h/'devices').read_text())
if a in [['devices','-j'],['-j','devices']]:
 if os.environ.get('STALL_QUERY'):
  import time
  time.sleep(30)
 if os.environ.get('HUGE_QUERY'):print('x'*2000000);sys.exit(0)
 if os.environ.get('BAD_JSON'):print('not JSON')
 else:print(json.dumps(data))
elif a[0]=='switchxkblayout':
 if os.environ.get('BAD_REPLY'):print('layout idx out of range');sys.exit(0)
 if os.environ.get('FAIL_SWITCH'):print('unavailable',file=sys.stderr);sys.exit(8)
 if not os.environ.get('BAD_READBACK'):
  for k in data['keyboards']:
   if k['name']==a[1]:k['active_layout_index']=int(a[2])
  (h/'devices').write_text(json.dumps(data))
 print('ok')
else:print('FORBIDDEN');sys.exit(90)
'''

def keyboard(name='main',layout='us,de',variant=',',index=0,main=True):
    return dict(name=name,layout=layout,variant=variant,active_layout_index=index,main=main)

class KeyboardGlobal(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='kbglobal-');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir()
        self.runtime=self.home/'run';self.runtime.mkdir(mode=0o700)
        self.env=dict(os.environ,HOME=str(self.home),XDG_STATE_HOME=str(self.home/'.local/state'),XDG_RUNTIME_DIR=str(self.runtime),HYPRLAND_INSTANCE_SIGNATURE='fixture_123',PATH=str(self.bin)+':/usr/bin:/bin')
        p=self.bin/'hyprctl';p.write_text(FAKE);p.chmod(0o755)
        p=self.bin/'notify-send';p.write_text('#!/bin/sh\nexit 9\n');p.chmod(0o755)
        self.put([keyboard()])
    def put(self,ks): (self.home/'devices').write_text(json.dumps({'keyboards':ks}))
    def call(self,*args,**env):return subprocess.run(['bash',str(SCRIPT),*args],env={**self.env,**env},capture_output=True,text=True,timeout=15)
    def calls(self):return [json.loads(v) for v in (self.home/'calls').read_text().splitlines()] if (self.home/'calls').exists() else []
    def switches(self):return [v for v in self.calls() if v[0]=='switchxkblayout']
    def test_status_uses_main_and_variant_without_mutation(self):
        self.put([keyboard('power','us','',main=False),keyboard('main','us,de',',nodeadkeys',1)])
        p=self.call('status');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout,'de(nodeadkeys)\n');self.assertFalse(self.switches())
    def test_native_four_us_devices_are_no_change_without_dispatch(self):
        self.put([keyboard('logitech-k360','us',''),keyboard('power-button','us','',main=False),keyboard('power-button-1','us','',main=False),keyboard('ydotoold-virtual-device','us','',main=False)])
        p=self.call('switch');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('NO_CHANGE',p.stdout);self.assertFalse(self.switches())
    def test_global_pair_maps_to_each_device_index_and_preserves_whole_names(self):
        self.put([keyboard(),keyboard("user's café keyboard",'de,us',',',1,False),keyboard('power','us','',main=False)])
        p=self.call('switch');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.switches(),[['switchxkblayout','main','1'],['switchxkblayout',"user's café keyboard",'0']]);self.assertIn('Skipping',p.stdout);self.assertIn('APPLIED',p.stdout)
    def test_ignored_device_is_not_parsed_or_switched_and_variant_identity_matters(self):
        self.put([keyboard('main','us,us',',dvorak'),dict(name='Bluetooth Speaker',layout=None),dict(name='Other Device\n  Name',layout=None),dict(name='Other Device \n  Name',layout=None),keyboard('other','us,us','dvorak,',1,False)])
        p=self.call('switch');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.switches(),[['switchxkblayout','main','1'],['switchxkblayout','other','0']])
    def test_exit_zero_error_reply_is_failure_no_success_or_later_mutations(self):
        self.put([keyboard(),keyboard('other',main=False)])
        p=self.call('switch',BAD_REPLY='1');self.assertEqual(p.returncode,1);self.assertIn('PARTIAL_OR_UNKNOWN',p.stderr);self.assertNotIn('APPLIED',p.stdout);self.assertEqual(len(self.switches()),1)
    def test_process_failure_and_bad_readback_are_truthful_failures(self):
        for setting in ['FAIL_SWITCH','BAD_READBACK']:
            with self.subTest(setting=setting):
                self.put([keyboard()]);p=self.call('switch',**{setting:'1'});self.assertEqual(p.returncode,1);self.assertIn('PARTIAL_OR_UNKNOWN',p.stderr);self.assertNotIn('APPLIED',p.stdout)
    def test_malformed_or_invalid_snapshot_refuses_before_mutation(self):
        cases=[[],[keyboard(index=None)],[keyboard(index=True)],[keyboard(index=2)],[keyboard(layout='')],[keyboard(),keyboard()]]
        for ks in cases:
            with self.subTest(ks=ks):self.put(ks);p=self.call('switch');self.assertEqual(p.returncode,1);self.assertFalse(self.switches())
        self.put([keyboard()]);p=self.call('status',BAD_JSON='1');self.assertEqual(p.returncode,1);self.assertFalse(self.switches())
    def test_invalid_usage_and_help_do_not_query_devices(self):
        for args,code in [((),2),(('nonsense',),2),(('status','extra'),2),(('--help',),0)]:
            p=self.call(*args);self.assertEqual(p.returncode,code);self.assertIn('status',p.stdout+p.stderr);self.assertFalse(self.calls())
    def test_switch_lock_refuses_concurrency_and_link_substitution(self):
        path=self.runtime/'gup-keyboard-global-fixture_123.lock'
        with path.open('wb') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);p=self.call('switch');self.assertEqual(p.returncode,1);self.assertFalse(self.switches())
        path.unlink();target=self.home/'private';target.write_text('preserved');path.symlink_to(target)
        p=self.call('switch');self.assertEqual(p.returncode,1);self.assertEqual(target.read_text(),'preserved');self.assertFalse(self.switches())
    def test_no_cache_or_configuration_writes_and_optional_notifier_failure(self):
        cache=self.home/'.cache/kb_layout_per_window';cache.parent.mkdir();cache.write_text('old entry')
        p=self.call('switch');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('APPLIED',p.stdout);self.assertEqual(cache.read_text(),'old entry')
        p=self.call('status');self.assertEqual(p.stdout,'de\n');self.assertEqual(cache.read_text(),'old entry');self.assertFalse((self.home/'.config').exists())
    def test_query_deadline_and_output_limit_refuse_without_layout_mutation(self):
        for setting in ['STALL_QUERY','HUGE_QUERY']:
            with self.subTest(setting=setting):
                p=self.call('status',**{setting:'1'});self.assertEqual(p.returncode,1);self.assertFalse(self.switches())
    def test_notification_deadline_does_not_undo_confirmed_switch(self):
        p=self.bin/'notify-send';p.write_text('#!/usr/bin/python3\nimport time\ntime.sleep(30)\n');p.chmod(0o755)
        p=self.call('switch');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('APPLIED',p.stdout)

if __name__=='__main__':unittest.main(verbosity=2)
