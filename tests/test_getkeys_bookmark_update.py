"""Verify the guarded sheet refresh through the installed getkeys command."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import test_link_dispatch_update as prior
import build_getkeys_bookmark_update as builder


@unittest.skipUnless(os.environ.get('GETKEYS_FIXTURE'), 'Captured reference sheets unavailable')
class Receiver(unittest.TestCase):
    invoke = prior.Receiver.invoke
    report = prior.Receiver.report
    inventory = prior.Receiver.inventory

    def test_apply_read_repeat_conflict_and_rollback(self):
        prior.Receiver.setUp(self)
        with tempfile.TemporaryDirectory() as tmp:
            self.artifact = Path(os.environ.get('GETKEYS_ARTIFACT') or Path(tmp)/'update.py')
            if 'GETKEYS_ARTIFACT' not in os.environ:
                builder.build('HEAD',self.artifact)
            self.env['XDG_DATA_HOME'] = str(self.home/'.local/share')
            launcher = self.home/builder.LAUNCHER
            launcher.write_bytes(builder.blob('HEAD','scripts/local-bin-tooling/getkeys'))
            launcher.chmod(0o755)
            data = self.home/builder.DATA_ROOT
            data.mkdir(parents=True)
            for name in ('lf','nsxiv','vim','keyhint'):
                (data/name).write_bytes((Path(os.environ['GETKEYS_FIXTURE'])/name).read_bytes())
            before = self.inventory()
            self.assertEqual(self.invoke('--plan')[0],0,self.error)
            self.assertEqual(self.inventory(),before)
            code,result = self.invoke()
            self.assertEqual(code,0,self.error)
            report = self.report()
            self.assertTrue(report['protected_preserved'])
            self.assertEqual(set(report['installed']),{f'{builder.DATA_ROOT}/{name}' for name in builder.PINS})
            shown = subprocess.run([str(launcher),*builder.PINS],env=self.env,capture_output=True,text=True,timeout=10)
            self.assertEqual(shown.returncode,0,shown.stderr)
            for text in ('Zdh then Enter','Zebd then Enter','Ctrl+x then 2',':edit ;bd','Repeated visits retain their order'):
                self.assertIn(text,shown.stdout)
            self.assertNotIn('source "~/.config/lf/shortcutrc"',shown.stdout)
            self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
            journal = Path(result['transaction'])/'journal.json'
            self.assertEqual(self.invoke('--rollback',str(journal))[0],0,self.error)
            self.assertEqual(self.inventory(),before)
            (data/'lf').write_text('personal edit\n')
            edited = self.inventory()
            self.assertEqual(self.invoke()[0],1)
            self.assertEqual(self.inventory(),edited)


if __name__ == '__main__':
    unittest.main(verbosity=2)
