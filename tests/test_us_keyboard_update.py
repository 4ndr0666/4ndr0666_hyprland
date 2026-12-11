"""Check the desktop-only keyboard preference and the guarded installer."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_us_keyboard_update as update
from us_keyboard_preference import BINDINGS, CHORD, HINT, HINTS, transform_menu


class KeyboardPreference(unittest.TestCase):
    invoke = receiver.Receiver.invoke
    report = receiver.Receiver.report
    inventory = receiver.Receiver.inventory

    def setUp(self):
        receiver.Receiver.setUp(self)
        for name, body in update.desktop_originals():
            path = self.home / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(body)
            path.chmod(0o755 if name == HINTS else 0o644)
        self.before = self.inventory()

    def test_apply_and_rollback_preserve_other_files(self):
        artifact = os.environ.get('US_KEYBOARD_ARTIFACT')
        self.artifact = Path(artifact) if artifact else self.home / 'update.py'
        if not artifact:
            update.build('HEAD', self.artifact)
        self.assertEqual(self.invoke('--plan')[0], 0, self.error)
        self.assertEqual(self.inventory(), self.before)
        code, result = self.invoke()
        self.assertEqual(code, 0, self.error)
        self.assertEqual(result['next_session_command'], 'hyprctl reload')
        report = self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(set(report['installed']), {BINDINGS, HINTS})
        after = self.inventory()
        changed = {path for path in after if after[path] != self.before[path]}
        self.assertEqual(changed, {str((self.home / name).relative_to(self.root)) for name in update.PINS})
        self.assertEqual(self.invoke()[1]['status'], 'ALREADY_REPAIRED')
        journal = Path(result['transaction']) / 'journal.json'
        self.assertEqual(self.invoke('--rollback', str(journal))[0], 0, self.error)
        self.assertEqual(self.inventory(), self.before)
        target = self.home / HINTS
        target.write_bytes(target.read_bytes() + b'# later personal edit\n')
        changed = self.inventory()
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.inventory(), changed)

    def test_real_lua_removes_only_the_per_window_binding(self):
        defaults = receiver.ROOT / 'config/hypr/configs/Keybinds.lua'
        default_lines = [line for line in defaults.read_bytes().splitlines()
                         if line.startswith((b'hl.bind("ALT_L + SHIFT_L"', b'hl.bind("' + CHORD + b'"'))]
        self.assertEqual(len(default_lines), 1)
        self.assertTrue(default_lines[0].startswith(b'hl.bind("ALT_L + SHIFT_L"'))
        lines = [
            default_lines[0],
            b'hl.bind("' + CHORD + b'", hl.dsp.exec_cmd(scriptsDir .. "/Tak0-Per-Window-Switch.sh"), { locked = true })',
        ]
        before = (self.home / BINDINGS).read_bytes()
        after = transform_menu(BINDINGS, before)
        prelude = b'''
local registered = {}
local scriptsDir = "/script"
local function action(value) return value end
local function lookup() return action end
local window = setmetatable({}, {__index = lookup})
hl = {
    bind = function(key, command) registered[key] = command end,
    unbind = function(key) registered[key] = nil end,
    dsp = setmetatable({window=window}, {__index=lookup}),
}
'''
        check = b'''
dofile(arg[1])
assert(registered["ALT_L + SHIFT_L"] == "/script/KeyboardLayout.sh switch")
assert(registered["SHIFT_L + ALT_L"] == nil)
assert(registered["SUPER + F2"])
'''
        source = self.home / 'bindings.lua'
        source.write_bytes(prelude + b'\n'.join(lines) + b'\n' + check)
        updated = self.home / 'personal.lua'
        updated.write_bytes(after)
        lua = shutil.which('lua') or shutil.which('lua5.4') or shutil.which('texlua')
        self.assertTrue(lua, 'Lua runtime required')
        result = subprocess.run([lua, str(source), str(updated)], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        old_hints = (self.home / HINTS).read_bytes()
        self.assertEqual(transform_menu(HINTS, old_hints), old_hints.replace(HINT, b''))


if __name__ == '__main__':
    unittest.main(verbosity=2)
