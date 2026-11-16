"""Exercise the real embedded launcher with owned disposable process fixtures."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(os.environ.get('LOCK_WEATHER_HELPER', str(ROOT / 'config/hypr/scripts/LockScreen.sh')))
CODE = SCRIPT.read_text().split("<<'PYLOCK'\n", 1)[1].split('\nPYLOCK', 1)[0]
DAEMON = '''#!/usr/bin/python3
import ctypes,json,os,sys,time
from pathlib import Path
ctypes.CDLL(None).prctl(15,sys.argv[1].encode(),0,0,0)
p=Path(os.environ['FIXTURE_ROOT'])/('ready-'+str(os.getpid()))
p.write_text(json.dumps(dict(pid=os.getpid(),name=sys.argv[1])))
if sys.argv[1]=='hyprlock':
    with (Path(os.environ['FIXTURE_ROOT'])/'calls').open('a') as f:f.write(str(os.getpid())+'\\n')
    if os.environ.get('FAIL_CLIENT'):sys.exit(int(os.environ['FAIL_CLIENT']))
while True:time.sleep(.1)
'''


class ManualClient(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.bin = self.root / 'bin'; self.bin.mkdir()
        self.runtime = self.root / 'runtime'; self.runtime.mkdir(mode=0o700)
        self.env = {**os.environ, 'HOME': str(self.root), 'FIXTURE_ROOT': str(self.root),
                    'XDG_RUNTIME_DIR': str(self.runtime), 'HYPRLAND_INSTANCE_SIGNATURE': 'fixture_owned_1',
                    'WAYLAND_DISPLAY': 'wayland-91', 'PATH': str(self.bin) + ':/usr/bin:/bin'}
        self.daemon = self.root / 'daemon.py'; self.daemon.write_text(DAEMON)
        self.children = []; self.addCleanup(self.cleanup_children)
        self.compositor = self.spawn('Hyprland')
        self.env['FIXTURE_COMPOSITOR_PID'] = str(self.compositor.pid)
        ctl = self.bin / 'hyprctl'
        ctl.write_text('''#!/usr/bin/python3
import json,os,sys
assert sys.argv[1:]==['-j','instances'],sys.argv
print(json.dumps([dict(instance=os.environ['HYPRLAND_INSTANCE_SIGNATURE'],wl_socket=os.environ['WAYLAND_DISPLAY'],pid=int(os.environ['FIXTURE_COMPOSITOR_PID']))]))
'''); ctl.chmod(0o755)
        lock = self.bin / 'hyprlock'
        lock.write_text('#!/bin/sh\nexec /usr/bin/python3 "$FIXTURE_ROOT/daemon.py" hyprlock\n'); lock.chmod(0o755)

    def spawn(self, name, **env):
        child = subprocess.Popen([sys.executable, str(self.daemon), name], env={**self.env, **env}, start_new_session=True)
        self.children.append(child)
        self.wait_file(self.root / ('ready-' + str(child.pid)))
        return child

    def wait_file(self, path):
        deadline = time.monotonic() + 3
        while not path.exists() and time.monotonic() < deadline: time.sleep(.01)
        self.assertTrue(path.exists(), str(path))

    def cleanup_children(self):
        # Only PIDs recorded by these fixtures; never pkill or user daemons.
        pids = [int(p.name.removeprefix('ready-')) for p in self.root.glob('ready-*')]
        for pid in pids:
            try:
                if Path('/proc', str(pid), 'environ').read_bytes().find(('FIXTURE_ROOT=' + str(self.root)).encode() + b'\0') >= 0:
                    os.kill(pid, signal.SIGTERM)
            except (FileNotFoundError, ProcessLookupError): pass
        for child in self.children:
            try: child.wait(timeout=2)
            except subprocess.TimeoutExpired: child.kill(); child.wait()

    def invoke(self, **env):
        return subprocess.run([sys.executable, '-B', '-c', CODE], env={**self.env, **env}, capture_output=True, text=True, timeout=5)

    def calls(self):
        path = self.root / 'calls'
        return path.read_text().splitlines() if path.exists() else []

    def test_direct_detached_launch_and_repeat_share_one_current_client(self):
        p = self.invoke(); self.assertEqual(p.returncode, 0, p.stderr)
        row = json.loads(p.stdout); self.assertEqual(row['status'], 'LOCK_CLIENT_STARTED_PENDING_ACCEPTANCE')
        pid = row['pid']; self.assertEqual(os.getsid(pid), pid)
        self.assertEqual(Path(row['log']).stat().st_mode & 0o777, 0o600)
        p = self.invoke(); self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)['pid'], pid); self.assertEqual(self.calls(), [str(pid)])

    def test_foreign_context_client_survives_and_does_not_satisfy_request(self):
        foreign = self.spawn('hyprlock', HYPRLAND_INSTANCE_SIGNATURE='fixture_foreign')
        p = self.invoke(); self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotEqual(json.loads(p.stdout)['pid'], foreign.pid); self.assertIsNone(foreign.poll())

    def test_missing_context_stale_compositor_and_insecure_runtime_fail_without_launch(self):
        p = self.invoke(HYPRLAND_INSTANCE_SIGNATURE=''); self.assertNotEqual(p.returncode, 0)
        p = self.invoke(FIXTURE_COMPOSITOR_PID=str(os.getpid())); self.assertNotEqual(p.returncode, 0)
        self.runtime.chmod(0o755); p = self.invoke(); self.assertNotEqual(p.returncode, 0)
        self.assertFalse(self.calls())

    def test_immediate_failure_keeps_exit_and_private_diagnostic(self):
        p = self.invoke(FAIL_CLIENT='7'); self.assertEqual(p.returncode, 7, p.stderr)
        self.assertIn('inspect', p.stderr); self.assertEqual(len(self.calls()), 1)

    def test_symlink_request_lock_is_preserved(self):
        import hashlib
        key = hashlib.sha256(b'fixture_owned_1/wayland-91').hexdigest()[:24]
        private = self.root / 'private'; private.write_text('keep')
        (self.runtime / ('gup-manual-lock-' + key + '.lock')).symlink_to(private)
        p = self.invoke(); self.assertNotEqual(p.returncode, 0); self.assertEqual(private.read_text(), 'keep'); self.assertFalse(self.calls())

    def test_concurrent_requests_launch_only_one_client(self):
        children = [subprocess.Popen([sys.executable, '-B', '-c', CODE], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        for child in children:
            out, err = child.communicate(timeout=5); self.assertEqual(child.returncode, 0, err)
        self.assertEqual(len(self.calls()), 1)

    def test_wrapper_cancel_during_weather_does_not_terminate_locker(self):
        weather = self.root / '.config/hypr/UserScripts/WeatherWrap.sh'; weather.parent.mkdir(parents=True)
        weather.write_text('touch "$FIXTURE_ROOT/weather-ready"\nsleep 30\n')
        child = subprocess.Popen(['bash', str(SCRIPT)], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            self.wait_file(self.root / 'weather-ready'); self.assertEqual(len(self.calls()), 1)
            pid = int(self.calls()[0]); child.terminate(); out, err = child.communicate(timeout=4)
            self.assertEqual(child.returncode, 143, err)
            fields = Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()
            self.assertNotIn(fields[0], ['Z', 'X']); self.assertEqual(os.getsid(pid), pid)
        finally:
            if child.poll() is None: os.killpg(child.pid, signal.SIGKILL); child.communicate()

    def test_root_is_refused_before_any_provider(self):
        namespace = {'__name__': 'fixture'}; exec(compile(CODE, 'embedded-lock', 'exec'), namespace)
        with mock.patch.object(os, 'geteuid', return_value=0), self.assertRaisesRegex(ValueError, 'normal desktop'):
            namespace['request_lock']()
        self.assertFalse(self.calls())


if __name__ == '__main__': unittest.main(verbosity=2)
