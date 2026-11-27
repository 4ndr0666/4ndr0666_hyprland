"""Guarded lock helper receiver. No lock or weather service is ever executed."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_lock_weather_update as builder
spec=importlib.util.spec_from_file_location('keyboard_receiver_fixture',ROOT/'tests/test_keyboard_global_update.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class Receiving(unittest.TestCase):
    inventory=fixture.Receiving.inventory
    invoke=fixture.Receiving.invoke
    report=fixture.Receiving.report
    calls=fixture.Receiving.calls
    switches=fixture.Receiving.switches
    put=fixture.Receiving.put
    test_repeat_unique_receipts_and_guarded_rollback=fixture.Receiving.test_repeat_unique_receipts_and_guarded_rollback
    test_unreviewed_helper_or_loader_stops_all_source_writes=fixture.Receiving.test_unreviewed_helper_or_loader_stops_all_source_writes
    test_plan_does_not_install_or_query=fixture.Receiving.test_plan_does_not_install_or_query
    test_linked_helper_is_preserved_not_invoked=fixture.Receiving.test_linked_helper_is_preserved_not_invoked
    test_rollback_refuses_later_personal_edits=fixture.Receiving.test_rollback_refuses_later_personal_edits
    test_real_cli_help_and_unreviewed_host_plan_preserve_target=fixture.Receiving.test_real_cli_help_and_unreviewed_host_plan_preserve_target

    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.shared.cleanup)
        cls.artifact=Path(os.environ['LOCK_WEATHER_UPDATE_ARTIFACT']) if os.environ.get('LOCK_WEATHER_UPDATE_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('LOCK_WEATHER_UPDATE_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        fixture.Receiving.setUp(self)
        self.helper=self.root/'scripts/LockScreen.sh';self.helper.write_bytes(builder.parent.blob(builder.BASE,'config/hypr/scripts/LockScreen.sh'));self.helper.chmod(0o755)
        (self.root/'hypridle.conf').write_text('# user lock policy preserved\n')
        for name in ['WeatherWrap.sh','Weather.sh','Weather.py']:
            p=self.root/'UserScripts'/name;p.write_text('touch "$HOME/SHOULD_NOT_RUN"\n')
        for name in ['loginctl','hypridle','hyprlock']:
            p=self.bin/name;p.write_text('#!/bin/sh\ntouch "$HOME/SHOULD_NOT_RUN"\nexit 99\n');p.chmod(0o755)
        p=self.bin/'pgrep';p.write_text('#!/bin/sh\nexit 1\n');p.chmod(0o755)
        self.before=self.inventory()
    def test_only_lock_helper_changes_and_sources_are_returned_without_execution(self):
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,blobs=self.report(out);after=self.inventory()
        self.assertEqual({k for k in set(after)|set(self.before) if after.get(k)!=self.before.get(k)},{'scripts/LockScreen.sh'})
        self.assertEqual(blobs['helper-before/LockScreen.sh'],self.before['scripts/LockScreen.sh'][0]);self.assertTrue(r['helper_capture_consistent']);self.assertTrue(r['protected_preserved']);self.assertEqual(len(r['file_journal']['rows']),1)
        self.assertEqual(r['shell_syntax']['exit'],0);self.assertEqual(r['configerrors']['exit'],0);self.assertFalse((self.home/'SHOULD_NOT_RUN').exists());self.assertEqual(self.calls(),[['configerrors']])
        for name in ['hypridle.conf','UserScripts/WeatherWrap.sh','UserScripts/Weather.py','UserScripts/Weather.sh']:self.assertEqual(blobs['source/'+name],self.before[name][0])
    def test_absent_weather_does_not_create_or_run_it(self):
        (self.root/'UserScripts/WeatherWrap.sh').unlink();before=self.inventory()
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,blobs=self.report(out);self.assertEqual(r['sources']['UserScripts/WeatherWrap.sh'],{'kind':'absent'});self.assertTrue(r['protected_preserved']);self.assertNotIn('source/UserScripts/WeatherWrap.sh',blobs);self.assertFalse((self.home/'SHOULD_NOT_RUN').exists())

if __name__=='__main__':unittest.main(verbosity=2)
