"""Exercise actual receiver transactions; session actions are forbidden here."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_session_actions_update as builder
spec = importlib.util.spec_from_file_location('file_receiver_fixture', ROOT / 'tests/test_screenshot_cli_update.py')
fixture = importlib.util.module_from_spec(spec); spec.loader.exec_module(fixture)


class Receiver(unittest.TestCase):
    invoke = fixture.Receiver.invoke
    report = fixture.Receiver.report

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact = Path(os.environ['SESSION_ACTIONS_ARTIFACT']) if os.environ.get('SESSION_ACTIONS_ARTIFACT') else Path(cls.temp.name) / 'update.py'
        if not os.environ.get('SESSION_ACTIONS_ARTIFACT'): builder.build('HEAD', cls.artifact)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home user's"; self.root = self.home / '.config/hypr'
        self.root.mkdir(parents=True)
        pins = json.loads((ROOT / builder.FIX / 'receipt-pins.json').read_text())
        for name, row in pins.items():
            target = self.home / name; target.parent.mkdir(parents=True, exist_ok=True)
            original = ROOT / builder.FIX / name
            target.write_bytes(original.read_bytes() if original.exists() else ('personal protected ' + name).encode())
            target.chmod(row['mode'])
        self.file = self.root / 'scripts/LockScreen.sh'
        self.bin = self.home / 'bin'; self.bin.mkdir()
        for name in ['hyprctl', 'hyprlock']:
            p = self.bin / name; p.write_text('#!/bin/sh\ntouch "$HOME/SHOULD_NOT_RUN"\nexit 99\n'); p.chmod(0o755)
        self.env = {**os.environ, 'HOME': str(self.home), 'XDG_STATE_HOME': str(self.home / '.local/state'), 'PATH': str(self.bin) + ':/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'}
        self.before = self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.home)): (p.read_bytes(), p.stat().st_mode & 0o777)
                for p in (self.home / '.config').rglob('*') if p.is_file() and not p.is_symlink()}

    def test_exact_three_file_repair_preserves_cursor_styles_services_and_all_other_bindings(self):
        code, j = self.invoke(); self.assertEqual(code, 0, self.error)
        after = self.inventory()
        self.assertEqual({k for k in after if after[k] != self.before[k]}, set(builder.PINS))
        for name in builder.PINS:
            self.assertEqual(after[name][1], self.before[name][1])
        keys = '.config/hypr/configs/Keybinds.lua'
        self.assertEqual(after[keys][0], self.before[keys][0].replace(b'hl.dsp.exec_cmd("hyprctl dispatch exit 0")', b'hl.dsp.exit()'))
        layout = '.config/wlogout/layout'
        self.assertEqual(after[layout][0], self.before[layout][0].replace(b'"hyprctl dispatch exit"', b'"hyprctl dispatch \'hl.dsp.exit()\'"'))
        text = after[layout][0].decode(); rows = []; decoder = json.JSONDecoder()
        while text.strip():
            row, end = decoder.raw_decode(text.lstrip()); rows.append(row); text = text.lstrip()[end:]
        self.assertEqual([r['label'] for r in rows], ['lock', 'reboot', 'shutdown', 'logout', 'suspend', 'hibernate'])
        action = next(r['action'] for r in rows if r['label'] == 'logout')
        # Execute only the shell transport with a fake provider, never a compositor.
        with tempfile.TemporaryDirectory() as temp:
            ctl = Path(temp) / 'hyprctl'; ctl.write_text('#!/usr/bin/python3\nimport json,sys\nprint(json.dumps(sys.argv[1:]))\n'); ctl.chmod(0o755)
            p = subprocess.run(['bash', '-c', action], env={**self.env, 'PATH': temp + ':/usr/bin:/bin'}, capture_output=True, text=True, timeout=3)
            self.assertEqual(p.returncode, 0, p.stderr); self.assertEqual(json.loads(p.stdout), ['dispatch', 'hl.dsp.exit()'])
        self.assertFalse((self.home / 'SHOULD_NOT_RUN').exists())
        r = self.report(); self.assertTrue(r['protected_preserved']); self.assertEqual(len(r['file_journal']['rows']), 3)
        self.assertEqual(r['runtime'], 'NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING'); self.assertEqual(j['next_session_command'], 'hyprctl reload')
        self.assertEqual(r['protected_before']['.config/hypr/configs/SystemSettings.lua']['sha256'], 'e911022e39bee71dae7f13b78c4d1923312fd6c7bea6fc4eca91496df3a93f19')

    def test_repeat_and_rollback_restore_all_three_originals_and_modes(self):
        code, j = self.invoke(); self.assertEqual(code, 0, self.error)
        journal = str(Path(j['transaction']) / 'journal.json'); after = self.inventory()
        code, j = self.invoke(); self.assertEqual(code, 0, self.error); self.assertEqual(j['status'], 'ALREADY_REPAIRED'); self.assertEqual(self.inventory(), after)
        code, j = self.invoke('--rollback', journal); self.assertEqual(code, 0, self.error); self.assertEqual(self.inventory(), self.before)

    def test_unknown_edit_in_each_target_stops_all_writes(self):
        for name in builder.PINS:
            path = self.home / name; raw = path.read_bytes(); path.write_bytes(raw + b'\nunknown personal edit\n')
            before = self.inventory(); code, j = self.invoke(); self.assertEqual(code, 1, self.output); self.assertEqual(self.inventory(), before)
            self.assertEqual(self.report()['installation']['status'], 'PRECHECK_STOPPED'); path.write_bytes(raw)

    def test_rollback_refuses_later_user_edit_without_partial_restoration(self):
        code, j = self.invoke(); self.assertEqual(code, 0, self.error)
        self.file.write_bytes(self.file.read_bytes() + b'# later edit\n'); before = self.inventory()
        code, j = self.invoke('--rollback', str(Path(j['transaction']) / 'journal.json')); self.assertEqual(code, 1); self.assertEqual(self.inventory(), before)

    def test_plan_help_unknown_loader_and_nonexecutable_guard(self):
        code, j = self.invoke('--plan'); self.assertEqual(code, 0, self.error); self.assertEqual(j['status'], 'PLAN_READY'); self.assertEqual(self.inventory(), self.before)
        p = subprocess.run([sys.executable, '-B', str(self.artifact), '--help'], capture_output=True, text=True, env=self.env, timeout=3)
        self.assertEqual(p.returncode, 0, p.stderr); self.assertIn('Common commands:', p.stdout)
        self.file.chmod(0o644); before = self.inventory(); code, j = self.invoke(); self.assertEqual(code, 1); self.assertEqual(self.inventory(), before)
        self.file.chmod(0o755); loader = self.root / 'hyprland.lua'; loader.write_bytes(loader.read_bytes() + b'-- later edit\n')
        before = self.inventory(); code, j = self.invoke(); self.assertEqual(code, 1); self.assertEqual(self.inventory(), before)

    def test_linked_target_preserves_external_bytes_and_other_targets(self):
        self.file.unlink(); private = self.home / 'private'; private.write_text('keep'); self.file.symlink_to(private)
        before = self.inventory(); code, j = self.invoke(); self.assertEqual(code, 1); self.assertTrue(self.file.is_symlink()); self.assertEqual(private.read_text(), 'keep'); self.assertEqual(self.inventory(), before)
        self.file.unlink(); os.link(private, self.file); before = self.inventory(); code, j = self.invoke(); self.assertEqual(code, 1); self.assertEqual(self.inventory(), before); self.assertEqual(private.read_text(), 'keep')


if __name__ == '__main__': unittest.main(verbosity=2)
