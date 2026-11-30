"""Exact picker calls and PIDfd ownership; providers inert except our explicit dummy child."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import signal
import re
import time
import subprocess
import tempfile
import types
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1];SCRIPT=ROOT/'config/hypr/UserScripts/WallpaperSelect.sh';BASH=shutil.which('bash')
CODE=SCRIPT.read_text().split("<<'PY_OWNER'",1)[1].split("\n",1)[1].split('\nPY_OWNER',1)[0]
PROVIDER=r'''#!/usr/bin/python3
import json,os,sys,time
from pathlib import Path
name=Path(sys.argv[0]).name;args=sys.argv[1:];home=Path(os.environ['HOME'])
with (home/'calls').open('a') as f:f.write(json.dumps([name,*args])+'\n')
if os.environ.get('FAIL')==name:sys.exit(23)
if name=='hyprctl':print(json.dumps([dict(name='fixture-output',focused=True,height=1080,scale=1)]*int(os.environ.get('FOCUSED','1'))))
elif name=='rofi':(home/'menu').write_bytes(sys.stdin.buffer.read());print(os.environ.get('ROW','1'));sys.exit(int(os.environ.get('MENU_RC','0')))
elif name=='python3':(home/'owner-code').write_text(sys.stdin.read())
elif name in ['magick','ffmpeg']:Path(args[-1]).write_bytes(b'preview')
elif name=='mpvpaper':
 (home/'video-pid').write_text(str(os.getpid()));deadline=time.monotonic()+10
 while not (home/'video-release').exists() and time.monotonic()<deadline:time.sleep(.01)
'''


class Picker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.libc=ctypes.CDLL(None);old=ctypes.c_int();assert cls.libc.prctl(37,ctypes.byref(old),0,0,0)==0;cls.previous_subreaper=old.value;assert cls.libc.prctl(36,1,0,0,0)==0
    @classmethod
    def tearDownClass(cls):cls.libc.prctl(36,cls.previous_subreaper,0,0,0)
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name);self.home=self.base/"home user's";self.home.mkdir();self.wall=self.home/'Wallpapers';self.wall.mkdir();self.bin=self.base/'bin';self.bin.mkdir();self.runtime=self.base/'runtime';self.runtime.mkdir(mode=0o700);self.tmp=self.base/'tmp';self.tmp.mkdir()
        theme=self.home/'.config/rofi/config-wallpaper.rasi';theme.parent.mkdir(parents=True);theme.write_text('/* fixture */')
        for name in ['rofi','hyprctl','python3','magick','ffmpeg','mpvpaper','notify-send','awww']:
            p=self.bin/name;p.write_text(PROVIDER);p.chmod(0o755)
        for name in ['WallustAwww.sh','Refresh.sh']:
            p=self.home/'.config/hypr/scripts'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(PROVIDER);p.chmod(0o755)
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':/usr/bin:/bin','TMPDIR':str(self.tmp),'XDG_RUNTIME_DIR':str(self.runtime),'HYPRLAND_INSTANCE_SIGNATURE':'fixture_123','WAYLAND_DISPLAY':'wayland-fixture'};self.video_pid=None;self.addCleanup(self.cleanup_video)
    def file(self,name,raw=b'fixture'):
        p=self.wall/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return p
    def cleanup_video(self):
        if self.video_pid is not None:
            (self.home/'video-release').touch()
            try:os.waitpid(self.video_pid,0)
            except ChildProcessError:pass
    def invoke(self,*args,**env):
        p=subprocess.run([BASH,str(SCRIPT),*args],capture_output=True,text=True,env={**self.env,**env},timeout=10)
        match=re.search(r'client started \(pid ([0-9]+)\)',p.stdout)
        if match:self.video_pid=int(match[1])
        return p
    def calls(self):return [json.loads(s) for s in (self.home/'calls').read_text().splitlines()] if (self.home/'calls').exists() else []
    def test_exact_indices_preserve_duplicate_basenames_quotes_globs_and_unicode(self):
        names=['a/same.png',"b/same.png","quoted 'pic [1] ä.png"]
        for name in names:self.file(name)
        paths=sorted(str(p) for p in self.wall.rglob('*.png'))
        for i,path in enumerate(paths,1):
            (self.home/'calls').unlink(missing_ok=True);p=self.invoke(ROW=str(i));self.assertEqual(p.returncode,0,p.stderr);calls=self.calls();image=next(r for r in calls if r[:2]==['awww','img']);self.assertEqual(image[2:5],['-o','fixture-output',path]);self.assertIn(['WallustAwww.sh',path],calls);self.assertLess(next(i for i,r in enumerate(calls) if r[0]=='python3'),calls.index(image));self.assertIn('element-icon{size:21.6%;}',next(r for r in calls if r[0]=='rofi'));self.assertEqual(sum(r[0]=='hyprctl' for r in calls),1);self.assertFalse(list(self.tmp.iterdir()))
    def test_external_image_and_standalone_directory_refresh(self):
        image = self.file("folder/a 'quoted'.gif", b'GIF89a' + b'\0' * 32)
        result = self.invoke('--set-image', str(image))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(['WallustAwww.sh', str(image)], self.calls())
        self.assertEqual(next(row for row in self.calls() if row[:2] == ['awww', 'img'])[2], str(image))
        self.assertFalse((self.wall/'bg').exists())
        installed = self.home/'.config/hypr/UserScripts/WallpaperSelect.sh'
        installed.parent.mkdir()
        shutil.copy2(SCRIPT, installed)
        launcher = ROOT/'config/4ndr0tools/dispatch/setbg'
        result = subprocess.run(
            [str(launcher), '-s', str(image.parent)], env=self.env,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.wall/'bg').resolve(), image)
        self.assertEqual(self.calls().count(['WallustAwww.sh', str(image)]), 2)
        self.assertEqual(self.calls().count(['Refresh.sh']), 2)
        self.assertFalse(any(row[0] in ('rofi', 'hyprctl') for row in self.calls()))

    def test_invalid_external_payload_does_not_probe_owner(self):
        bad = self.file('fake.png', b'plain text')
        result = self.invoke('--set-image', str(bad))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Expected an image file', result.stderr)
        self.assertEqual(self.calls(), [])

    def test_empty_scan_and_reserved_newline_row_never_apply(self):
        p=self.invoke();self.assertEqual(p.returncode,1);self.assertIn('No supported wallpapers',p.stderr);self.assertFalse(any(r[0] in ['hyprctl','rofi','python3','awww'] for r in self.calls()));self.file('bad\nrow.png');p=self.invoke();self.assertEqual(p.returncode,1);self.assertFalse(any(r[0]=='awww' for r in self.calls()));self.assertFalse(list(self.tmp.iterdir()))
    def test_cancel_error_and_invalid_indices_do_not_change_wallpaper(self):
        self.file('image.png')
        for env,expected in [(dict(MENU_RC='1'),0),(dict(MENU_RC='2'),2),(dict(ROW='-1'),1),(dict(ROW='2'),1),(dict(ROW='9999999999999999999999'),1),(dict(ROW='$(false)'),1)]:
            (self.home/'calls').unlink(missing_ok=True);p=self.invoke(**env);self.assertEqual(p.returncode,expected,p.stderr);self.assertFalse(any(r[0] in ['awww','python3','WallustAwww.sh','Refresh.sh'] for r in self.calls()))
    def test_partial_failed_scan_or_sort_stops_before_menu_or_rendering(self):
        path=self.file('image.png')
        for tool in ['find','sort']:
            shim=self.bin/tool;shim.write_text('#!/usr/bin/python3\nimport sys\nsys.stdout.buffer.write('+repr(str(path).encode()+b'\0')+');sys.exit(73)\n');shim.chmod(0o755)
            (self.home/'calls').unlink(missing_ok=True);result=self.invoke();self.assertEqual(result.returncode,73,result.stderr);self.assertFalse(any(c[0] in ['hyprctl','rofi','awww','python3'] for c in self.calls()));self.assertFalse(list(self.tmp.iterdir()));shim.unlink()
    def test_random_uses_original_exact_path_without_looking_up_its_basename(self):
        path=self.file("single 'random'.png");p=self.invoke(ROW='0');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(next(r for r in self.calls() if r[:2]==['awww','img'])[4],str(path))
    def test_controller_failure_and_generation_failure_never_continue(self):
        self.file('image.png')
        for failure,absent in [('python3',['WallustAwww.sh','Refresh.sh']),('WallustAwww.sh',['Refresh.sh']),('awww',['python3','WallustAwww.sh','Refresh.sh'])]:
            (self.home/'calls').unlink(missing_ok=True);p=self.invoke(FAIL=failure);self.assertEqual(p.returncode,23,p.stderr);self.assertFalse(any(r[0] in absent for r in self.calls()))
    def test_unavailable_or_ambiguous_monitor_never_stops_existing_players(self):
        self.file('image.png');p=self.invoke(FOCUSED='2');self.assertNotEqual(p.returncode,0);self.assertFalse(any(r[0]=='python3' for r in self.calls()))
    def test_previews_keep_full_path_cache_identity_and_handle_optional_failure(self):
        self.file('a/same.gif');self.file('b/same.gif');p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);calls=[r for r in self.calls() if r[0]=='magick'];self.assertEqual(len(calls),2);self.assertNotEqual(calls[0][-1],calls[1][-1]);self.assertTrue(all(r[1].endswith('same.gif[0]') for r in calls));self.assertEqual(len(list((self.home/'.cache/4ndr0666-wallpaper').glob('*.png'))),2);self.assertFalse(list((self.home/'.cache/4ndr0666-wallpaper').glob('.preview.*')))
        self.file('third.gif');p=self.invoke(FAIL='magick');self.assertEqual(p.returncode,0,p.stderr);self.assertIn(b'image-x-generic',(self.home/'menu').read_bytes())
    def test_video_retains_all_output_muted_loop_and_does_not_kill_awww(self):
        path=self.file("video 'clip'.MP4");p=self.invoke();self.assertEqual(p.returncode,0,p.stderr)
        deadline=time.monotonic()+5
        while not (self.home/'video-pid').exists() and time.monotonic()<deadline:time.sleep(.01)
        self.assertTrue((self.home/'video-pid').exists(),'owned fixture child did not become ready')
        calls=self.calls();self.assertIn(['mpvpaper','*','-o','load-scripts=no no-audio --loop',str(path)],calls);self.assertNotIn(['awww','kill'],calls);self.assertNotIn('pkill',[r[0] for r in calls]);pid=int((self.home/'video-pid').read_text());(self.home/'video-release').touch();self.assertEqual(os.waitpid(pid,0)[0],pid);self.assertIn('client started',p.stdout);self.assertTrue(list(self.runtime.glob('*.log')))
    def test_prepare_image_mode_is_noninteractive_and_help_needs_no_context(self):
        p=self.invoke('--prepare-image');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual([r[0] for r in self.calls()],['python3']);p=self.invoke('--help',HOME='/missing',HYPRLAND_INSTANCE_SIGNATURE='');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common command',p.stdout)


class Ownership(unittest.TestCase):
    def setUp(self):
        self.ns={'__name__':'owner_fixture'};exec(compile(CODE,'WallpaperSelect.sh:PY_OWNER','exec'),self.ns);self.real_service_query=self.ns['service_main_pids'];self.ns['service_main_pids']=mock.Mock(return_value=set())
    def test_filter_checks_uid_exact_name_signature_and_wayland_display(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'comm').write_text('mpvpaper\n');(p/'environ').write_bytes(b'HYPRLAND_INSTANCE_SIGNATURE=same\0WAYLAND_DISPLAY=wayland-1\0PRIVATE_NOT_REPORTED=x\0');f=self.ns['matches_player'];self.assertTrue(f(p,(b'same',b'wayland-1')));self.assertFalse(f(p,(b'other',b'wayland-1')));self.assertFalse(f(p,(b'same',b'wayland-2')))
            (p/'comm').write_text('mpv\n');self.assertFalse(f(p,(b'same',b'wayland-1')))
            (p/'comm').write_text('mpvpaper\n')
            with mock.patch.object(self.ns['os'],'getuid',return_value=os.getuid()+1):self.assertFalse(f(p,(b'same',b'wayland-1')))
    def test_missing_context_refuses_before_any_pidfd(self):
        with mock.patch.dict(os.environ,{'HYPRLAND_INSTANCE_SIGNATURE':'','WAYLAND_DISPLAY':''}),mock.patch.object(os,'pidfd_open') as opened:
            with self.assertRaises(ValueError):self.ns['stop_players']()
            opened.assert_not_called()
    def test_real_pidfd_stops_only_our_explicit_disposable_child(self):
        child=subprocess.Popen(['/usr/bin/python3','-c','import time;time.sleep(20)']);self.addCleanup(lambda:child.poll() is not None or (child.terminate(),child.wait(timeout=3)))
        self.ns['session_players']=mock.Mock(side_effect=[[child.pid],[]]);self.ns['matches_player']=mock.Mock(return_value=True);self.ns['current_context']=lambda:(b'fixture',b'fixture');self.ns['stop_players']();self.assertEqual(child.wait(timeout=3),-signal.SIGTERM)
    def test_pidfd_recheck_refuses_changed_context_and_closes_descriptor(self):
        self.ns['session_players']=mock.Mock(side_effect=[[123],[]]);self.ns['matches_player']=mock.Mock(return_value=False);self.ns['current_context']=lambda:(b'fixture',b'fixture')
        with mock.patch.object(os,'pidfd_open',return_value=44),mock.patch.object(os,'close') as close,mock.patch.object(signal,'pidfd_send_signal') as send:self.ns['stop_players']();send.assert_not_called();close.assert_called_once_with(44)
    def test_restarted_owner_and_preflight_error_prevent_replacement_and_close_pins(self):
        self.ns['session_players']=mock.Mock(side_effect=[[123],[456]]);self.ns['matches_player']=mock.Mock(return_value=True);self.ns['current_context']=lambda:(b'fixture',b'fixture')
        poll=mock.Mock();poll.poll.return_value=[(44,1)]
        with mock.patch.object(os,'pidfd_open',return_value=44),mock.patch.object(os,'close') as close,mock.patch.object(signal,'pidfd_send_signal') as send,mock.patch.object(self.ns['select'],'poll',return_value=poll):
            with self.assertRaisesRegex(ValueError,'restarted'):self.ns['stop_players']()
            close.assert_called_once_with(44);send.assert_called_once_with(44,signal.SIGTERM,None,0)
        self.ns['session_players']=mock.Mock(return_value=[123,456]);self.ns['matches_player']=mock.Mock(side_effect=[True,PermissionError('private owner')])
        with mock.patch.object(os,'pidfd_open',side_effect=[44,45]),mock.patch.object(os,'close') as close,mock.patch.object(signal,'pidfd_send_signal') as send:
            with self.assertRaises(PermissionError):self.ns['stop_players']()
            send.assert_not_called();self.assertEqual([r.args[0] for r in close.call_args_list],[45,44])
    def test_service_main_process_is_never_signalled(self):
        self.ns['session_players']=mock.Mock(return_value=[123]);self.ns['matches_player']=mock.Mock(return_value=True);self.ns['current_context']=lambda:(b'fixture',b'fixture');self.ns['service_main_pids'].return_value={123}
        with mock.patch.object(os,'pidfd_open',return_value=44),mock.patch.object(os,'close') as close,mock.patch.object(signal,'pidfd_send_signal') as send:
            with self.assertRaisesRegex(ValueError,'service owns'):self.ns['stop_players']()
            send.assert_not_called();close.assert_called_once_with(44)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'123').mkdir();(root/'123/cgroup').write_text('0::/user.slice/user@1000.service/app.slice/player.service\n')
            response=types.SimpleNamespace(returncode=0,stdout='LoadState=loaded\nMainPID=123\n')
            with mock.patch.object(self.ns['subprocess'],'run',return_value=response) as command:
                cache={};self.assertEqual(self.real_service_query(123,cache,root),{123});self.assertEqual(command.call_count,4);self.real_service_query(123,cache,root);self.assertEqual(command.call_count,4)
    def test_image_callers_share_controller_and_automatic_rotation_stays_disabled(self):
        for name in ['WallpaperEffects.sh','WallpaperRandom.sh','WallpaperAutoChange.sh']:self.assertIn('WallpaperSelect.sh" --prepare-image',(ROOT/'config/hypr/UserScripts'/name).read_text())
        active=[line.strip() for line in (ROOT/'config/hypr/configs/Startup_Apps.lua').read_text().splitlines() if not line.strip().startswith('--')];self.assertFalse(any('WallpaperAutoChange' in s for s in active))


if __name__=='__main__':unittest.main(verbosity=2)
