"""Run the deployed shell entry point with controlled menus and disposable players."""

import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import tempfile
import time
import unittest
import wave


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'config/hypr/UserScripts/RofiBeats.sh'
PYTHON = shutil.which('python3')
ROFI = '''
import json, os, sys
from pathlib import Path
path = Path(os.environ['TEST_ROFI_ROWS'])
if '-dump-theme' in sys.argv:
    theme = Path(sys.argv[sys.argv.index('-theme') + 1])
    if theme.read_text() == 'malformed':
        print(f'Failed to parse theme: "{theme}"', file=sys.stderr)
    sys.exit(int(os.environ.get('TEST_ROFI_PROBE_EXIT', '0')))
rows = json.loads(path.read_text())
choice = rows.pop(0)
path.write_text(json.dumps(rows))
with path.with_suffix('.log').open('a') as log:
    log.write(json.dumps({'argv':sys.argv[1:],'rows':sys.stdin.read()}) + '\\n')
if isinstance(choice, dict):
    print(choice.get('stdout', ''))
    sys.exit(choice['exit'])
print(choice)
'''
MPV = '''
import json, os, socket, sys
from pathlib import Path
argv = sys.argv[1:]
with Path(os.environ['TEST_PLAYER_LOG']).open('a') as log:
    log.write(json.dumps({'pid':os.getpid(),'argv':argv})+'\\n')
fd = next(int(arg.split('fd://')[1]) for arg in argv if arg.startswith('--input-ipc-client=fd://'))
with socket.socket(fileno=fd) as ipc:
    while ipc.recv(4096):
        pass
'''


