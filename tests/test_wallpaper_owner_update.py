"""Guard the desktop migration and its exact three-file transaction."""

import os
from pathlib import Path
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_wallpaper_owner_update as builder


class Receiver(unittest.TestCase):
    invoke = receiver.Receiver.invoke
    report = receiver.Receiver.report

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)/'desktop home'
        self.env = {**os.environ, 'HOME': str(self.home)}
        capture = os.environ.get('LOCAL_BIN_NATIVE_FIXTURE')
        previous_setbg = Path(capture)/'setbg' if capture else (
            receiver.ROOT/'tests/fixtures/wallpaper-owner/setbg.sh'
        )
        for name, (source, pin) in builder.PINS.items():
            path = self.home/name
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = previous_setbg.read_bytes() if path.name == 'setbg' else builder.blob('8260165', source)
            self.assertEqual(builder.sha(raw), pin, name)
            path.write_bytes(raw)
            path.chmod(0o644 if path.name == 'open.py' else 0o755)
        self.artifact = Path(folder.name)/'update.py'
        builder.build('HEAD', self.artifact)

    def identities(self):
        return {name: ((self.home/name).read_bytes(), (self.home/name).stat().st_mode)
                for name in builder.PINS}

    def test_plan_install_repeat_and_exact_rollback(self):
        before = self.identities()
        self.assertEqual(self.invoke('--plan')[0], 0, self.error)
        self.assertEqual(self.identities(), before)
        code, result = self.invoke()
        self.assertEqual(code, 0, self.error)
        self.assertEqual(set(self.report()['installed']), set(builder.PINS))
        self.assertTrue(self.report()['protected_preserved'])
        for name, (source, _) in builder.PINS.items():
            self.assertEqual(self.identities()[name], (builder.blob('HEAD', source), before[name][1]))
        self.assertEqual(self.invoke()[1]['status'], 'ALREADY_REPAIRED')
        journal = Path(result['transaction'])/'journal.json'
        self.assertEqual(self.invoke('--rollback', str(journal))[0], 0, self.error)
        self.assertEqual(self.identities(), before)

    def test_unknown_local_edit_refuses_entire_update(self):
        path = self.home/'.local/bin/setbg'
        path.write_bytes(path.read_bytes() + b'\n# user edit\n')
        before = self.identities()
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.identities(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
