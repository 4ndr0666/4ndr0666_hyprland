"""Test the guarded artifact against exact user-local captures, with a disposable home."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import test_screenshot_cli_update as receiver

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_local_bin_update as builder
from local_bin_transforms import MEDIA_LAUNCHER, media_favorites


@unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'),'Exact local-bin fixture unavailable')
class Receiver(unittest.TestCase):
    invoke=receiver.Receiver.invoke
    report=receiver.Receiver.report

    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        published=os.environ.get('LOCAL_BIN_UPDATE_ARTIFACT')
        cls.artifact=Path(published) if published else Path(temp.name)/'update.py'
        if not published:
            builder.build('HEAD',cls.artifact)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'target with spaces'
        bin_path=self.home/builder.BIN
        bin_path.mkdir(parents=True)
        fixture=Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])
        self.assertEqual(set(builder.KNOWN_BIN_NAMES), {item.name for item in fixture.iterdir()})
        for name in builder.KNOWN_BIN_NAMES:
            source=fixture/name
            target=bin_path/name
            if source.is_symlink():
                target.symlink_to(os.readlink(source))
            elif source.is_file():
                target.write_bytes(source.read_bytes())
                target.chmod(0o755)
        loader=self.home/'.config/hypr/hyprland.lua'
        loader.parent.mkdir(parents=True)
        loader.write_bytes((ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        stations=self.home/'.config/newsboat/urls'
        stations.parent.mkdir()
        stations.write_text('https://keep.invalid/rss\n')
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
        self.before=self.inventory()

    def inventory(self):
        result={}
        for directory in (self.home/'.local/bin', self.home/'.config'):
            for path in directory.rglob('*'):
                if path.is_symlink():
                    value=('symlink',os.readlink(path))
                elif path.is_file():
                    value=(path.read_bytes(),path.stat().st_mode&0o777)
                else:
                    continue
                result[str(path.relative_to(self.home))]=value
        return result

    def test_exact_install_scope_favorites_and_private_sources(self):
        code, data=self.invoke()
        self.assertEqual(code,0,self.error)
        self.assertIsNone(data['next_session_command'])
        after=self.inventory()
        report=self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(len(report['file_journal']['rows']),12)
        self.assertEqual({name for name in after if after[name]!=self.before.get(name)},set(report['installed']))
        expected=list(dict.fromkeys(p for name in builder.MEDIA_NAMES
                                   for p in media_favorites(self.before[builder.BIN+name][0])))
        self.assertEqual(after[builder.MEDIA+'migrated-directories'][0].decode().splitlines(),expected)
        for name in builder.MEDIA_NAMES:
            self.assertEqual(after[builder.BIN+name],(MEDIA_LAUNCHER,0o755))
        self.assertNotIn(b'/storage/Ari_cloud',self.artifact.read_bytes())
        self.assertEqual(after['.config/newsboat/urls'],self.before['.config/newsboat/urls'])

    def test_idempotency_and_rollback_keep_allocated_originals(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        code, installed=self.invoke()
        self.assertEqual(code,0,self.error)
        after=self.inventory()
        code, repeat=self.invoke()
        self.assertEqual(code,0,self.error)
        self.assertEqual(repeat['status'],'ALREADY_REPAIRED')
        self.assertEqual(after,self.inventory())
        journal=str(Path(installed['transaction'])/'journal.json')
        self.assertEqual(self.invoke('--rollback',journal)[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)

    def test_newer_user_launcher_refuses_entire_update(self):
        path=self.home/builder.BIN/'wofi_media.sh'
        path.write_bytes(path.read_bytes()+b'# newer local edit\n')
        before=self.inventory()
        self.assertEqual(self.invoke()[0],1,self.error)
        self.assertEqual(self.inventory(),before)
        self.assertIn('Unreviewed media launcher',self.report()['diagnostic'])

    def test_canonical_symlink_kept_and_absent_legacy_launcher_created_executable(self):
        direct=self.home/builder.BIN/'wofi_media.sh'
        target=self.home/builder.MEDIA/'wl-media'
        direct.unlink()
        direct.symlink_to(target)
        missing=self.home/builder.BIN/'dmenumedia'
        missing.unlink()
        self.assertEqual(self.invoke()[0],0,self.error)
        self.assertTrue(direct.is_symlink())
        self.assertEqual(os.readlink(direct),str(target))
        self.assertEqual(missing.stat().st_mode&0o777,0o755)
        self.assertEqual(target.stat().st_mode&0o777,0o755)
        self.assertEqual(missing.read_bytes(),MEDIA_LAUNCHER)


if __name__=='__main__':
    unittest.main(verbosity=2)
