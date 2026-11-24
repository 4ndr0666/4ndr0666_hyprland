"""Selected-file order, original launcher and guarded native upgrade."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_thunar_wayland as prior
import build_thunar_playdir_update as builder
from thunar_playdir_transform import PLAYDIR_ACTION, add_playdir_action
from thunar_wayland_transform import transform_thunar_wayland


class Gallery(unittest.TestCase):
    def test_middle_selection_keeps_both_directions_and_escapes_names(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            newest, start, oldest = [folder/name for name in ('new.png', 'selected.mkv', 'odd % \n.png')]
            for path, mtime in [(newest, 300), (start, 200), (oldest, 100), (folder/'audio.opus', 400)]:
                path.touch()
                os.utime(path, (mtime, mtime))
            nested = folder/'other'; nested.mkdir()
            (nested/'sibling.png').touch()
            def verify(*argv):
                self.assertIn('--playlist-start=1', argv)
                self.assertIn('--shuffle=no', argv)
                self.assertIn('--image-display-duration=7', argv)
                playlist = Path(argv[-1].split('=',1)[1])
                self.assertEqual(playlist.read_text().splitlines(), ['#EXTM3U', *[p.as_uri() for p in (newest,start,oldest)]])
                self.assertEqual(playlist.parent.stat().st_mode & 0o777, 0o700)
                return playlist
            with patch.object(prior.actions, 'run', side_effect=verify) as run:
                prior.actions.playdir(start, 7)
                self.assertFalse(Path(run.call_args.args[-1].split('=',1)[1]).exists())
                with self.assertRaises(ValueError):
                    prior.actions.playdir(start, images_only=True)


@unittest.skipUnless(os.environ.get('MENU_SETUP_FIXTURE'), 'Captured Thunar XML unavailable')
class Receiver(unittest.TestCase):
    invoke = prior.Receiver.invoke
    inventory = prior.Receiver.inventory
    report = prior.Receiver.report

    def test_upgrade_and_rollback_on_reviewed_installation(self):
        prior.shared.Receiver.setUp(self)
        with tempfile.TemporaryDirectory() as temp:
            self.artifact = Path(os.environ.get('THUNAR_PLAYDIR_ARTIFACT') or Path(temp)/'update.py')
            if 'THUNAR_PLAYDIR_ARTIFACT' not in os.environ:
                builder.build('HEAD', self.artifact)
            captured = Path(os.environ['MENU_SETUP_FIXTURE'])/'Thunar'
            xml = self.home/builder.THUNAR
            xml.parent.mkdir()
            old_xml = transform_thunar_wayland((captured/'uca.xml').read_bytes())
            xml.write_bytes(old_xml)
            launcher = self.home/builder.LAUNCHER
            launcher.parent.mkdir()
            original = (captured/'scripts/playdir.sh').read_bytes()
            launcher.write_bytes(original)
            launcher.chmod(0o755)
            backend = self.home/builder.BACKEND
            backend.parent.mkdir(parents=True)
            backend.write_bytes(builder.blob(builder.BASE, 'config/4ndr0tools/thunar/actions.py'))
            before = self.inventory()
            code, result = self.invoke()
            self.assertEqual(code, 0, self.error)
            self.assertEqual(set(self.report()['installed']), {builder.THUNAR,builder.BACKEND,builder.LAUNCHER})
            self.assertEqual(xml.read_bytes().replace(PLAYDIR_ACTION,b'',1), old_xml)
            self.assertEqual(xml.read_bytes(), add_playdir_action(old_xml))
            env = {**os.environ, 'HOME':str(self.home)}
            help_run = subprocess.run(['sh', str(launcher), '--help'], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(help_run.returncode, 0, help_run.stderr)
            self.assertIn('--images-only', help_run.stdout)
            self.assertEqual(self.invoke()[1]['status'], 'ALREADY_REPAIRED')
            self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
            self.assertEqual(self.inventory(), before)
            launcher.write_bytes(original+b'\n# personal edit\n')
            edited = self.inventory()
            self.assertEqual(self.invoke()[0],1)
            self.assertEqual(self.inventory(),edited)


if __name__=='__main__':
    unittest.main(verbosity=2)
