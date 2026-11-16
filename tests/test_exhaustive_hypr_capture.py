"""Read-only full-tree capture: inherited query guards plus distinct-copy/privacy checks."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_exhaustive_hypr_capture as builder
spec=importlib.util.spec_from_file_location('session_capture_fixture',ROOT/'tests/test_session_actions_capture.py')
fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Capture(fixture.Capture):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact=Path(os.environ['EXHAUSTIVE_HYPR_ARTIFACT']) if os.environ.get('EXHAUSTIVE_HYPR_ARTIFACT') else Path(cls.temp.name)/'capture.py'
        if not os.environ.get('EXHAUSTIVE_HYPR_ARTIFACT'):builder.build('HEAD',cls.artifact)
        cls.module=types.ModuleType('full_capture');cls.module.__file__=str(cls.artifact)
        exec(compile(cls.artifact.read_text(),str(cls.artifact),'exec'),cls.module.__dict__)

    def test_all_398_tree_files_have_distinct_evidence_slots(self):
        tree=json.loads((ROOT/builder.FIXTURE).read_text())
        outer=self.home/'.config/hypr/scripts/LockScreen.sh';outer.parent.mkdir(parents=True);outer.write_text('outer source\n')
        inner=self.home/'.config/hypr/hypr/scripts/LockScreen.sh';inner.parent.mkdir(parents=True);inner.write_text('nested source\n')
        code,r,commands,blobs=self.collect();self.assertEqual(code,0)
        self.assertEqual(r['tree_scope']['files'],398)
        self.assertTrue(set('.config/hypr/'+name for name in tree['files'])<=set(r['sources']))
        self.assertEqual(blobs['source/.config/hypr/scripts/LockScreen.sh'],b'outer source\n')
        self.assertEqual(blobs['source/.config/hypr/hypr/scripts/LockScreen.sh'],b'nested source\n')

    def test_symlink_parent_cannot_capture_external_contents(self):
        private=self.home/'private';private.mkdir();(private/'secret').write_text('private')
        (self.home/'.config').symlink_to(private,target_is_directory=True)
        with mock.patch.object(Path,'home',return_value=self.home),self.assertRaisesRegex(ValueError,'Symlink parent'):
            self.m.owned_source(self.home/'.config/secret')
        self.assertEqual((private/'secret').read_text(),'private')

    def test_private_lock_logs_are_read_without_execution_or_following_links(self):
        runtime=self.home/'runtime';runtime.mkdir(mode=0o700)
        log=runtime/'gup-manual-lock-test123.log';log.write_text('provider diagnostic\n');log.chmod(0o600)
        private=self.home/'private';private.write_text('keep');(runtime/'gup-manual-lock-linked.log').symlink_to(private)
        report={};blobs={}
        with mock.patch.dict(os.environ,{'XDG_RUNTIME_DIR':str(runtime)}):self.m.capture_lock_logs(report,blobs)
        self.assertEqual(blobs['diagnostics/'+log.name],b'provider diagnostic\n')
        self.assertNotIn('diagnostics/gup-manual-lock-linked.log',blobs)
        self.assertEqual(private.read_text(),'keep');self.assertEqual(log.read_text(),'provider diagnostic\n')

    def test_insecure_runtime_and_large_or_hardlinked_sources_are_not_read(self):
        runtime=self.home/'runtime';runtime.mkdir(mode=0o755);runtime.chmod(0o755);report={};blobs={}
        with mock.patch.dict(os.environ,{'XDG_RUNTIME_DIR':str(runtime)}):self.m.capture_lock_logs(report,blobs)
        self.assertIn('lock_logs_error',report);self.assertFalse(blobs)
        source=self.home/'large';source.write_bytes(b'x'*262145)
        with mock.patch.object(Path,'home',return_value=self.home),self.assertRaisesRegex(ValueError,'bounded regular'):self.m.owned_source(source)
        source.write_text('keep');os.link(source,self.home/'alias')
        with mock.patch.object(Path,'home',return_value=self.home),self.assertRaisesRegex(ValueError,'bounded regular'):self.m.owned_source(source)

    def test_aggregate_capture_budget_refuses_overflow(self):
        self.m.owned_source.total_bytes=16*1024*1024
        path=self.home/'source';path.write_text('one more byte')
        with mock.patch.object(Path,'home',return_value=self.home),self.assertRaisesRegex(ValueError,'Aggregate source capture limit'):self.m.owned_source(path)


if __name__=='__main__':unittest.main(verbosity=2)
