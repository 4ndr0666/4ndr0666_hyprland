"""Check exact workstation transformations and transactional Waybar installation."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import test_screenshot_cli_update as receiver
import build_transmission_update as builder
from transmission_waybar import transform, MODULE
from waybar_idle_migration import Jsonc


@unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE') and os.environ.get('TRANSMISSION_WAYBAR_FIXTURE'),
                     'Exact native local-bin/Waybar fixture unavailable')
class Receiver(unittest.TestCase):
    invoke=receiver.Receiver.invoke
    report=receiver.Receiver.report

    @classmethod
    def setUpClass(cls):
        tmp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        artifact=os.environ.get('TRANSMISSION_UPDATE_ARTIFACT')
        cls.artifact=Path(artifact) if artifact else Path(tmp.name)/'update.py'
        if not artifact:
            builder.build('HEAD',cls.artifact)

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'home with spaces'
        fixture=Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])
        for name,pin in builder.PINS.items():
            path=self.home/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes((fixture/path.name).read_bytes())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),pin)
            path.chmod(0o755)
        from build_us_keyboard_update import desktop_originals
        from us_keyboard_preference import transform_menu
        for name,raw in desktop_originals():
            if name.endswith('UserKeybinds.lua'):
                path=self.home/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(transform_menu(name,raw))
        from build_rofibeats_shortcuts_update import local_originals
        from shortcut_preference_transforms import transform_preferences
        name='.config/hypr/scripts/KeyHints.sh'
        path=self.home/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(transform_preferences(name,local_originals()[name]))
        path.chmod(0o755)
        self.bar=self.home/'.config/waybar'
        self.bar.mkdir()
        barfixture=Path(os.environ['TRANSMISSION_WAYBAR_FIXTURE'])
        for relative in ('UserModules','configs/[TOP] 4ndr0bar'):
            target=self.bar/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes((barfixture/relative).read_bytes())
        self.profile=self.bar/'configs/[TOP] 4ndr0bar'
        original=self.profile.read_bytes()
        for name in ('Modules','ModulesWorkspaces','ModulesCustom','ModulesGroups'):
            (self.bar/name).write_text('{}\n')
        (self.bar/'config').symlink_to('configs/[TOP] 4ndr0bar')
        loader=self.home/'.config/hypr/hyprland.lua'
        loader.write_bytes((receiver.ROOT/'tests/fixtures/personal-paths/session-actions-desktop/.config/hypr/hyprland.lua').read_bytes())
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'}
        self.before=self.files()

    def files(self):
        return {str(path.relative_to(self.home)):(('link',os.readlink(path)) if path.is_symlink() else (path.read_bytes(),path.stat().st_mode&0o777))
                for top in (self.home/'.config',self.home/'.local/bin')
                for path in top.rglob('*') if path.is_file() or path.is_symlink()}

    def test_nine_file_install_preserves_other_content_and_rollback(self):
        self.assertEqual(self.invoke('--plan')[0],0,self.error)
        self.assertEqual(self.files(),self.before)
        code,result=self.invoke()
        self.assertEqual(code,0,self.error)
        report=self.report()
        self.assertTrue(report['protected_preserved'])
        self.assertEqual(len(report['installed']),9)
        after=self.files()
        self.assertEqual({name for name in after if after[name]!=self.before.get(name)},set(report['installed']))
        modules=Jsonc((self.bar/'UserModules').read_text()).root['value']
        old=Jsonc(self.before['.config/waybar/UserModules'][0].decode()).root['value']
        self.assertEqual({key:value for key,value in modules.items() if key!=MODULE},old)
        profile=Jsonc(self.profile.read_text()).root['value']
        original=Jsonc(self.before['.config/waybar/configs/[TOP] 4ndr0bar'][0].decode()).root['value']
        expected={**original,'modules-right':[MODULE,*original['modules-right']]}
        self.assertEqual(profile,expected)
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.files(),after)
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.files(),self.before)

    def test_drift_and_unreviewed_profile_stop_before_any_writes(self):
        target=self.home/'.local/bin/torwrap'
        target.write_bytes(target.read_bytes()+b'# personal change\n')
        before=self.files()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.files(),before)
        target.write_bytes(self.before['.local/bin/torwrap'][0])
        (self.bar/'config').unlink()
        (self.bar/'config').symlink_to('ModulesCustom')
        before=self.files()
        self.assertEqual(self.invoke()[0],1)
        self.assertIn('profile differs',self.report()['diagnostic'])
        self.assertEqual(self.files(),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
