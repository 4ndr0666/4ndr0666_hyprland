"""Exercise every MPV playlist entry point and the one-file recovery."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import build_thunar_mpv_recovery as builder
import test_thunar_recent as recent
import test_link_dispatch_update as receiver

actions = recent.actions


class Playback(unittest.TestCase):
    def test_profile_is_optional_and_uses_exact_name_even_with_description(self):
        for stdout, expected in [(b'Available profiles:\n\tplaydirectory\t\n', ()),
                                 (b'Available profiles:\n\tplaydir\tMy settings\n', ('--profile=playdir',))]:
            with patch.object(actions.subprocess, 'run',
                              return_value=subprocess.CompletedProcess([], 0, stdout)):
                self.assertEqual(actions.mpv_profile_options(), expected)
        with patch.object(actions.subprocess, 'run', side_effect=subprocess.TimeoutExpired('mpv', 5)):
            self.assertEqual(actions.mpv_profile_options(), ())

    def test_shuffle_folder_and_ordered_recent_share_literal_playlist(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            newer = folder/'newer.png'
            chosen = folder/'chosen %\n.png'
            older = folder/'older.png'
            for stamp, path in enumerate((older,chosen,newer),start=1):
                path.touch()
                os.utime(path,(stamp,stamp))
            calls = []
            def mpv(*argv):
                playlist = Path(argv[-1].split('=',1)[1])
                calls.append((argv, playlist.read_text().splitlines()[1:]))
            entries = [(3,'recent:///3',newer),(2,'recent:///2',chosen),(1,'recent:///1',older)]
            with patch.object(actions, 'run', side_effect=mpv), \
                    patch.object(actions, 'mpv_profile_options', return_value=()), \
                    patch.object(actions, 'recent_media', return_value=entries):
                actions.dispatch('play-dir', [folder])
                actions.playdir(chosen)
                actions.play_recent('recent:/2')
            self.assertIn('--shuffle', calls[0][0])
            self.assertEqual(set(calls[0][1]), {path.as_uri() for path in (newer,chosen,older)})
            for args, paths in calls[1:]:
                self.assertIn('--shuffle=no', args)
                self.assertIn('--playlist-start=1', args)
                self.assertNotIn('--profile=playdir', args)
                self.assertEqual(paths, [path.as_uri() for path in (newer,chosen,older)])


@unittest.skipUnless(os.environ.get('MENU_SETUP_FIXTURE'), 'Reviewed Thunar XML unavailable')
class Receiver(unittest.TestCase):
    invoke = receiver.Receiver.invoke
    report = receiver.Receiver.report
    inventory = receiver.Receiver.inventory

    def test_only_backend_changes_and_edits_to_the_caller_stop_the_update(self):
        receiver.Receiver.setUp(self)
        with tempfile.TemporaryDirectory() as tmp:
            self.artifact = Path(os.environ.get('THUNAR_MPV_ARTIFACT') or Path(tmp)/'update.py')
            if 'THUNAR_MPV_ARTIFACT' not in os.environ:
                builder.build('HEAD',self.artifact)
            fixture = Path(os.environ['MENU_SETUP_FIXTURE'])/'Thunar/uca.xml'
            before = recent.prior.add_playdir_action(recent.prior.transform_thunar_wayland(fixture.read_bytes()))
            pins = {
                builder.THUNAR: recent.transform_recent(before),
                builder.LAUNCHER: builder.blob(builder.BASE,'config/4ndr0tools/thunar/playdir.sh'),
                builder.BACKEND: builder.blob(builder.BASE,builder.SOURCE),
            }
            for name,raw in pins.items():
                path = self.home/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(raw)
            original = self.inventory()
            self.assertEqual(self.invoke('--plan')[0],0,self.error)
            code,result = self.invoke()
            self.assertEqual(code,0,self.error)
            self.assertEqual(set(self.report()['installed']),{builder.BACKEND})
            after = self.inventory()
            self.assertEqual({name for name in after if after[name] != original[name]},{builder.BACKEND})
            self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
            self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
            self.assertEqual(self.inventory(),original)
            (self.home/builder.THUNAR).write_bytes(pins[builder.THUNAR]+b'\n')
            edited = self.inventory()
            self.assertEqual(self.invoke()[0],1)
            self.assertEqual(self.inventory(),edited)


if __name__ == '__main__':
    unittest.main(verbosity=2)
