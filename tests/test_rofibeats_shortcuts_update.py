"""Check the combined guarded artifact with the exact native inputs."""

import base64
import json
import os
from pathlib import Path
import re
import tempfile
import unittest

import test_rofibeats_update as beats
import build_rofibeats_shortcuts_update as builder
from shortcut_preference_transforms import transform_preferences
from build_rofibeats_update import ENTRY, BACKEND


class Receiver(unittest.TestCase):
    invoke = beats.Receiver.invoke
    report = beats.Receiver.report
    inventory = beats.Receiver.inventory

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        supplied = os.environ.get('ROFIBEATS_SHORTCUTS_ARTIFACT')
        cls.artifact = Path(supplied) if supplied else Path(temp.name)/'update.py'
        if not supplied:
            builder.build('HEAD', cls.artifact)

    def setUp(self):
        beats.Receiver.setUp(self)
        for name, body in builder.local_originals().items():
            file = self.home/name
            file.write_bytes(body)
            file.chmod(0o755 if name.endswith('.sh') else 0o644)
        body = builder.blob(builder.BASELINE, builder.source_path(builder.HINT_ACTIONS))
        (self.home/builder.HINT_ACTIONS).write_bytes(body)
        self.before = self.inventory()

    def test_exact_local_transforms_and_six_file_install(self):
        raw = self.artifact.read_bytes()
        encoded = re.search(rb'\nDATA=json.loads\(base64.b64decode\("([A-Za-z0-9+/=]+)"\)\)', raw)[1]
        meta = json.loads(base64.b64decode(encoded))['metadata']
        self.assertTrue(all(meta['files'][name] == {} for name in builder.LOCAL_PINS))
        code, result = self.invoke()
        self.assertEqual(code,0,self.error)
        self.assertEqual(result['next_session_command'],'hyprctl reload')
        after = self.inventory()
        self.assertEqual({name for name in after if after[name] != self.before.get(name)},
                         set(builder.LOCAL_PINS) | {ENTRY, BACKEND, builder.HINT_ACTIONS})
        for name in builder.LOCAL_PINS:
            body, mode = self.before[name]
            self.assertEqual(after[name], (transform_preferences(name,body), mode))
        for name in [ENTRY,BACKEND,builder.HINT_ACTIONS]:
            self.assertEqual(after[name][0], (beats.ROOT/builder.source_path(name)).read_bytes())
        report = self.report()
        self.assertEqual(len(report['protected_after']),399)
        self.assertEqual(len(report['file_journal']['rows']),6)
        self.assertTrue(report['protected_preserved'])

    def test_plan_repeat_and_rollback(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        code, result = self.invoke()
        self.assertEqual(code,0,self.error)
        after = self.inventory()
        code, repeat = self.invoke()
        self.assertEqual(code,0,self.error)
        self.assertEqual(repeat['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(),after)
        journal = str(Path(result['transaction'])/'journal.json')
        self.assertEqual(self.invoke('--rollback',journal)[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)

    def test_refuse_user_edit_without_partially_installing(self):
        file = self.home/next(iter(builder.LOCAL_PINS))
        file.write_bytes(file.read_bytes()+b'\n-- newer choice\n')
        current = self.inventory()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),current)


if __name__ == '__main__':
    unittest.main(verbosity=2)
