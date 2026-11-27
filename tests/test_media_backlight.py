"""Exercise real public scripts against isolated device/MPRIS adapters."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
DEVICE=r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(['brightnessctl',*a])+'\n')
if os.environ.get('READ_FAIL') and 'set' not in a:sys.exit(4)
if os.environ.get('BAD_SAMPLE') and 'set' not in a:print(os.environ['BAD_SAMPLE']);sys.exit(0)
keyboard='-d' in a and (a[a.index('-d')+1].endswith('::kbd_backlight'))
if not keyboard and 'set' not in a and not ('-c' in a and a[a.index('-c')+1]=='backlight'):
 print('screen must select backlight class',file=sys.stderr);sys.exit(9)
device='laptop::kbd_backlight' if keyboard else 'panel0';kind='leds' if keyboard else 'backlight'
state=h/('keyboard-state' if keyboard else 'screen-state');level=int(state.read_text()) if state.exists() else int(os.environ.get('LEVEL','50'))
if 'set' in a:
 if os.environ.get('SET_FAIL'):sys.exit(7)
 value=a[a.index('set')+1]
 level=min(100,level+30) if value=='+30%' else max(0,level-30) if value=='30%-' else int(value.rstrip('%'))
 if os.environ.get('ROUND_VALUE'):level=int(os.environ['ROUND_VALUE'])
 state.write_text(str(level))
 if os.environ.get('POST_BAD'):print('invalid after-set response');sys.exit(0)
line=f'{device},{kind},{level},{level}%,100'
print(line)
if os.environ.get('MULTI_DEVICE'):print(line.replace(device,device+'-second'))
'''
PLAYER=r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(['playerctl',*a])+'\n')
if a[0] in ['next','previous','play-pause','stop']:
 if os.environ.get('ACTION_FAIL'):sys.exit(7)
elif a==['status']:
 if os.environ.get('STATUS_FAIL'):sys.exit(1)
 print(os.environ.get('PLAYER_STATE','Playing'))
elif a[:1]==['metadata']:
 if os.environ.get('META_FAIL'):sys.exit(1)
 print(os.environ.get('SONG_TITLE',"Track user's café") if a[1]=='title' else os.environ.get('SONG_ARTIST','Artist'))
else:sys.exit(3)
'''
NOTIFY=r'''#!/usr/bin/env python3
import json,os,sys,time
from pathlib import Path
with (Path(os.environ['HOME'])/'calls').open('a') as f:f.write(json.dumps(['notify-send',*sys.argv[1:]])+'\n')
if os.environ.get('NOTIFY_STALL'):time.sleep(30)
sys.exit(6 if os.environ.get('NOTIFY_FAIL') else 0)
'''


class Controls(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="media user's café ");self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.scripts=self.home/'.config/hypr/scripts';self.scripts.mkdir(parents=True)
        for name in ['MediaCtrl.sh','Brightness.sh','BrightnessKbd.sh','Backlight.sh']:
            shutil.copy2(ROOT/'config/hypr/scripts'/name,self.scripts/name)
        self.bin=self.home/'bin';self.bin.mkdir()
        for name,raw in [('brightnessctl',DEVICE),('playerctl',PLAYER),('notify-send',NOTIFY)]:
            p=self.bin/name;p.write_text(raw);p.chmod(0o755)
        self.cwd=self.home/'working dir';self.cwd.mkdir();(self.cwd/'spoof::kbd_backlight').touch()
        self.env=dict(os.environ,HOME=str(self.home),PATH=str(self.bin)+':/usr/bin:/bin')

    def run_script(self,name,*args,**env):
        return subprocess.run(['bash',str(self.scripts/name),*args],env={**self.env,**env},cwd=self.cwd,capture_output=True,text=True,timeout=15)

    def calls(self):
        p=self.home/'calls';return [json.loads(v) for v in p.read_text().splitlines()] if p.exists() else []

    def clear_calls(self): (self.home/'calls').unlink(missing_ok=True)

    def test_get_units_and_no_mutation_and_quoted_keyboard_pattern(self):
        for name,expected in [('Brightness.sh','50\n'),('BrightnessKbd.sh','50%\n')]:
            p=self.run_script(name,'--get');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout,expected)
        calls=self.calls();self.assertFalse(any('set' in c or c[0]=='notify-send' for c in calls))
        self.assertIn(['brightnessctl','-d','*::kbd_backlight','-m'],calls)
        self.assertFalse(any('spoof::kbd_backlight' in c for c in calls))

    def test_screen_steps_clamps_and_actual_quantized_notification(self):
        for action,level,expected in [('--inc','95','100%'),('--dec','7','5%'),('--inc','50','60%')]:
            (self.home/'screen-state').unlink(missing_ok=True);self.clear_calls()
            p=self.run_script('Brightness.sh',action,LEVEL=level,ROUND_VALUE='57');self.assertEqual(p.returncode,0,p.stderr)
            sets=[c for c in self.calls() if 'set' in c];self.assertEqual(sets,[['brightnessctl','-d','panel0','-m','set',expected]])
            notice=[c for c in self.calls() if c[0]=='notify-send'][0];self.assertIn('int:value:57',notice);self.assertEqual(notice[-1],'Brightness: 57%')

    def test_keyboard_steps_and_literal_resolved_target(self):
        for action,value in [('--inc','+30%'),('--dec','30%-')]:
            self.clear_calls();p=self.run_script('BrightnessKbd.sh',action);self.assertEqual(p.returncode,0,p.stderr)
            sets=[c for c in self.calls() if 'set' in c];self.assertEqual(sets,[['brightnessctl','-d','laptop::kbd_backlight','-m','set',value]])

    def test_failed_or_ambiguous_read_cannot_write_or_notify(self):
        for name in ['Brightness.sh','BrightnessKbd.sh']:
            for env in [{'READ_FAIL':'1'},{'MULTI_DEVICE':'1'},{'BAD_SAMPLE':'panel0,backlight,x,50%,100'},{'BAD_SAMPLE':'panel0,backlight,10,101%,100'},{'BAD_SAMPLE':'panel0,backlight,0,0%,0'}]:
                self.clear_calls();p=self.run_script(name,'--inc',**env);self.assertNotEqual(p.returncode,0,p.stdout+p.stderr)
                self.assertFalse(any('set' in c or c[0]=='notify-send' for c in self.calls()))

    def test_failed_set_and_bad_after_response_never_claim_success(self):
        for name in ['Brightness.sh','BrightnessKbd.sh']:
            for env,expected in [({'SET_FAIL':'1'},7),({'POST_BAD':'1'},1)]:
                self.clear_calls();p=self.run_script(name,'--inc',**env);self.assertEqual(p.returncode,expected,p.stderr)
                self.assertFalse(any(c[0]=='notify-send' for c in self.calls()))

    def test_existing_icon_fallback_zero_brightness_and_optional_notification(self):
        directory=self.home/'.config/swaync/icons';directory.mkdir(parents=True);icon=directory/'brightness-20.png';icon.touch()
        p=self.run_script('BrightnessKbd.sh','--dec',LEVEL='0',NOTIFY_FAIL='1');self.assertEqual(p.returncode,0,p.stderr)
        notice=[c for c in self.calls() if c[0]=='notify-send'][0];self.assertIn(str(icon),notice);self.assertIn('int:value:0',notice)

    def test_media_actions_mapping_stop_notice_and_metadata_quoting(self):
        for flag,action in [('--nxt','next'),('--prv','previous'),('--pause','play-pause'),('--stop','stop')]:
            self.clear_calls();p=self.run_script('MediaCtrl.sh',flag,SONG_TITLE="title\nuser's --option");self.assertEqual(p.returncode,0,p.stderr)
            calls=self.calls();self.assertEqual(calls[0],['playerctl',action]);self.assertEqual(sum(c[0]=='playerctl' and c[1]==action for c in calls),1)
            notice=[c for c in calls if c[0]=='notify-send'][0];self.assertIn('--',notice)
            if action=='stop':self.assertEqual(notice[-1],' Stopped')
            else:self.assertEqual(notice[-1],"title\nuser's --option by Artist")

    def test_media_failed_action_no_success_notice_or_metadata_and_original_exit(self):
        for flag in ['--nxt','--prv','--pause','--stop']:
            self.clear_calls();p=self.run_script('MediaCtrl.sh',flag,ACTION_FAIL='1');self.assertEqual(p.returncode,7,p.stderr)
            self.assertEqual(len(self.calls()),1)

    def test_media_notification_metadata_or_status_failure_does_not_retry_action(self):
        for env in [{'NOTIFY_FAIL':'1'},{'META_FAIL':'1'},{'STATUS_FAIL':'1'},{'PLAYER_STATE':'Paused'},{'PLAYER_STATE':'Stopped'}]:
            self.clear_calls();p=self.run_script('MediaCtrl.sh','--nxt',**env);self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(sum(c==['playerctl','next'] for c in self.calls()),1)

    def test_help_never_queries_hardware_or_player_and_legacy_status_default(self):
        for name in ['Brightness.sh','BrightnessKbd.sh','MediaCtrl.sh']:
            p=self.run_script(name,'--help');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout);self.assertEqual(self.calls(),[])
        self.assertEqual(self.run_script('Brightness.sh').stdout,'50\n')
        self.assertEqual(self.run_script('BrightnessKbd.sh','legacy-status').stdout,'50%\n')
        self.clear_calls();p=self.run_script('MediaCtrl.sh','--unknown');self.assertEqual(p.returncode,1);self.assertEqual(self.calls(),[])

    def test_missing_dependency_is_actionable_and_causes_no_provider_calls(self):
        limited=self.home/'minimal-bin';limited.mkdir()
        for name in ['bash','dirname','timeout']:(limited/name).symlink_to(shutil.which(name))
        for name in ['Brightness.sh','BrightnessKbd.sh','MediaCtrl.sh']:
            p=self.run_script(name,'--inc' if name!='MediaCtrl.sh' else '--nxt',PATH=str(limited))
            self.assertEqual(p.returncode,127,p.stderr);self.assertIn('is missing',p.stderr);self.assertEqual(self.calls(),[])

    def test_optional_notification_timeout_cannot_hang_media_or_backlight(self):
        for name,flag in [('MediaCtrl.sh','--nxt'),('Brightness.sh','--inc')]:
            self.clear_calls();p=self.run_script(name,flag,NOTIFY_STALL='1');self.assertEqual(p.returncode,0,p.stderr)
            calls=self.calls();self.assertEqual(sum(c[0]=='notify-send' for c in calls),1)
            if name=='MediaCtrl.sh':self.assertEqual(sum(c==['playerctl','next'] for c in calls),1)
            else:self.assertEqual(sum('set' in c for c in calls),1)


if __name__=='__main__':unittest.main(verbosity=2)
