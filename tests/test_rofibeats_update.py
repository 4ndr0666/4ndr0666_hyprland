"""Exercise the exact updater in a disposable desktop layout."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import test_screenshot_cli_update as fixture

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_rofibeats_update as builder


class Receiver(unittest.TestCase):
    invoke = fixture.Receiver.invoke
    report = fixture.Receiver.report

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        supplied = os.environ.get('ROFIBEATS_UPDATE_ARTIFACT')
        cls.artifact = Path(supplied) if supplied else Path(temp.name) / 'update.py'
        if not supplied:
            builder.build('HEAD', cls.artifact)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home user's"
        self.root = self.home / '.config/hypr'
        pins = json.loads((ROOT / 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json').read_text())
        for name in pins['paths'] + ['.config/hypr/configs/TouchpadControl.lua', '.config/hypr/scripts/KeyHintActions.py']:
            p = self.home / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text('protected ' + name + '\n')
        path = self.home / builder.ENTRY
        path.write_bytes(builder.blob(builder.BASELINE, builder.source_path(builder.ENTRY)))
        path.chmod(0o755)
        (self.root / 'hyprland.lua').write_bytes(
            (ROOT / 'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes()
        )
        station = self.home / '.config/rofi/online_music.list'
        station.parent.mkdir(parents=True)
        station.write_text('Personal station|https://station.invalid\n')
        self.env = {
            **os.environ, 'HOME': str(self.home), 'XDG_STATE_HOME': str(self.home / '.local/state'),
            'PYTHONDONTWRITEBYTECODE': '1',
        }
        self.before = self.inventory()

    def inventory(self):
        return {str(p.relative_to(self.home)): (p.read_bytes(), p.stat().st_mode & 0o777)
                for p in (self.home / '.config').rglob('*') if p.is_file() and not p.is_symlink()}

    def test_exact_two_files_and_protected_paths(self):
        code, data = self.invoke()
        self.assertEqual(code, 0, self.error)
        after = self.inventory()
        self.assertEqual({k for k in after if after[k] != self.before.get(k)}, {builder.ENTRY, builder.BACKEND})
        for path, mode in [(builder.ENTRY, 0o755), (builder.BACKEND, 0o644)]:
            self.assertEqual(after[path], ((ROOT / builder.source_path(path)).read_bytes(), mode))
        report = self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(len(report['protected_after']), 403)
        self.assertEqual(len(report['file_journal']['rows']), 2)
        self.assertIsNone(data['next_session_command'])

    def test_plan_repeat_and_guarded_restore(self):
        plan, _ = self.invoke('--plan')
        self.assertEqual(plan, 0, self.error)
        self.assertEqual(self.inventory(), self.before)
        code, installed = self.invoke()
        self.assertEqual(code, 0, self.error)
        journal = str(Path(installed['transaction']) / 'journal.json')
        after = self.inventory()
        code, repeated = self.invoke()
        self.assertEqual(code, 0, self.error)
        self.assertEqual(repeated['status'], 'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(), after)
        code, _ = self.invoke('--rollback', journal)
        self.assertEqual(code, 0, self.error)
        self.assertEqual(self.inventory(), self.before)

    def test_conflicting_input_preserves_originals_and_station_file(self):
        entry = self.home / builder.ENTRY
        backend = self.home / builder.BACKEND
        entry.write_bytes(entry.read_bytes() + b'# newer user edit\n')
        before = self.inventory()
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.inventory(), before)
        entry.write_bytes(self.before[builder.ENTRY][0])
        backend.write_text('# user-owned module\n')
        before = self.inventory()
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.inventory(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
