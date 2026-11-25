"""Test the guarded desktop cutover and its shell behavior in disposable homes."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

import test_lf_bookmarks as previous
import build_zsh_bookmark_update as builder
from zsh_bookmark_transform import REFRESH

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/4ndr0tools/lf'))
from shortcuts import render_shortcuts, update_outputs


class Generator(unittest.TestCase):
    def test_ref_loads_literal_alias_exports_and_named_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            cfg = root/'.config'
            zsh = cfg/'zsh'
            zsh.mkdir(parents=True)
            directory = root/"folder's # [a]; $(touch unexpected)"
            directory.mkdir()
            entry = root/"config 'file'; $(touch unexpected)"
            outputs = render_shortcuts([('dd',str(directory))],[('ef',str(entry))])
            update_outputs(zsh,outputs)
            update_outputs(zsh,outputs)
            captured = root/'editor argv'
            local = root/'.local/bin'
            local.mkdir(parents=True)
            editor = local/'editor'
            editor.write_text('#!/bin/sh\nprintf "%s" "$1" > "$CAPTURE"\n')
            editor.chmod(0o755)
            refresh = local/'shortcuts'
            refresh.write_text('#!/bin/sh\nexit 0\n')
            refresh.chmod(0o755)
            module = root/'load.zsh'
            module.write_bytes(REFRESH)
            script = '''
source "$LOADER" || exit 10
ref || exit 11
[[ "$dd" == "$TARGET" && "$ef" == "$ENTRY" ]] || exit 12
[[ ~dd == "$TARGET" ]] || exit 13
eval dd >/dev/null || exit 14
[[ "$PWD" == "$TARGET" ]] || exit 15
eval ef || exit 16
'''
            env = {**os.environ,'HOME':str(root),'XDG_CONFIG_HOME':str(cfg),'EDITOR':str(editor),
                   'TARGET':str(directory),'ENTRY':str(entry),'CAPTURE':str(captured),'LOADER':str(module)}
            result = subprocess.run(['zsh','-fc',script],env=env,cwd=root,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(captured.read_text(),str(entry))
            self.assertFalse(list(root.rglob('unexpected')))

    def test_unmanaged_destination_aborts_before_any_output_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'lf-shortcutrc').write_text('personal file\n')
            with self.assertRaisesRegex(ValueError,'Unmanaged destination'):
                update_outputs(root,render_shortcuts([('d','/tmp')],[]))
            self.assertEqual(sorted(p.name for p in root.iterdir()),['lf-shortcutrc'])
            self.assertEqual((root/'lf-shortcutrc').read_text(),'personal file\n')

    def test_graphical_selection_preserves_existing_destination(self):
        backend = previous.ROOT/'config/4ndr0tools/lf/bookmarks.py'
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root/'.config'
            (config/'zsh').mkdir(parents=True)
            destination = root/'selected destination'
            destination.mkdir()
            (config/'zsh/bm-dirs').write_text(f'dest "{destination}"\n')
            bin_dir = root/'bin'
            bin_dir.mkdir()
            picker = bin_dir/'rofi'
            picker.write_text('#!/bin/sh\nhead -n 1\n')
            picker.chmod(0o755)
            notify = bin_dir/'notify-send'
            notify.write_text('#!/bin/sh\nexit 0\n')
            notify.chmod(0o755)
            source = root/'hello \'world\'.png'
            source.write_text('first')
            env = {**os.environ,'PATH':str(bin_dir)+':'+os.environ['PATH'],'HOME':temp,'XDG_CONFIG_HOME':str(config)}

            def invoke(action):
                return subprocess.run([sys.executable,str(backend),action,'--graphical'],
                                      input=str(source)+'\n',text=True,env=env,capture_output=True)

            result = invoke('copy')
            self.assertEqual(result.returncode,0,result.stderr)
            target = destination/source.name
            self.assertEqual(target.read_text(),'first')
            source.write_text('second')
            self.assertNotEqual(invoke('move').returncode,0)
            self.assertEqual(target.read_text(),'first')
            self.assertEqual(source.read_text(),'second')
            target.unlink()
            self.assertEqual(invoke('move').returncode,0)
            self.assertEqual(target.read_text(),'second')
            self.assertFalse(source.exists())


@unittest.skipUnless(os.environ.get('ZSH_BOOKMARK_FIXTURE'),'Reviewed desktop inputs unavailable')
class Receiver(unittest.TestCase):
    invoke = previous.Receiver.invoke
    report = previous.Receiver.report
    inventory = previous.Receiver.inventory

    def setUp(self):
        previous.prior.prior.prior.shared.Receiver.setUp(self)
        fixture = Path(os.environ['ZSH_BOOKMARK_FIXTURE'])
        for path in fixture.rglob('*'):
            if path.is_file():
                destination = self.home/path.relative_to(fixture)
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,destination)
        self.env['XDG_CONFIG_HOME'] = str(self.home/'.config')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.artifact = Path(os.environ.get('ZSH_BOOKMARK_ARTIFACT') or Path(temp.name)/'update.py')
        if 'ZSH_BOOKMARK_ARTIFACT' not in os.environ:
            builder.build('HEAD',self.artifact)

    def test_guarded_install_repeat_receipt_and_rollback(self):
        before = self.inventory()
        code, result = self.invoke('--plan')
        self.assertEqual(code,0,self.error)
        self.assertEqual(self.inventory(),before)
        code, result = self.invoke()
        self.assertEqual(code,0,self.error)
        report = self.report()
        expected = {*builder.PINS,builder.HELPER,builder.GENERATOR,builder.SHORTCUTS,builder.INPUTRC,
                    *(builder.ZSH+n for n in (*builder.TABLES,*builder.OUTPUTS))}
        self.assertEqual(set(report['installed']),expected)
        self.assertTrue(report['protected_preserved'])
        self.assertEqual((self.home/builder.INPUTRC).read_bytes(),(self.home/builder.LEGACY_INPUTRC).read_bytes())
        with tarfile.open(Path(re.search(r'^Return archive: (.+)$',self.output,re.M)[1])) as archive:
            members = archive.getnames()
            self.assertFalse(any(n.startswith(('installed/.config/zsh/','before/.config/zsh/')) for n in members))
        for path in (builder.PROFILE,builder.ZSHRC,builder.ALIAS,builder.FUNCTIONS):
            check = subprocess.run(['zsh','-n',str(self.home/path)],capture_output=True)
            self.assertEqual(check.returncode,0,check.stderr)
        self.assertEqual(subprocess.run(['sh','-n',str(self.home/builder.NSXIV)]).returncode,0)
        after = self.inventory()
        self.assertEqual({p for p in before.keys()|after.keys() if before.get(p)!=after.get(p)},expected)
        self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(),after)
        journal = Path(result['transaction'])/'journal.json'
        self.assertEqual(self.invoke('--rollback',str(journal))[0],0,self.error)
        self.assertEqual(self.inventory(),before)

    def test_unsupported_source_and_destination_leave_everything_intact(self):
        profile = self.home/builder.PROFILE
        raw = profile.read_bytes()
        profile.write_bytes(raw+b'\n# personal edit\n')
        before = self.inventory()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),before)
        profile.write_bytes(raw)
        collision = self.home/builder.ZSH/'shortcutenvrc'
        collision.write_text('# user-owned\n')
        before = self.inventory()
        self.assertEqual(self.invoke()[0],1)
        self.assertEqual(self.inventory(),before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
