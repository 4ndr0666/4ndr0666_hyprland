"""Exercise clipboard history UI against private inert providers."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/'config/hypr/scripts/ClipManager.sh'
ENTRY = '31\tfixture history'
STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path(os.environ['CLIP_FIXTURE'])
mode = json.loads((root/'mode').read_text())
name, *args = sys.argv
name = Path(name).name
with (root/'calls').open('a') as stream:
    stream.write(json.dumps([name, *args]) + '\n')
if name == 'rofi':
    assert args[args.index('-config')+1] == str(root/'user config/rofi/config-clipboard.rasi')
    assert '-no-custom' in args
    assert sys.stdin.read() == '31\tfixture history\n'
    events = json.loads((root/'events').read_text())
    status, line = events.pop(0)
    (root/'events').write_text(json.dumps(events))
    print(line)
    sys.exit(status)
if name == 'cliphist':
    action, = args
    if action == 'list':
        print('31\tfixture history')
        sys.exit(mode.get('list', 0))
    if action in ('decode', 'delete'):
        assert sys.stdin.read() == '31\tfixture history\n'
    if action == 'decode':
        sys.stdout.buffer.write(b'\x89PNG\0\xff\n')
        sys.exit(mode.get('decode', 0))
    sys.exit(mode.get(action, 0))
if name == 'wl-copy':
    (root/'copied').write_bytes(sys.stdin.buffer.read())
    sys.exit(mode.get('copy', 0))
raise SystemExit('unexpected program')
'''


class ClipManager(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ('rofi', 'cliphist', 'wl-copy', 'pidof', 'pkill'):
            command = self.root/name
            command.write_text(STUB)
            command.chmod(0o700)
        self.env = {**os.environ, 'PATH':str(self.root)+':'+os.environ['PATH'],
                    'CLIP_FIXTURE':str(self.root), 'XDG_RUNTIME_DIR':str(self.root),
                    'XDG_CONFIG_HOME':str(self.root/'user config')}

    def run_manager(self, events, **mode):
        (self.root/'events').write_text(json.dumps(events))
        (self.root/'mode').write_text(json.dumps(mode))
        (self.root/'calls').unlink(missing_ok=True)
        return subprocess.run(['bash', str(SCRIPT)], env=self.env, capture_output=True, text=True, timeout=8)

    def actions(self):
        return [json.loads(row)[0:2] for row in (self.root/'calls').read_text().splitlines()]

    def test_binary_decode_precedes_copy_and_payload_is_cleaned(self):
        result = self.run_manager([(0, ENTRY)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.actions(), [['cliphist','list'],['rofi','-i'],['cliphist','decode'],['wl-copy']])
        self.assertEqual((self.root/'copied').read_bytes(), b'\x89PNG\0\xff\n')
        self.assertEqual(list(self.root.glob('hypr-clipboard.*')), [])

    def test_failed_decode_leaves_clipboard_alone_and_cleans_partial_bytes(self):
        result = self.run_manager([(0, ENTRY)], decode=23)
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertFalse((self.root/'copied').exists())
        self.assertEqual(list(self.root.glob('hypr-clipboard.*')), [])

    def test_cancel_menu_errors_and_history_errors_never_copy_or_delete(self):
        for events, mode, expected in [([(1, '')], {}, 0), ([(42, '')], {}, 42),
                                       ([(0, ENTRY)], {'list': 19}, 19),
                                       ([(0, ENTRY)], {'copy': 8}, 8)]:
            with self.subTest(events=events, mode=mode):
                result = self.run_manager(events, **mode)
                self.assertEqual(result.returncode, expected, result.stderr)
                if 'copy' not in mode:
                    self.assertFalse((self.root/'copied').exists())
                self.assertFalse(any(action[:2] in [['cliphist','wipe'],['cliphist','delete']] for action in self.actions()))

    def test_delete_and_wipe_keep_the_menu_controls(self):
        result = self.run_manager([(10, ENTRY), (11, ''), (1, '')])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(['cliphist','delete'], self.actions())
        self.assertIn(['cliphist','wipe'], self.actions())
        self.assertFalse((self.root/'copied').exists())

    def test_unlisted_and_multiline_selections_are_rejected(self):
        for value in ('99\tunknown', ENTRY+'\n99\tunknown'):
            result = self.run_manager([(10, value)])
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertNotIn(['cliphist','delete'], self.actions())


if __name__ == '__main__':
    unittest.main(verbosity=2)
