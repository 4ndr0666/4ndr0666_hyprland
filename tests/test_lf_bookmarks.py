"""Literal bookmark cases and a guarded LF config migration."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_thunar_recent as prior
import build_lf_bookmark_update as builder
from lf_bookmark_transform import transform_lf_bookmarks

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('bookmarks', ROOT/'config/4ndr0tools/lf/bookmarks.py')
bookmarks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bookmarks)


class Picker(unittest.TestCase):
    def test_stock_xdg_fallbacks_quoted_spaces_and_literal_shell_text(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root/'bm-dirs'
            source.write_text('cache ${XDG_CACHE_HOME:-$HOME/.cache}\n'
                              'config ${XDG_CONFIG_HOME:-$HOME/.config}/extra\n'
                              'quotes "~/a # place" # comment\n'
                              'literal $HOME/$(echo never); plain\n'
                              'duplicate ~/a # retained independent entry\n'
                              'duplicate /mnt\n')
            env = {'HOME': str(root), 'XDG_CONFIG_HOME': str(root/'user config')}
            self.assertEqual(bookmarks.read_bookmarks(source, env),[
                ('cache',str(root/'.cache')),('config',str(root/'user config/extra')),
                ('quotes',str(root/'a # place')),('literal',str(root/'$(echo never); plain')),
                ('duplicate',str(root/'a')),('duplicate','/mnt')])

    def test_cancel_and_non_displayed_output_do_not_produce_a_path(self):
        entries = [('here','/tmp')]
        for code, output in [(130,b''),(0,b'1  here  /tmp\0'),(0,b'/other\0')]:
            with patch.object(bookmarks.subprocess,'run',return_value=subprocess.CompletedProcess([],code,output)):
                if output==b'/other\0':
                    with self.assertRaisesRegex(ValueError,'unknown bookmark'):
                        bookmarks.choose(entries,'Copy')
                else:
                    self.assertEqual(bookmarks.choose(entries,'Copy'),'/tmp' if code==0 else None)


@unittest.skipUnless(os.environ.get('MENU_SETUP_FIXTURE') and os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'),
                     'Captured LF and local launcher files unavailable')
class Receiver(unittest.TestCase):
    invoke = prior.Receiver.invoke
    inventory = prior.Receiver.inventory
    report = prior.Receiver.report

    def test_update_repeat_rollback_and_local_edit(self):
        prior.prior.prior.shared.Receiver.setUp(self)
        with tempfile.TemporaryDirectory() as tmp:
            self.artifact = Path(os.environ.get('LF_BOOKMARK_ARTIFACT') or Path(tmp)/'update.py')
            if 'LF_BOOKMARK_ARTIFACT' not in os.environ:
                builder.build('HEAD',self.artifact)
            fixture = Path(os.environ['MENU_SETUP_FIXTURE'])/'lf'
            lfrc = self.home/builder.LF
            lfrc.parent.mkdir()
            original = (fixture/'lfrc').read_bytes()
            lfrc.write_bytes(original)
            shortcut = lfrc.with_name('shortcutrc')
            shortcut.write_bytes((fixture/'shortcutrc').read_bytes())
            route = self.home/builder.ROUTE
            route.parent.mkdir(parents=True,exist_ok=True)
            route.write_bytes((Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])/'bm-route').read_bytes())
            route.chmod(0o755)
            before = self.inventory()
            code,result = self.invoke()
            self.assertEqual(code,0,self.error)
            self.assertEqual(set(self.report()['installed']),{builder.LF,builder.ROUTE,builder.HELPER})
            self.assertEqual(lfrc.read_bytes(),transform_lf_bookmarks(original))
            self.assertEqual(shortcut.read_bytes(),(fixture/'shortcutrc').read_bytes())
            self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
            self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
            self.assertEqual(self.inventory(),before)
            lfrc.write_bytes(original+b'\n# personal edit\n')
            edited = self.inventory()
            self.assertEqual(self.invoke()[0],1)
            self.assertEqual(self.inventory(),edited)


if __name__ == '__main__':
    unittest.main(verbosity=2)