class RofiBeats(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='beats-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "test home's"
        self.music = self.home / 'Music'
        self.music.mkdir(parents=True)
        self.runtime = self.base / 'session'
        self.runtime.mkdir(mode=0o700)
        self.bin = self.base / 'bin'
        self.bin.mkdir()
        self.station = self.home / '.config/rofi/online_music.list'
        self.station.parent.mkdir(parents=True)
        self.menu_theme = self.station.parent / 'config-rofi-Beats-menu.rasi'
        self.list_theme = self.station.parent / 'config-rofi-Beats.rasi'
        for theme in (self.menu_theme, self.list_theme):
            theme.write_text('entry { placeholder: "Choose Music"; }')
        self.player_log = self.base / 'players.jsonl'
        self.env = {
            **os.environ, 'HOME': str(self.home), 'XDG_RUNTIME_DIR': str(self.runtime),
            'WAYLAND_DISPLAY': 'wayland-fixture', 'HYPRLAND_INSTANCE_SIGNATURE': 'fixture',
            'DISPLAY': '', 'PATH': str(self.bin) + ':/usr/bin:/bin',
            'TEST_PLAYER_LOG': str(self.player_log),
        }
        self.env.pop('BASH_ENV', None)
        self.stub('rofi', ROFI)
        self.stub('mpv', MPV)
        self.stub('notify-send', 'pass')
        self.call_number = 0

    def stub(self, name, code):
        file = self.bin / name
        file.write_text(f'#!{PYTHON}\n' + code)
        file.chmod(0o700)

    def invocation(self, rows, **env):
        self.call_number += 1
        plan = self.base / f'menu-{self.call_number}.json'
        plan.write_text(json.dumps(rows))
        return [str(SCRIPT)], {**self.env, **env, 'TEST_ROFI_ROWS': str(plan)}

    def run_menu(self, rows, **env):
        argv, merged = self.invocation(rows, **env)
        return subprocess.run(argv, env=merged, capture_output=True, text=True, timeout=13)

    def launch(self, rows, **env):
        argv, merged = self.invocation(rows, **env)
        proc = subprocess.Popen(argv, env=merged, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.dispose, proc)
        return proc

    def dispose(self, proc):
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate(timeout=4)

    def await_rows(self, count):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.player_log.exists():
                rows = [json.loads(line) for line in self.player_log.read_text().splitlines()]
                if len(rows) >= count:
                    return rows
            time.sleep(0.025)
        self.fail('MPV did not start')

    def first_track(self):
        file = self.music / 'one.wav'
        file.touch()
        return file

    def test_valid_menu_keeps_personal_config_and_escape_cancels(self):
        result = self.run_menu([{'exit': 1}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        args = json.loads((self.base / 'menu-1.log').read_text())['argv']
        self.assertEqual(args[args.index('-config') + 1], str(self.menu_theme))
        self.assertFalse(self.player_log.exists())

    def test_malformed_menu_and_missing_submenu_fall_back_and_preserve_inputs(self):
        self.menu_theme.write_text('malformed')
        self.list_theme.unlink()
        self.station.write_text('One|https://example.invalid/one\n')
        result = self.run_menu([0, {'exit': 1}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Failed to parse theme:', result.stderr)
        self.assertIn('Theme missing:', result.stderr)
        calls = [json.loads(line) for line in (self.base / 'menu-1.log').read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn('-no-config', call['argv'])
            self.assertNotIn('-config', call['argv'])
            self.assertIn('-format', call['argv'])
        self.assertEqual(self.menu_theme.read_text(), 'malformed')
        self.assertFalse(self.list_theme.exists())
        self.assertEqual(self.station.read_text(), 'One|https://example.invalid/one\n')
        self.assertFalse(self.player_log.exists())

    def test_nonparse_probe_failure_is_reported(self):
        result = self.run_menu([], TEST_ROFI_PROBE_EXIT='2')
        self.assertEqual(result.returncode, 1)
        self.assertIn('Rofi theme check exited with status 2', result.stderr)
        self.assertFalse((self.base / 'menu-1.log').exists())

    def test_stop_and_replacement_only_control_their_own_child_and_session(self):
        self.first_track()
        foreign = subprocess.Popen([PYTHON, '-c', 'import time;time.sleep(40)'])
        self.addCleanup(self.dispose, foreign)
        old = self.launch([2])
        self.await_rows(1)
        other = self.launch([2], HYPRLAND_INSTANCE_SIGNATURE='other-session')
        self.await_rows(2)
        new = self.launch([2])
        self.await_rows(3)
        self.assertEqual(old.wait(timeout=8), 0)
        self.assertIsNone(other.poll())
        self.assertIsNone(foreign.poll())
        stopped = self.run_menu([3])
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.assertEqual(new.wait(timeout=8), 0)
        self.assertIsNone(other.poll())
        self.assertIsNone(foreign.poll())
        self.assertEqual(self.run_menu([3], HYPRLAND_INSTANCE_SIGNATURE='other-session').returncode, 0)
        self.assertEqual(other.wait(timeout=8), 0)

    def test_duplicate_files_and_special_characters_resolve_through_row_index(self):
        for parent in ['with spaces', 'two [nested]']:
            folder = self.music / parent
            folder.mkdir()
            (folder / "track's\nname.FLAC").touch()
        (self.music / 'cycle').symlink_to(self.music, target_is_directory=True)
        player = self.launch([1, 1])
        argv = self.await_rows(1)[0]['argv']
        media = argv[argv.index('--') + 1:]
        self.assertEqual(set(media), {str(p) for p in self.music.glob('*/*.FLAC')})
        self.assertIn('--playlist-start=1', argv)
        self.assertIn('--loop-playlist', argv)
        self.assertEqual(self.run_menu([3]).returncode, 0)
        self.assertEqual(player.wait(timeout=8), 0)

    def test_duplicate_station_selects_exact_original_url_and_remove_keeps_other_bytes(self):
        self.station.write_bytes(b'Jazz|https://one.invalid\r\nJazz|https://two.invalid/?x=a|b\nlegacy')
        self.station.chmod(0o640)
        player = self.launch([0, 1])
        argv = self.await_rows(1)[0]['argv']
        self.assertEqual(argv[-2:], ['--', 'https://two.invalid/?x=a|b'])
        self.assertIn('--shuffle', argv)
        self.assertEqual(self.run_menu([3]).returncode, 0)
        self.assertEqual(player.wait(timeout=8), 0)
        removed = self.run_menu([4, 1, 1])
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(self.station.read_bytes(), b'Jazz|https://one.invalid\r\nlegacy')
        self.assertEqual(self.station.stat().st_mode & 0o777, 0o640)
        added = self.run_menu([4, 0, 'Extra', 'https://extra.invalid'])
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertEqual(self.station.read_bytes(), b'Jazz|https://one.invalid\r\nlegacy\nExtra|https://extra.invalid\n')

    def test_cancel_and_invalid_rows_do_not_touch_playlist_or_player(self):
        for rows, expected in [
            ([{'exit': 1, 'stdout': '3'}], 0),
            ([{'exit': 2, 'stdout': '3'}], 1),
            ([55], 1), (['0\n3'], 1),
            ([4, 0, 'title', {'exit': 1}], 0),
        ]:
            result = self.run_menu(rows)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertFalse(self.station.exists())
            self.assertFalse(self.player_log.exists())

    def test_changed_or_linked_station_list_is_preserved(self):
        self.station.write_text('Jazz|https://one.invalid\n')
        code = ROFI.replace('print(choice)', '''
if len(rows) == 0:
    (Path(os.environ['HOME'])/'.config/rofi/online_music.list').write_text('New edit|https://new.invalid\\n')
print(choice)''')
        self.stub('rofi', code)
        attempt = self.run_menu([4, 1, 0])
        self.assertEqual(attempt.returncode, 1)
        self.assertIn('changed', attempt.stderr)
        self.assertEqual(self.station.read_text(), 'New edit|https://new.invalid\n')
        self.stub('rofi', ROFI)
        target = self.base / 'station target'
        self.station.rename(target)
        self.station.symlink_to(target)
        self.assertEqual(self.run_menu([4, 1]).returncode, 1)
        self.assertTrue(self.station.is_symlink())
        self.assertEqual(target.read_text(), 'New edit|https://new.invalid\n')

    def test_dead_supervisor_releases_inherited_player_and_recovers_stale_socket(self):
        self.first_track()
        # An extra notifier handshake distinguishes a child that observed EOF
        # from a launcher that simply died with an uncontrolled child still alive.
        self.stub('mpv', MPV + "\nPath(os.environ['TEST_PLAYER_LOG']+'.eof').touch()\n")
        supervisor = self.launch([2])
        self.await_rows(1)
        supervisor.kill()
        supervisor.wait(timeout=4)
        supervisor.communicate(timeout=5)
        self.assertTrue(self.player_log.with_suffix('.jsonl.eof').exists())
        replacement = self.launch([2])
        self.await_rows(2)
        self.assertEqual(self.run_menu([3]).returncode, 0)
        self.assertEqual(replacement.wait(timeout=8), 0)

    @unittest.skipUnless(os.environ.get('ROFIBEATS_REAL_MPV'), 'Real MPV provider not supplied')
    def test_real_mpv_inherited_client_stops_our_audio_and_leaves_other_player_alive(self):
        track = self.first_track()
        with wave.open(str(track), 'wb') as output:
            output.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            output.writeframes(struct.pack('<8000h', *([0] * 8000)))
        provider = os.environ['ROFIBEATS_REAL_MPV']
        log = self.base / 'mpv.log'
        self.stub('mpv', f'import os,sys\nos.execv({provider!r}, [{provider!r}, "--no-config", "--ao=null", "--log-file={log}", *sys.argv[1:]])\n')
        other = subprocess.Popen([provider, '--no-config', '--no-terminal', '--idle=yes', '--ao=null'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.dispose, other)
        player = self.launch([1, 0])
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if log.exists() and 'AO: [null]' in log.read_text(errors='replace'):
                break
            time.sleep(0.05)
        else:
            self.fail('Real MPV did not open the disposable WAV')
        self.assertEqual(self.run_menu([3]).returncode, 0)
        self.assertEqual(player.wait(timeout=8), 0)
        self.assertIsNone(other.poll())
        self.assertIn('Exiting... (Quit)', log.read_text(errors='replace'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
