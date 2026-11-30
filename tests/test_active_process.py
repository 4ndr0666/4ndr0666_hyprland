"""Exercise focused process termination using disposable local children."""

import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/'config/hypr/scripts/KillActiveProcess.sh'


class ActiveProcess(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        ipc = self.root/'hyprctl'
        ipc.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
assert sys.argv[1:] == ['-j', 'activewindow']
state = Path(os.environ['ACTIVE_PROCESS_FIXTURE'])
responses = json.loads(state.read_text())
print(json.dumps(responses.pop(0)))
state.write_text(json.dumps(responses))
""")
        ipc.chmod(0o700)
        self.responses = self.root/'replies.json'
        self.env = {**os.environ, 'PATH':str(self.root)+':'+os.environ['PATH'],
                    'ACTIVE_PROCESS_FIXTURE':str(self.responses)}

    def child(self):
        player = subprocess.Popen(['sleep', '20'])
        self.addCleanup(self.reap, player)
        return player

    @staticmethod
    def reap(player):
        if player.poll() is None:
            player.kill()
        player.wait(timeout=4)

    def invoke(self, *responses):
        self.responses.write_text(json.dumps(responses))
        return subprocess.run(['bash', str(SCRIPT)], env=self.env, check=False,
                              capture_output=True, text=True, timeout=12)

    def test_only_the_stable_focused_child_receives_sigterm(self):
        child, other = self.child(), self.child()
        target = {'pid': child.pid, 'address': '0x123'}
        result = self.invoke(target, target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(child.wait(timeout=3), -signal.SIGTERM)
        self.assertIsNone(other.poll())

    def test_changed_focus_refuses_same_pid_with_a_different_window(self):
        child = self.child()
        result = self.invoke({'pid': child.pid, 'address': '0x123'},
                             {'pid': child.pid, 'address': '0x456'})
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('changed before termination', result.stderr)
        self.assertIsNone(child.poll())

    def test_rejects_missing_and_nonpositive_processes(self):
        for entry in ({}, {'pid': 0, 'address': '0x123'},
                      {'pid': 1, 'address': '0x123'}, {'pid': -1, 'address': '0x123'},
                      {'pid': True, 'address': '0x123'}):
            with self.subTest(entry=entry):
                result = self.invoke(entry)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('No valid active window process', result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
