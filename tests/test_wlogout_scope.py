"""Regression checks for scoped toggling and the original menu geometry."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
WRAPPER = ROOT/'config/hypr/scripts/Wlogout.sh'


@unittest.skipUnless(shutil.which('cc') and hasattr(os, 'pidfd_open'), 'Requires Linux PIDfds and cc')
class WlogoutScope(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = dict(os.environ, XDG_RUNTIME_DIR=str(self.root),
                        HYPRLAND_INSTANCE_SIGNATURE='session-a', WAYLAND_DISPLAY='wayland-a',
                        PATH=f"{self.root}:{os.environ['PATH']}")
        self.env.pop('HYPR_WLOGOUT_LAUNCHER', None)
        mock = self.root/'hyprctl'
        mock.write_text('#!/bin/sh\nsleep "${MOCK_MONITOR_DELAY:-0}"\nprintf "%s\\n" "$MOCK_MONITORS"\n')
        mock.chmod(0o700)
        source = b'#include <unistd.h>\nint main(void) { for (;;) pause(); }\n'
        subprocess.run(['cc','-x','c','-o',str(self.root/'wlogout'),'-'],input=source,check=True,timeout=10)
        self.addCleanup(self.close_managed)

    def command(self, *args, env=None):
        return subprocess.run(['bash', str(WRAPPER), *args], env=self.env if env is None else env,
                              stdout=subprocess.PIPE if args else subprocess.DEVNULL,
                              stderr=subprocess.PIPE if args else subprocess.DEVNULL, timeout=4)

    def state(self):
        result = self.command('--check')
        result.check_returncode()
        return json.loads(result.stdout)

    def wait_managed(self, present):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if bool(self.state()['processes']['managed']) == present:
                return
            time.sleep(.025)
        self.fail('The managed popup did not reach expected state')

    def close_managed(self):
        if self.state()['processes']['managed']:
            self.command()

    def start_unmanaged(self, **extra):
        child = subprocess.Popen([str(self.root/'wlogout')], env={**self.env, **extra})
        def stop():
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=4)
        self.addCleanup(stop)
        return child

    def test_toggles_own_popup_and_preserves_other_wayland_session(self):
        other = self.start_unmanaged(WAYLAND_DISPLAY='wayland-b')
        self.assertEqual(self.command().returncode, 0)
        self.wait_managed(True)
        self.assertIsNone(other.poll())
        self.assertEqual(self.command().returncode, 0)
        self.wait_managed(False)
        self.assertIsNone(other.poll())

    def test_unmanaged_popup_in_same_session_is_left_open(self):
        other = self.start_unmanaged()
        self.assertEqual(self.state()['processes']['unmanaged'], [other.pid])
        self.assertEqual(self.command().returncode, 1)
        self.assertIsNone(other.poll())
        self.assertEqual(self.state()['processes']['managed'], [])

    def test_parallel_invocation_cannot_launch_two_menus(self):
        env = {**self.env, 'MOCK_MONITOR_DELAY': '0.4'}
        with subprocess.Popen(['bash', str(WRAPPER)], env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as first:
            deadline = time.monotonic() + 2
            while not list(self.root.glob('wlogout-*.lock')) and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(list(self.root.glob('wlogout-*.lock')))
            self.assertEqual(self.command(env=env).returncode, 1)
            self.assertEqual(first.wait(timeout=4), 0)
        self.assertEqual(len(self.state()['processes']['managed']), 1)

    def test_geometry_thresholds_scaling_and_fallback(self):
        cases = [(2160,1,6,600),(1600,1,6,400),(1440,1,6,400),
                 (1080,1,6,200),(720,1,3,50),(2160,2,6,400),(1080,1.5,3,75)]
        for height, scale, columns, margin in cases:
            with self.subTest(height=height, scale=scale):
                self.env['MOCK_MONITORS'] = json.dumps([dict(focused=True,height=height,scale=scale)])
                self.assertEqual(self.state()['argv'],
                                 ['wlogout','--protocol','layer-shell','-b',str(columns),
                                  '-T',str(margin),'-B',str(margin)])
        for raw in ('not json','[{"focused":true,"height":1080,"scale":0}]','[]'):
            self.env['MOCK_MONITORS'] = raw
            self.assertEqual(self.state()['argv'], ['wlogout'])

    def test_refuses_missing_session(self):
        self.env['WAYLAND_DISPLAY'] = ''
        self.assertEqual(self.command('--check').returncode, 1)
        self.env['WAYLAND_DISPLAY'] = 'wayland-a'


if __name__ == '__main__':
    unittest.main(verbosity=2)
