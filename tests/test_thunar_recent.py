"""Recent URI selection and guarded upgrade of the accepted gallery."""
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import test_thunar_playdir as prior
import build_thunar_recent_update as builder
from thunar_recent_transform import transform_recent

actions = prior.prior.actions


class Recent(unittest.TestCase):
    def test_recent_uses_bookmark_order_and_starts_at_the_virtual_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            newer, selected, older, unlisted, audio = [root/n for n in ('new.png','image a%.mp4','old.png','not listed.png','song.mp3')]
            for idx, path in enumerate((newer, selected, older, unlisted, audio), start=1):
                path.touch()
                os.utime(path,(idx,idx))
            response = ''.join(f'recent:///{i}\t0\t(regular)\tstandard::target-uri={path.as_uri()} recent::modified={stamp}\n'
                               for i,path,stamp in [(1,older,100),(2,selected,200),(3,newer,300),(4,audio,400),(5,root/'absent.png',500)])
            with patch.object(actions, 'run', return_value=SimpleNamespace(stdout=response)) as list_recent, \
                    patch.object(actions, 'play_ordered') as play:
                for uri in ('recent:/2', 'recent:///2', selected.as_uri()):
                    actions.play_recent(uri)
                    play.assert_called_with([newer,selected,older],start=selected)
                with self.assertRaisesRegex(ValueError,'no longer'):
                    actions.play_recent('recent:///unknown')
                list_recent.assert_called_with('gio','list','-u','-a','standard::target-uri,recent::modified',
                                               'recent:///',timeout=10,capture_output=True,text=True)


@unittest.skipUnless(os.environ.get('MENU_SETUP_FIXTURE'), 'Captured Thunar XML unavailable')
class Receiver(unittest.TestCase):
    invoke=prior.Receiver.invoke
    inventory=prior.Receiver.inventory
    report=prior.Receiver.report

    def test_receiving_preserves_other_actions_and_rollback(self):
        prior.prior.shared.Receiver.setUp(self)
        with tempfile.TemporaryDirectory() as temp:
            self.artifact=Path(os.environ.get('THUNAR_RECENT_ARTIFACT') or Path(temp)/'update.py')
            if 'THUNAR_RECENT_ARTIFACT' not in os.environ:
                builder.build('HEAD',self.artifact)
            capture=Path(os.environ['MENU_SETUP_FIXTURE'])/'Thunar/uca.xml'
            original=prior.add_playdir_action(prior.transform_thunar_wayland(capture.read_bytes()))
            xml=self.home/builder.THUNAR
            xml.parent.mkdir()
            xml.write_bytes(original)
            helper=self.home/builder.BACKEND
            helper.parent.mkdir(parents=True)
            helper.write_bytes(builder.blob(builder.BASE,'config/4ndr0tools/thunar/actions.py'))
            before=self.inventory()
            code,result=self.invoke()
            self.assertEqual(code,0,self.error)
            self.assertEqual(set(self.report()['installed']),{builder.THUNAR,builder.BACKEND})
            self.assertEqual(xml.read_bytes(),transform_recent(original))
            self.assertEqual(xml.read_bytes().replace(b' recent -- %U',b' recent %F'),original)
            self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
            self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
            self.assertEqual(self.inventory(),before)
            xml.write_bytes(original+b'\n')
            edited=self.inventory()
            self.assertEqual(self.invoke()[0],1)
            self.assertEqual(self.inventory(),edited)


if __name__=='__main__':
    unittest.main(verbosity=2)
