"""Public volume/sound CLIs with isolated audio and filesystem adapters."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
PAMIXER=r'''#!/usr/bin/env python3
import json,os,sys,time
from pathlib import Path
h=Path(os.environ['HOME']);a=sys.argv[1:]
with (h/'calls').open('a') as f:f.write(json.dumps(['pamixer',*a])+'\n')
source='--default-source' in a;name='mic' if source else 'speaker';p=h/(name+'-state')
s=json.loads(p.read_text()) if p.exists() else {'level':50,'muted':False}
if '--get-mute' in a:
 if os.environ.get('READ_FAIL') or (h/'readback-fail').exists():sys.exit(4)
 print(os.environ.get('BAD_MUTE','true' if s['muted'] else 'false'))
elif '--get-volume' in a:
 if os.environ.get('READ_FAIL') or (h/'readback-fail').exists():sys.exit(4)
 print(os.environ.get('BAD_LEVEL',str(s['level'])))
else:
 if os.environ.get('ACTION_FAIL'):sys.exit(7)
 if os.environ.get('ACTION_DELAY'):time.sleep(float(os.environ['ACTION_DELAY']))
 if '-m' in a:s['muted']=True
 elif '-u' in a:s['muted']=False
 elif '-i' in a:
  s['level']+=int(a[a.index('-i')+1])
 elif '-d' in a:s['level']=max(0,s['level']-int(a[a.index('-d')+1]))
 else:sys.exit(9)
 if any(v in a for v in ['-i','-d']) and '--allow-boost' not in a:s['level']=min(100,s['level'])
 if '--set-limit' in a:s['level']=min(s['level'],int(a[a.index('--set-limit')+1]))
 temporary=p.with_suffix('.tmp');temporary.write_text(json.dumps(s));temporary.replace(p)
 if os.environ.get('READBACK_FAIL'):(h/'readback-fail').touch()
'''
PLAYER=r'''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
with (Path(os.environ['HOME'])/'calls').open('a') as f:f.write(json.dumps([name,*sys.argv[1:]])+'\n')
sys.exit(7 if name in os.environ.get('FAIL_PLAYERS','').split(',') else 0)
'''
NOTIFY=r'''#!/usr/bin/env python3
import json,os,sys,time
from pathlib import Path
with (Path(os.environ['HOME'])/'calls').open('a') as f:f.write(json.dumps(['notify-send',*sys.argv[1:]])+'\n')
if os.environ.get('NOTIFY_STALL'):time.sleep(30)
sys.exit(6 if os.environ.get('NOTIFY_FAIL') else 0)
'''
FIND=r'''#!/usr/bin/env python3
import os,sys
if os.environ.get('FIND_FAIL'):sys.exit(4)
if os.environ.get('FIND_EMPTY'):sys.exit(0)
os.execv(os.environ['REAL_FIND'],[os.environ['REAL_FIND'],*sys.argv[1:]])
'''


class Audio(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="audio user's café ");self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.scripts=self.home/'.config/hypr/scripts';self.scripts.mkdir(parents=True)
        for n in ['Volume.sh','Sounds.sh']:shutil.copy2(ROOT/'config/hypr/scripts'/n,self.scripts/n)
        self.bin=self.home/'bin';self.bin.mkdir();self.runtime=self.home/'runtime';self.runtime.mkdir(mode=0o700)
        for name,raw in [('pamixer',PAMIXER),('notify-send',NOTIFY),('pw-play',PLAYER),('paplay',PLAYER),('aplay',PLAYER),('find',FIND)]:
            p=self.bin/name;p.write_text(raw);p.chmod(0o755)
        self.sound=self.home/'.local/share/sounds/freedesktop/stereo/audio-volume-change.oga';self.sound.parent.mkdir(parents=True);self.sound.touch()
        for n in ['screen-capture.oga','dialog-error.oga']:(self.sound.parent/n).touch()
        self.env=dict(os.environ,HOME=str(self.home),XDG_RUNTIME_DIR=str(self.runtime),PATH=str(self.bin)+':/usr/bin:/bin',REAL_FIND=shutil.which('find'))
        self.state('speaker',50,False);self.state('mic',50,False)
        icons=self.home/'.config/swaync/icons';icons.mkdir(parents=True)
        for n in ['volume-mute','volume-low','volume-mid','volume-high','microphone','microphone-mute']:(icons/(n+'.png')).touch()

    def state(self,name,level,muted): (self.home/(name+'-state')).write_text(json.dumps(dict(level=level,muted=muted)))
    def get_state(self,name):return json.loads((self.home/(name+'-state')).read_text())
    def calls(self):
        p=self.home/'calls';return [json.loads(v) for v in p.read_text().splitlines()] if p.exists() else []
    def clear_calls(self): (self.home/'calls').unlink(missing_ok=True)
    def invoke(self,name,*args,**env):
        return subprocess.run(['bash',str(self.scripts/name),*args],env={**self.env,**env},cwd=self.home,capture_output=True,text=True,timeout=12)
    def configure(self,before,after):
        p=self.scripts/'Sounds.sh';raw=p.read_text();self.assertEqual(raw.count(before),1);p.write_text(raw.replace(before,after))
    def setters(self):return [a for a in self.calls() if a[0]=='pamixer' and any(v in a for v in ['-i','-d','-u','-m'])]

    def test_getters_formats_zero_mute_icons_and_no_side_effects(self):
        for name,flag in [('speaker','--get'),('mic','--get-mic')]:
            for level,muted,expected in [(50,False,'50 %\n'),(0,False,'Muted\n'),(80,True,'Muted\n')]:
                self.state(name,level,muted);p=self.invoke('Volume.sh',flag);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout,expected)
        for level,expected in [(0,'volume-low.png'),(30,'volume-low.png'),(31,'volume-mid.png'),(60,'volume-mid.png'),(61,'volume-high.png')]:
            self.state('speaker',level,False);p=self.invoke('Volume.sh','--get-icon');self.assertEqual(Path(p.stdout.strip()).name,expected)
        self.state('mic',0,False);self.assertTrue(self.invoke('Volume.sh','--get-mic-icon').stdout.strip().endswith('microphone-mute.png'))
        self.assertEqual(self.setters(),[]);self.assertFalse(any(a[0] in ['notify-send','pw-play','paplay','aplay'] for a in self.calls()))
        self.assertFalse((self.runtime/'hypr-volume').exists())

    def test_all_steps_speaker_boost_ceiling_and_mic_source_are_preserved(self):
        for flag,name,start,expected in [('--inc','speaker',50,55),('--inc-precise','speaker',50,51),('--dec','speaker',50,45),('--dec-precise','speaker',50,49),('--inc','speaker',149,150),('--mic-inc','mic',50,55),('--mic-dec','mic',50,45)]:
            self.state(name,start,False);self.clear_calls();p=self.invoke('Volume.sh',flag);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.get_state(name)['level'],expected)
            commands=self.setters();self.assertEqual(len(commands),1)
            self.assertEqual('--default-source' in commands[0],name=='mic')
            if flag.startswith('--inc'):self.assertEqual(commands[0][-3:],['--allow-boost','--set-limit','150'])

    def test_muted_steps_only_unmute_without_step_or_feedback_sound(self):
        for flag,name in [('--inc','speaker'),('--dec','speaker'),('--mic-inc','mic'),('--mic-dec','mic')]:
            self.state(name,50,True);self.clear_calls();p=self.invoke('Volume.sh',flag);self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(self.get_state(name),{'level':50,'muted':False});self.assertEqual(self.setters()[0][-1],'-u')
            self.assertFalse(any(a[0] in ['pw-play','paplay','aplay'] for a in self.calls()))

    def test_boosted_decrease_preserves_requested_step_instead_of_dropping_to100(self):
        for flag,name,expected in [('--dec','speaker',145),('--dec-precise','speaker',149),('--mic-dec','mic',145)]:
            self.state(name,150,False);p=self.invoke('Volume.sh',flag);self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(self.get_state(name)['level'],expected)

    def test_toggles_are_serialized_and_do_not_leave_status_file_drift(self):
        argv=['bash',str(self.scripts/'Volume.sh'),'--toggle'];env={**self.env,'ACTION_DELAY':'0.1'}
        first=subprocess.Popen(argv,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        second=subprocess.Popen(argv,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        for p in [first,second]:
            out,err=p.communicate(timeout=10);self.assertEqual(p.returncode,0,out+err)
        self.assertEqual(self.get_state('speaker')['muted'],False);self.assertEqual([a[-1] for a in self.setters()],['-m','-u'])
        p=self.invoke('Volume.sh','--toggle-mic');self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(self.get_state('mic')['muted'])
        self.assertEqual((self.runtime/'hypr-volume/control.lock').read_bytes(),b'')

    def test_failed_queries_invalid_types_and_actions_cannot_notify_or_play(self):
        for env in [{'READ_FAIL':'1'},{'BAD_MUTE':'unknown'},{'BAD_LEVEL':'not numeric'},{'ACTION_FAIL':'1'}]:
            self.clear_calls();p=self.invoke('Volume.sh','--inc' if 'BAD_LEVEL' not in env else '--get',**env);self.assertNotEqual(p.returncode,0,p.stderr)
            self.assertFalse(any(a[0] in ['notify-send','pw-play','paplay','aplay'] for a in self.calls()))
        self.assertEqual(self.get_state('speaker'),{'level':50,'muted':False})

    def test_readback_failure_keeps_actual_action_without_false_feedback(self):
        p=self.invoke('Volume.sh','--inc',READBACK_FAIL='1');self.assertEqual(p.returncode,3,p.stderr);self.assertEqual(self.get_state('speaker')['level'],55)
        self.assertEqual(len(self.setters()),1);self.assertFalse(any(a[0] in ['notify-send','pw-play','paplay','aplay'] for a in self.calls()))

    def test_notify_and_sound_failure_do_not_repeat_or_mask_volume_change(self):
        for env in [{'NOTIFY_FAIL':'1'},{'FAIL_PLAYERS':'pw-play,paplay,aplay'},{'FIND_EMPTY':'1'}]:
            self.clear_calls();self.state('speaker',50,False);p=self.invoke('Volume.sh','--inc',**env);self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(self.get_state('speaker')['level'],55);self.assertEqual(len(self.setters()),1)
        self.clear_calls();p=self.invoke('Volume.sh','--inc',NOTIFY_FAIL='1');self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(any(a[0]=='pw-play' for a in self.calls()))

    def test_symlink_launcher_keeps_canonical_sound_feedback(self):
        directory=self.home/'.local/bin';directory.mkdir(parents=True);link=directory/'volume';link.symlink_to(self.scripts/'Volume.sh')
        p=subprocess.run(['bash',str(link),'--inc'],env=self.env,cwd=self.home,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.get_state('speaker')['level'],55)
        self.assertTrue(any(a[0]=='pw-play' for a in self.calls()))

    def test_notification_timeout_keeps_volume_result_and_feedback_sound(self):
        p=self.invoke('Volume.sh','--inc',NOTIFY_STALL='1');self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.get_state('speaker')['level'],55);self.assertEqual(len(self.setters()),1)
        self.assertTrue(any(a[0]=='pw-play' for a in self.calls()))

    def test_busy_lock_and_linked_lock_refuse_before_audio_action(self):
        d=self.runtime/'hypr-volume';d.mkdir(mode=0o700);lock=d/'control.lock';lock.touch(mode=0o600)
        with lock.open() as held:
            fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB);p=self.invoke('Volume.sh','--inc');self.assertEqual(p.returncode,1,p.stderr)
        self.assertEqual(self.setters(),[]);lock.unlink();target=self.home/'user-file';target.write_text('preserved')
        lock.symlink_to(target);p=self.invoke('Volume.sh','--inc');self.assertEqual(p.returncode,1,p.stderr);self.assertEqual(target.read_text(),'preserved');self.assertEqual(self.setters(),[])

    def test_sound_resolution_never_plays_and_all_actions_keep_file_identity(self):
        for flag,name in [('--volume','audio-volume-change.oga'),('--screenshot','screen-capture.oga'),('--error','dialog-error.oga')]:
            p=self.invoke('Sounds.sh','--resolve',flag);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(Path(p.stdout.strip()).name,name);self.assertEqual(self.calls(),[])
            p=self.invoke('Sounds.sh',flag);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.calls()[-1],['pw-play',str(self.sound.parent/name)]);self.clear_calls()

    def test_theme_multiple_inheritance_cycle_and_literal_untrusted_name(self):
        self.configure('theme="freedesktop"','theme="User theme"');base=self.home/'.local/share/sounds'
        for name in ['User theme','Empty parent','Actual parent']:(base/name).mkdir()
        (base/'User theme/index.theme').write_text('[Sound Theme]\nInherits= Empty parent, Actual parent\n')
        (base/'Empty parent/index.theme').write_text('[Sound Theme]\nInherits=User theme\n')
        target=base/'Actual parent/stereo/audio-volume-change.oga';target.parent.mkdir();target.touch()
        p=self.invoke('Sounds.sh','--resolve','--volume');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(Path(p.stdout.strip()),target)
        (base/'User theme/index.theme').write_text('[Sound Theme]\nInherits=oops$(touch SENTINEL), Actual parent\n')
        p=self.invoke('Sounds.sh','--resolve','--volume');self.assertEqual(p.returncode,0,p.stderr);self.assertFalse((self.home/'SENTINEL').exists())

    def test_global_and_category_mute_settings_and_player_fallback(self):
        self.configure('muteVolume=false','muteVolume=true');p=self.invoke('Sounds.sh','--volume');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.calls(),[])
        p=self.invoke('Sounds.sh','--screenshot',FAIL_PLAYERS='pw-play');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual([a[0] for a in self.calls()],['pw-play','paplay']);self.clear_calls()
        self.configure('muteScreenshots=false','muteScreenshots=true');self.assertEqual(self.invoke('Sounds.sh','--error').returncode,0);self.assertEqual(self.calls(),[])
        self.configure('mute=false','mute=true');self.assertEqual(self.invoke('Sounds.sh','--screenshot').returncode,0);self.assertEqual(self.calls(),[])

    def test_user_theme_inheritance_precedes_system_copy_and_default_fallback_survives(self):
        # Redirect only the system filesystem root in this fixture; the lookup
        # algorithm and executable entrypoint remain the real shipped code.
        self.configure('if [[ -d /run/current-system/sw/share/sounds ]]; then systemDIR=/run/current-system/sw/share/sounds; else systemDIR=/usr/share/sounds; fi','systemDIR="$HOME/test-system-sounds"')
        self.configure('theme="freedesktop"','theme="Priority theme"')
        user=self.home/'.local/share/sounds';system=self.home/'test-system-sounds'
        (user/'Priority theme').mkdir();(user/'Priority theme/index.theme').write_text('[Sound Theme]\nInherits=Parent\n')
        parent=user/'Parent/stereo/audio-volume-change.oga';parent.parent.mkdir(parents=True);parent.touch()
        shadow=system/'Priority theme/stereo/audio-volume-change.oga';shadow.parent.mkdir(parents=True);shadow.touch()
        p=self.invoke('Sounds.sh','--resolve','--volume');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(Path(p.stdout.strip()),parent)
        self.configure('theme="Priority theme"','theme="Missing theme"');self.sound.unlink()
        fallback=system/'freedesktop/stereo/audio-volume-change.oga';fallback.parent.mkdir(parents=True);fallback.touch()
        p=self.invoke('Sounds.sh','--resolve','--volume');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(Path(p.stdout.strip()),fallback)

    def test_missing_assets_search_failure_and_no_players_are_honest(self):
        for env in [{'FIND_EMPTY':'1'},{'FIND_FAIL':'1'},{'FAIL_PLAYERS':'pw-play,paplay,aplay'}]:
            p=self.invoke('Sounds.sh','--volume',**env);self.assertEqual(p.returncode,1,p.stderr)

    def test_help_and_legacy_volume_default_have_no_write_or_audio_effect(self):
        for name in ['Volume.sh','Sounds.sh']:
            p=self.invoke(name,'--help');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout);self.assertEqual(self.calls(),[])
        self.assertEqual(self.invoke('Volume.sh','legacy-status').stdout,'50 %\n');self.assertEqual(self.setters(),[])


if __name__=='__main__':unittest.main(verbosity=2)
