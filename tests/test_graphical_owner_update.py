"""Exercise actual generated receiver and shared file transactions; fake --check only."""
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
import build_graphical_owner_update as builder


class Receiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup);cls.artifact=Path(os.environ['GRAPHICAL_OWNER_ARTIFACT']) if os.environ.get('GRAPHICAL_OWNER_ARTIFACT') else Path(cls.temp.name)/'update.py'
        if not os.environ.get('GRAPHICAL_OWNER_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)/"home user's";self.root=self.home/'.config/hypr';(self.root/'UserScripts').mkdir(parents=True)
        self.file=self.root/'UserScripts/4ndr0init.sh';self.file.write_bytes((ROOT/builder.FIX/'4ndr0init.sh').read_bytes());self.file.chmod(0o755)
        (self.root/'hyprland.lua').write_bytes((ROOT/'tests/fixtures/personal-paths/idle-origin-desktop/hyprland.lua').read_bytes())
        (self.root/'hypridle.conf').write_text('personal policy\n');(self.root/'configs').mkdir();(self.root/'configs/Startup_Apps.lua').write_text('personal startup commands\n')
        self.env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.home/'.local/state'),'PYTHONDONTWRITEBYTECODE':'1'};self.before=self.inventory();self.check_exit=0
    def inventory(self):return {str(p.relative_to(self.root)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.root.rglob('*') if p.is_file() and not p.is_symlink()}
    def invoke(self,*args):
        out,err=io.StringIO(),io.StringIO();actual_run=subprocess.run;self.calls=[]
        def run(argv,*args,**kwargs):
            self.calls.append(argv)
            if argv==['bash','-n']:return actual_run(argv,*args,**kwargs)
            self.assertEqual(argv,['bash',str(self.file),'--check'])
            return subprocess.CompletedProcess(argv,self.check_exit,json.dumps({'status':'OBSERVED','waybar_pids':[42]}),'diagnostic' if self.check_exit else '')
        with mock.patch.object(socket,'gethostname',return_value='theworkpc'),mock.patch.object(Path,'home',return_value=self.home),mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(sys,'argv',[str(self.artifact),*args]),mock.patch.object(subprocess,'run',side_effect=run),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            try:runpy.run_path(str(self.artifact),run_name='__main__');code=0
            except SystemExit as error:code=error.code
        self.output=out.getvalue();self.error=err.getvalue();j=json.JSONDecoder().raw_decode(self.output)[0] if self.output.strip() else {};return code,j
    def report(self):
        path=Path(re.search(r'^Return archive: (.+)$',self.output,re.M)[1])
        expected=re.search(r'^SHA256: (.+)$',self.output,re.M)[1];self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected)
        with tarfile.open(path) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        manifest={}
        for line in blobs['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),digest);manifest[name]=digest
        self.assertEqual(set(manifest),set(blobs)-{'SHA256SUMS'});return json.loads(blobs['report.json'])
    def test_actual_receiver_changes_only_initializer_and_records_all_protected_identities(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory();self.assertEqual({k for k in after if after[k]!=self.before[k]},{'UserScripts/4ndr0init.sh'});self.assertEqual(self.file.read_bytes(),(ROOT/'config/hypr/UserScripts/4ndr0init.sh').read_bytes());self.assertEqual(self.file.stat().st_mode&0o777,0o755)
        r=self.report();self.assertTrue(r['protected_preserved']);self.assertEqual(r['protected_before'],r['protected_after']);self.assertEqual(r['ownership_check']['argv'][-1],'--check');self.assertEqual(len(r['file_journal']['files']),1);self.assertIsNone(j['next_session_command'])
    def test_repeat_and_guarded_rollback_restore_literal_original_and_mode(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);after=self.inventory();journal=str(Path(j['transaction'])/'journal.json');code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'ALREADY_REPAIRED');self.assertEqual(self.inventory(),after)
        code,j=self.invoke('--rollback',journal);self.assertEqual(code,0,self.error);self.assertEqual(self.inventory(),self.before)
    def test_unknown_initializer_is_preserved_and_exported_for_review(self):
        self.file.write_bytes(self.file.read_bytes()+b'# newer personal edit\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before);self.assertEqual(self.calls,[]);self.assertEqual(self.report()['installation']['status'],'PRECHECK_STOPPED')
    def test_symlink_hardlink_and_unknown_loader_refuse_all_configuration_changes(self):
        self.file.unlink();private=self.home/'private';private.write_text('keep');self.file.symlink_to(private);before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertTrue(self.file.is_symlink());self.assertEqual(private.read_text(),'keep');self.assertEqual(self.inventory(),before)
        self.file.unlink();os.link(private,self.file);code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(private.read_text(),'keep');self.file.unlink();self.file.write_bytes(self.before['UserScripts/4ndr0init.sh'][0]);self.file.chmod(0o755)
        loader=self.root/'hyprland.lua';loader.write_bytes(loader.read_bytes()+b'-- local new loader\n');before=self.inventory();code,j=self.invoke();self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_later_edit_blocks_file_rollback(self):
        code,j=self.invoke();self.assertEqual(code,0,self.error);self.file.write_bytes(self.file.read_bytes()+b'# user edited after install\n');before=self.inventory();code,j=self.invoke('--rollback',str(Path(j['transaction'])/'journal.json'));self.assertEqual(code,1);self.assertEqual(self.inventory(),before)
    def test_read_only_diagnostic_failure_keeps_truthful_installed_pending_state(self):
        self.check_exit=1;code,j=self.invoke();self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'INSTALLED_ACCEPTANCE_PENDING');r=self.report();self.assertEqual(r['ownership_check']['exit'],1);self.assertEqual(r['runtime'],'DEFAULT_STARTUP_NOT_EXECUTED;NEXT_SESSION_ACCEPTANCE_PENDING');self.assertIn('diagnostic',r['ownership_check']['stderr'])
    def test_plan_and_help_never_run_live_initializer_or_change_config(self):
        code,j=self.invoke('--plan');self.assertEqual(code,0,self.error);self.assertEqual(j['status'],'PLAN_READY');self.assertEqual(self.inventory(),self.before);self.assertFalse(any(x[-1]=='--check' for x in self.calls))
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--help'],capture_output=True,text=True,env=self.env,timeout=5);self.assertEqual(p.returncode,0,p.stderr);self.assertIn('Common commands:',p.stdout)


if __name__=='__main__':unittest.main(verbosity=2)
