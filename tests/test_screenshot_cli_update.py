"""Actual shared file transactions; only bash -n may execute during the update."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_screenshot_cli_update as builder


class Receiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup);cls.artifact=Path(os.environ['SCREENSHOT_CLI_ARTIFACT']) if os.environ.get('SCREENSHOT_CLI_ARTIFACT') else Path(cls.temp.name)/'update.py'
        if not os.environ.get('SCREENSHOT_CLI_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)/"home user's";self.root=self.home/'.config/hypr';(self.root/'scripts').mkdir(parents=True)
        self.file=self.root/'scripts/ScreenShot.sh';self.file.write_bytes(builder.blob(builder.DESTINATION_RELEASE,builder.SCRIPT));self.file.chmod(0o755)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/personal-paths/idle-origin-desktop/hyprland.lua').read_bytes());(self.root/'hypridle.conf').write_text('personal policy\n')
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'};self.before=self.inventory()
    def inventory(self):return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file() and not p.is_symlink()}
    def invoke(self,*args):
        out,err=io.StringIO(),io.StringIO();actual=subprocess.run
        def run(argv,*args,**kwargs):self.assertEqual(argv,['bash','-n'],'No screenshots, clipboard, GUI or runtime actions during update');return actual(argv,*args,**kwargs)
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),mock.patch.object(subprocess,'run',side_effect=run),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as error:code=error.code
        self.output=out.getvalue();self.error=err.getvalue();j=json.JSONDecoder().raw_decode(self.output)[0] if self.output.strip() else {};return code,j
    def report(self):
        path=Path(re.search(r'^Return archive: (.+)$',self.output,re.M)[1]);self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),re.search(r'^SHA256: (.+)$',self.output,re.M)[1])
        with tarfile.open(path) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        names=set()
        for line in blobs['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),digest);names.add(name)
        self.assertEqual(names,set(blobs)-{'SHA256SUMS'});return json.loads(blobs['report.json'])
    def test_apply_changes_only_the_exact_script_and_records_all_protected_identities(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory();self.assertEqual({k for k in after if after[k]!=self.before[k]},{'scripts/ScreenShot.sh'});self.assertEqual(self.file.read_bytes(),(ROOT/'config/hypr/scripts/ScreenShot.sh').read_bytes());self.assertEqual(self.file.stat().st_mode&0o777,0o755)
        r=self.report();self.assertTrue(r['protected_preserved']);self.assertEqual(r['protected_before'],r['protected_after']);self.assertEqual(len(r['file_journal']['rows']),1);self.assertEqual(r['runtime'],'NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING');self.assertIsNone(j['next_session_command'])
    def test_repeat_and_guarded_rollback_restore_original_bytes_and_mode(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory();journal=str(Path(j['transaction'])/'journal.json');code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),after)
        code,j=self.invoke('--rollback',journal);self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
    def test_original_desktop_capture_still_upgrades(self):
        originals = {
            'desktop capture': (ROOT/builder.FIX/'ScreenShot.sh').read_bytes(),
            'initial repair': builder.blob(builder.INSTALLED, builder.SCRIPT),
        }
        for label, raw in originals.items():
            with self.subTest(starting_from=label):
                self.file.write_bytes(raw)
                before = self.inventory()
                code, result = self.invoke()
                self.assertEqual(code, 0, self.error)
                self.assertEqual(self.file.read_bytes(), (ROOT/builder.SCRIPT).read_bytes())
                journal = Path(result['transaction'])/'journal.json'
                self.assertEqual(self.invoke('--rollback', str(journal))[0], 0, self.error)
                self.assertEqual(self.inventory(), before)

    def test_unknown_edit_is_preserved_and_receipt_is_still_returned(self):
        self.file.write_bytes(self.file.read_bytes()+b'# newer personal edit\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);self.assertEqual(self.report()['installation']['status'],'PRECHECK_STOPPED')
    def test_menu_receiver_applies_only_reviewed_menu_and_restores_it(self):
        supplied = os.environ.get('ROFI_SCREENSHOT_ARTIFACT')
        self.artifact = Path(supplied) if supplied else Path(self.tmp.name)/'menu-update.py'
        if not supplied:
            builder.build('HEAD', self.artifact, menu=True)
        menu = self.root/'UserScripts/RofiScreenshot.sh'
        menu.parent.mkdir()
        original = builder.blob(builder.MENU_BASE, builder.MENU_SCRIPT)
        menu.write_bytes(original)
        menu.chmod(0o755)
        before = self.inventory()
        code, result = self.invoke()
        self.assertEqual(code, 0, self.error)
        changed = {name for name, identity in self.inventory().items() if before[name] != identity}
        self.assertEqual(changed, {'UserScripts/RofiScreenshot.sh'})
        self.assertEqual(menu.read_bytes(), (ROOT/builder.MENU_SCRIPT).read_bytes())
        receipt = self.report()
        self.assertEqual(set(receipt['installed']), {'.'+builder.MENU_SCRIPT})
        self.assertTrue(receipt['protected_preserved'])
        self.assertEqual(self.invoke()[1]['status'], 'ALREADY_REPAIRED')
        journal = Path(result['transaction'])/'journal.json'
        self.assertEqual(self.invoke('--rollback', str(journal))[0], 0, self.error)
        self.assertEqual(self.inventory(), before)
        menu.write_bytes(original+b'\n# newer menu edit\n')
        edited = self.inventory()
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.inventory(), edited)

    def test_symlink_hardlink_and_nonexecutable_script_preserve_all_user_state(self):
        self.file.unlink();private=self.home/'private';private.write_text('keep');self.file.symlink_to(private);code,j=self.invoke();self.assertEqual(code,1);self.assertTrue(self.file.is_symlink());self.assertEqual(private.read_text(),'keep')
        self.file.unlink();os.link(private,self.file);code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(private.read_text(),'keep');self.file.unlink();self.file.write_bytes(self.before['scripts/ScreenShot.sh'][0]);self.file.chmod(0o644);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_later_user_edit_blocks_rollback(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);self.file.write_bytes(self.file.read_bytes()+b'# after installation edit\n');before=self.inventory();code,j=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_plan_help_and_unknown_loader_do_not_execute_or_change_anything(self):
        code,j=self.invoke('--plan');self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before)
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--help'],capture_output=True,text=True,env=self.env,timeout=5);self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout)
        loader=self.root/'hyprland.lua';loader.write_bytes(loader.read_bytes()+b'-- local edit\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)


if __name__=='__main__':unittest.main(verbosity=2)
