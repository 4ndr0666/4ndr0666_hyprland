"""Verify every migrated Thunar route and its highest-risk boundaries."""
import importlib.util
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import test_link_dispatch_update as shared
import build_thunar_wayland_update as builder
from thunar_wayland_transform import ROUTES, transform_thunar_wayland

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('actions', ROOT/'config/4ndr0tools/thunar/actions.py')
actions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(actions)


class Routes(unittest.TestCase):
    def test_all_operations_and_literal_argv(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            image = folder/"a ' ; image.png"
            image.touch()
            iso = folder/'disk.iso'
            iso.touch()
            dest = folder/'destination'
            dest.mkdir()
            for op, codes in [*ROUTES.values(), ('gallery', '%f')]:
                with self.subTest(op=op), patch.object(actions, 'run') as run, \
                        patch.object(actions, 'dialog', return_value=str(dest) if op in ('move','symlink') else 'user-read'), \
                        patch.object(actions, 'wallpaper') as wallpaper, patch.object(actions, 'play') as play, \
                        patch.object(actions, 'queue') as queue, patch.object(actions, 'convert') as convert, \
                        patch.object(actions, 'shred') as shred, patch.object(actions, 'flatten') as flatten, \
                        patch.object(actions, 'move_files') as move, patch.object(actions, 'terminal') as terminal, \
                        patch.object(actions.os, 'chdir'), patch.object(actions, 'play_recent') as recent:
                    run.return_value.stdout = 'Mapped file disk.iso as /dev/loop4.\n'
                    path = folder if op in ('terminal','admin-open','flatten','play-dir','play-images') else iso if op=='iso' else image
                    actions.dispatch(op, [path])
                    if op=='gallery':
                        run.assert_called_once_with('feh','--sort','mtime','--no-jump-on-resort','--tap-zones','--start-at',str(image))
                    elif op=='copy-path':
                        self.assertEqual(run.call_args.kwargs['input'],os.fsencode(image))
                    elif op=='iso':
                        self.assertEqual(run.call_args.args,('udisksctl','mount','--block-device','/dev/loop4','--options','ro'))
                    elif op=='flatten':
                        flatten.assert_called_once_with(folder)
                    elif op=='symlink':
                        self.assertEqual((dest/image.name).readlink(),image)
                    elif op in ('play-dir','play-images'):
                        play.assert_called_once_with([image])
                    elif op=='recent':
                        recent.assert_called_once_with(str(image))
                    else:
                        self.assertTrue(any(f.called for f in (run,wallpaper,queue,convert,shred,move,terminal)))

    def test_mount_failure_deletes_only_its_new_loop(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'x.iso'
            path.touch()
            result=subprocess.CompletedProcess([],0,'Mapped file x.iso as /dev/loop7.\n')
            with patch.object(actions,'run',side_effect=[result,subprocess.CalledProcessError(1,'mount'),result]) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    actions.mount_iso(path)
                self.assertEqual(run.call_args.args,('udisksctl','loop-delete','--block-device','/dev/loop7'))

    def test_move_collision_and_shred_hardlink_preserve_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'original';src.write_text('keep')
            target=root/'existing';target.write_text('existing')
            with self.assertRaises(ValueError):
                actions.move_files([(src,target)])
            self.assertEqual(src.read_text(),'keep')
            self.assertEqual(target.read_text(),'existing')
            twin=root/'hardlink';os.link(src,twin)
            with patch.object(actions,'run') as run, self.assertRaises(ValueError):
                actions.shred([src])
            run.assert_not_called()
            self.assertEqual(twin.read_text(),'keep')

    def test_conversion_continues_after_failure_and_never_replaces_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'a.webp';src.touch()
            existing=root/'a.png';existing.write_bytes(b'original')
            def convert(*args,**kwargs):
                Path(args[-1]).write_bytes(b'converted')
            with patch.object(actions,'run',side_effect=convert), self.assertRaises(ValueError):
                actions.convert([root/'missing.webp',src],'.png')
            self.assertEqual(existing.read_bytes(),b'original')
            self.assertEqual((root/'a_1.png').read_bytes(),b'converted')
            self.assertFalse(list(root.glob('.thunar-convert-*')))


@unittest.skipUnless(os.environ.get('MENU_SETUP_FIXTURE'), 'Captured Thunar XML unavailable')
class Receiver(unittest.TestCase):
    invoke=shared.Receiver.invoke
    inventory=shared.Receiver.inventory
    report=shared.Receiver.report

    def test_upgrade_both_baselines_preserve_routes_rollback_and_refuse_unknown_xml(self):
        for corrected in (False, True):
            with self.subTest(corrected=corrected), tempfile.TemporaryDirectory() as tmp:
                shared.Receiver.setUp(self)
                self.artifact=Path(os.environ.get('THUNAR_WAYLAND_ARTIFACT') or Path(tmp)/'update.py')
                if 'THUNAR_WAYLAND_ARTIFACT' not in os.environ:
                    builder.build('HEAD',self.artifact)
                xml=self.home/builder.THUNAR;xml.parent.mkdir()
                original=(Path(os.environ['MENU_SETUP_FIXTURE'])/'Thunar/uca.xml').read_bytes()
                if corrected:
                    original=original.replace(b'/home/andor/',b'/home/andro/')
                xml.write_bytes(original)
                before=self.inventory()
                code,result=self.invoke()
                self.assertEqual(code,0,self.error)
                self.assertEqual(set(self.report()['installed']),{builder.THUNAR,builder.BACKEND})
                items=ET.fromstring(xml.read_bytes()).findall('action')
                old=ET.fromstring(original).findall('action')
                self.assertEqual(len(items),25)
                for new,prior in zip(items,old):
                    self.assertEqual(new.findtext('unique-id'),prior.findtext('unique-id'))
                    tokens=shlex.split(new.findtext('command'))
                    self.assertEqual(tokens[:2],['sh','-c'])
                    self.assertNotIn('%',tokens[2])
                    self.assertEqual(tokens[4],ROUTES[new.findtext('unique-id')][0])
                self.assertEqual(xml.read_bytes(),transform_thunar_wayland(original))
                self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
                self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
                self.assertEqual(self.inventory(),before)
                xml.write_bytes(original+b'\n')
                edited=self.inventory()
                self.assertEqual(self.invoke()[0],1)
                self.assertEqual(self.inventory(),edited)


if __name__=='__main__':
    unittest.main(verbosity=2)
