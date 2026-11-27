"""Actual Bash, real jq/ln/files; explicit fake graphical providers only."""
import base64
import json
import os
from pathlib import Path
import subprocess
import signal
import time
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];SCRIPT=ROOT/'config/hypr/scripts/ScreenShot.sh'
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a/YQAAAAASUVORK5CYII=')


class Capture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir();self.calls=self.home/'calls';self.dir=self.home/'Pictures/screenshots';self.dir.mkdir(parents=True);self.sentinel=self.dir/'existing screenshot.png';self.sentinel.write_bytes(b'keep original');self.clipboard=self.home/'clipboard';self.clipboard.write_bytes(b'previous clipboard')
        helper=self.bin/'fake';helper.write_text('''#!/usr/bin/python3
import os,sys,json,base64
from pathlib import Path
name=Path(sys.argv[0]).name
with open(os.environ['CALLS'],'a') as f:f.write(json.dumps([name,*sys.argv[1:]])+'\\n')
if name=='grim':
 if not os.environ.get('EMPTY'):Path(sys.argv[-1]).write_bytes(base64.b64decode(os.environ['PNG']))
 if os.environ.get('HANG'):
  import time;time.sleep(30)
 raise SystemExit(int(os.environ.get('GRIM_RC','0')))
if name=='wl-copy':
 data=sys.stdin.buffer.read()
 if not os.environ.get('COPY_RC'):Path(os.environ['CLIPBOARD']).write_bytes(data)
 raise SystemExit(int(os.environ.get('COPY_RC','0')))
if name=='hyprctl':print(os.environ.get('WINDOW','{}'))
if name=='slurp':
 print(os.environ.get('GEOMETRY','10,20 30x40'))
 raise SystemExit(int(os.environ.get('SLURP_RC','0')))
if name=='notify-send':
 if '-A' in sys.argv:print(os.environ.get('ACTION',''))
 raise SystemExit(int(os.environ.get('NOTIFY_RC','0')))
if name=='timeout':
 import subprocess
 raise SystemExit(subprocess.run(sys.argv[2:]).returncode)
if name=='swappy':
 Path(os.environ['EDITOR_CAPTURE']).write_bytes(Path(sys.argv[-1]).read_bytes())
 raise SystemExit(int(os.environ.get('SWAPPY_RC','0')))
''');compile(helper.read_text(),str(helper),'exec');helper.chmod(0o755)
        for name in ['grim','wl-copy','hyprctl','slurp','notify-send','sleep','timeout','swappy','xdg-open']:(self.bin/name).symlink_to('fake')
        sound=self.home/'.config/hypr/scripts/Sounds.sh';sound.parent.mkdir(parents=True);sound.symlink_to(helper)
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':'+os.environ['PATH'],'CALLS':str(self.calls),'PNG':base64.b64encode(PNG).decode(),'CLIPBOARD':str(self.clipboard),'EDITOR_CAPTURE':str(self.home/'editor-input'),'WINDOW':json.dumps(dict(at=[-20,4],size=[30,40],**{'class':'bad/app ../../name'}))}
    def invoke(self,mode,**extra):return subprocess.run(['/bin/bash',str(SCRIPT),mode],env={**self.env,**extra},capture_output=True,text=True,timeout=8)
    def log(self):return [json.loads(x) for x in self.calls.read_text().splitlines()] if self.calls.exists() else []
    def captures(self):return [p for p in self.dir.iterdir() if p!=self.sentinel]
    def assert_preserved(self):self.assertEqual(self.sentinel.read_bytes(),b'keep original');self.assertFalse(list(self.dir.glob('.screenshot.*')))
    def test_area_creates_exact_directory_and_preserves_old_captures(self):
        self.sentinel.unlink()
        self.dir.rmdir()
        self.dir.parent.rmdir()
        for old in (self.home/'Screenshots', self.home/'Pictures/Screenshots'):
            old.mkdir(parents=True)
            (old/'old.png').write_bytes(b'old capture')
        result = self.invoke('--area')
        self.assertEqual(result.returncode, 0, result.stderr)
        capture, = self.captures()
        self.assertEqual(capture.read_bytes(), PNG)
        self.assertEqual(self.clipboard.read_bytes(), PNG)
        for old in (self.home/'Screenshots', self.home/'Pictures/Screenshots'):
            self.assertEqual(list(old.iterdir()), [old/'old.png'])
            self.assertEqual((old/'old.png').read_bytes(), b'old capture')

    def test_all_seven_modes_preserve_their_capture_and_clipboard_contracts(self):
        for mode in ['--now','--in5','--in10','--win','--active','--area','--swappy']:
            with self.subTest(mode=mode):
                before=set(self.captures());self.clipboard.write_bytes(b'previous clipboard');self.calls.unlink(missing_ok=True);p=self.invoke(mode);self.assertEqual(p.returncode,0,p.stderr);new=set(self.captures())-before
                self.assertEqual(len(new),0 if mode=='--swappy' else 1)
                if new:self.assertEqual(next(iter(new)).read_bytes(),PNG);self.assertEqual(next(iter(new)).stat().st_mode&0o777,0o600)
                self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard' if mode=='--active' else PNG)
                calls=self.log();self.assertIn(['Sounds.sh','--screenshot'],calls)
                copies = [call for call in calls if call[0] == 'wl-copy']
                self.assertEqual(copies, [] if mode == '--active' else [['wl-copy', '--type', 'image/png']])
                self.assertEqual(sum(c[0]=='sleep' for c in calls),5 if mode=='--in5' else 10 if mode=='--in10' else 0)
                if mode in ['--active','--win']:self.assertEqual(next(c for c in calls if c[0]=='grim')[1:3],['-g','-20,4 30x40'])
                self.assert_preserved()
    def test_cancelled_or_empty_area_preserves_clipboard_and_all_files(self):
        for mode in ['--area','--swappy']:
            for values in [dict(SLURP_RC='1'),dict(GEOMETRY='')]:
                with self.subTest(mode=mode,values=values):
                    self.calls.unlink(missing_ok=True);p=self.invoke(mode,**values);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.captures(),[]);self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assertFalse(any(c[0] in ['grim','wl-copy'] for c in self.log()));self.assert_preserved()
    def test_failed_or_empty_capture_never_publishes_or_touches_clipboard(self):
        for values in [dict(GRIM_RC='9'),dict(EMPTY='1')]:
            self.calls.unlink(missing_ok=True);p=self.invoke('--now',**values);self.assertNotEqual(p.returncode,0);self.assertEqual(self.captures(),[]);self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assertFalse(any(c[0]=='wl-copy' for c in self.log()));self.assert_preserved()
    def test_clipboard_failure_retains_capture_and_failing_status_including_swappy(self):
        for mode in ['--now','--swappy']:
            before=set(self.captures());p=self.invoke(mode,COPY_RC='8');self.assertNotEqual(p.returncode,0);new=set(self.captures())-before;self.assertEqual(len(new),1);self.assertEqual(next(iter(new)).read_bytes(),PNG);self.assertIn('clipboard copy failed',p.stderr);self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assert_preserved()
    def test_invalid_active_geometry_never_captures_the_wrong_target(self):
        for window in ['{}','null','{"at":[1,2],"size":[0,30]}','{"at":[1,2],"size":[30]}','{"at":[1.5,2],"size":[30,40]}','malformed']:
            self.calls.unlink(missing_ok=True);p=self.invoke('--active',WINDOW=window);self.assertNotEqual(p.returncode,0);self.assertFalse(any(c[0] in ['grim','wl-copy'] for c in self.log()));self.assertEqual(self.captures(),[]);self.assert_preserved()
    def test_notification_failure_does_not_turn_a_saved_copy_into_failure(self):
        p=self.invoke('--now',NOTIFY_RC='1');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.clipboard.read_bytes(),PNG);self.assertEqual(len(self.captures()),1);self.assert_preserved()
    def test_notification_delete_removes_only_the_capture_from_this_invocation(self):
        p=self.invoke('--now',ACTION='action2');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.captures(),[]);self.assertEqual(self.clipboard.read_bytes(),PNG);self.assert_preserved()
    def test_swappy_editor_receives_live_private_image_and_it_is_cleaned_afterwards(self):
        p=self.invoke('--swappy',ACTION='action1');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual((self.home/'editor-input').read_bytes(),PNG);self.assertEqual(self.captures(),[]);self.assert_preserved()
    def test_active_application_name_cannot_escape_output_directory(self):
        p=self.invoke('--active');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(len(self.captures()),1);self.assertNotIn('/',self.captures()[0].name);self.assert_preserved()
    def test_publication_collision_preserves_existing_file_and_clipboard(self):
        date=self.bin/'date';date.write_text('#!/bin/sh\nprintf "%s\\n" "01-Jan_00-00-00"\n');date.chmod(0o755)
        temporary=self.dir/'.screenshot.FIXED1';helper=self.bin/'mktemp';helper.write_text('#!/usr/bin/python3\nimport os\np=os.environ["FIXED_TEMP"]\nfd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd);print(p)\n');helper.chmod(0o755)
        collision=self.dir/'Screenshot_01-Jan_00-00-00_FIXED1.png';collision.write_bytes(b'keep collision')
        p=self.invoke('--now',FIXED_TEMP=str(temporary));self.assertNotEqual(p.returncode,0);self.assertEqual(collision.read_bytes(),b'keep collision');self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assert_preserved()
    def test_notification_open_preserves_saved_file_and_passes_one_quoted_path(self):
        p=self.invoke('--now',ACTION='action1');self.assertEqual(p.returncode,0,p.stderr)
        deadline=time.monotonic()+2
        while not any(c[0]=='xdg-open' for c in self.log()) and time.monotonic()<deadline:time.sleep(.01)
        open_call=next(c for c in self.log() if c[0]=='xdg-open');self.assertEqual(len(open_call),2);self.assertEqual(Path(open_call[1]).read_bytes(),PNG);self.assert_preserved()
    def test_missing_capture_provider_refuses_before_any_file_or_clipboard_change(self):
        (self.bin/'grim').unlink();p=self.invoke('--now',PATH=str(self.bin));self.assertEqual(p.returncode,127,p.stderr);self.assertEqual(self.captures(),[]);self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assert_preserved()
    def test_termination_during_capture_cleans_only_owned_temporary(self):
        p=subprocess.Popen(['/bin/bash',str(SCRIPT),'--now'],env={**self.env,'HANG':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        try:
            deadline=time.monotonic()+2
            while not list(self.dir.glob('.screenshot.*')) and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(list(self.dir.glob('.screenshot.*')));os.killpg(p.pid,signal.SIGTERM);out,err=p.communicate(timeout=3);self.assertEqual(p.returncode,143,err);self.assertEqual(self.captures(),[]);self.assertEqual(self.clipboard.read_bytes(),b'previous clipboard');self.assert_preserved()
        finally:
            if p.poll() is None:os.killpg(p.pid,signal.SIGKILL);p.communicate(timeout=3)
    def test_help_and_invalid_options_never_query_or_capture(self):
        p=self.invoke('--help');self.assertEqual(p.returncode,0);self.assertIn('Common commands:',p.stdout);self.assertIn('~/Pictures/screenshots',p.stdout);p=self.invoke('--unknown');self.assertEqual(p.returncode,2);self.assertEqual(self.log(),[]);self.assertEqual(self.captures(),[])


if __name__=='__main__':unittest.main(verbosity=2)
