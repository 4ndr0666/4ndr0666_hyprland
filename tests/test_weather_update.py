"""Execute the actual receiving entrypoint and staged weather with fake HTTP only."""
import importlib.util
import json
import os
import runpy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import build_weather_update as builder
spec=importlib.util.spec_from_file_location('weather_receiver_base',ROOT/'tests/test_keyboard_global_update.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
spec=importlib.util.spec_from_file_location('weather_forecast_fixture',ROOT/'tests/test_weather_cache.py');weather_fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(weather_fixture)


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
        cls.artifact=Path(os.environ['WEATHER_UPDATE_ARTIFACT']) if os.environ.get('WEATHER_UPDATE_ARTIFACT') else Path(cls.shared.name)/'update.py'
        if not os.environ.get('WEATHER_UPDATE_ARTIFACT'):builder.build('HEAD',cls.artifact)
    def setUp(self):
        fixture.Receiving.setUp(self)
        for key in list(self.env):
            if key.startswith('WEATHER_'):self.env.pop(key)
        self.env['GUP_WEATHER_PLACE']='Example City, Region, Country'
        for name in builder.NAMES:
            path=self.root/'UserScripts'/name;path.write_bytes(builder.parent.blob(builder.BASE,'config/hypr/UserScripts/'+name));path.chmod(0o755)
        self.helper=self.root/'UserScripts/Weather.py';self.preference=self.root/'UserConfigs/Weather.json'
        (self.root/'scripts/LockScreen.sh').write_text('# protected lock\n');(self.root/'hypridle.conf').write_text('# protected idle\n')
        self.providers=self.home/'providers';self.providers.mkdir()
        fc=weather_fixture.forecast()
        (self.providers/'requests.py').write_text('''import json,os
from pathlib import Path
FORECAST='''+repr(fc)+'''
class Reply:
 def __init__(self,data):self.data=data
 def raise_for_status(self):pass
 def json(self):return self.data
 def iter_content(self,**kw):return iter([json.dumps(self.data).encode()])
 def close(self):pass
class Session:
 def __init__(self):self.headers={}
 def get(self,url,**kw):
  with (Path(os.environ['HOME'])/'provider-calls').open('a') as stream:stream.write(json.dumps({'url':url,'params':kw.get('params')})+'\\n')
  if os.environ.get('FAIL_FORECAST'):raise RuntimeError('fixture offline')
  if 'geocoding-api' in url:return Reply({'results':[{'latitude':45.,'longitude':-75.}]})
  if 'air-quality' in url:return Reply({'current':{'european_aqi':10}})
  if 'forecast' in url:return Reply(FORECAST)
  raise AssertionError('Unexpected HTTP request')
''')
        self.env['PYTHONPATH']=str(self.providers)
        p=self.bin/'curl';p.write_text('#!/bin/sh\nexit 7\n');p.chmod(0o755)
        self.before=self.inventory()
    def test_weather_sources_fixed_preference_and_preview_are_integrated(self):
        code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,blobs=self.report(out);after=self.inventory()
        changed={k for k in set(after)|set(self.before) if after.get(k)!=self.before.get(k)}
        self.assertEqual(changed,{'UserScripts/'+name for name in builder.NAMES}|{'UserConfigs/Weather.json'})
        self.assertTrue(r['protected_preserved']);self.assertTrue(r['cache_preserved_during_install']);self.assertTrue(r['helper_capture_consistent']);self.assertEqual(len(r['file_journal']['rows']),4)
        self.assertEqual(json.loads(self.preference.read_text())['place'],'Example City, Region, Country');self.assertEqual(self.preference.stat().st_mode&0o777,0o600)
        self.assertIn('12',r['weather_output']['text']);self.assertTrue((self.home/'.cache/open_meteo_cache.json').exists());self.assertEqual(self.calls(),[['configerrors']])
        for name in builder.NAMES:self.assertEqual(blobs['helper-before/'+name],self.before['UserScripts/'+name][0])
        self.assertNotIn('Example City',self.artifact.read_text(),'Personal fixed place must never be publicly embedded')
    def test_repeat_reuses_saved_place_without_input_or_environment(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);self.env.pop('GUP_WEATHER_PLACE');after=self.inventory()
        with mock.patch('builtins.input',side_effect=AssertionError('Must reuse saved place')):
            code,out,err=self.invoke();self.assertEqual(code,0,out+err);r,_,_=self.report(out);self.assertEqual(r['installation']['status'],'ALREADY_REPAIRED');self.assertEqual(after,self.inventory())
    def test_missing_noninteractive_place_and_invalid_values_preserve_all_sources(self):
        for value in [None,'','x'*201,'bad\nplace']:
            self.env.pop('GUP_WEATHER_PLACE',None)
            if value is not None:self.env['GUP_WEATHER_PLACE']=value
            code,out,err=self.invoke();self.assertEqual(code,1,out+err);self.assertEqual(self.inventory(),self.before);self.assertFalse((self.home/'provider-calls').exists())
    def test_first_run_can_prompt_once_before_any_active_file_change(self):
        self.env.pop('GUP_WEATHER_PLACE')
        with mock.patch.object(sys.stdin,'isatty',return_value=True),mock.patch('builtins.input',return_value='Local Choice, Country') as prompt:
            code,out,err=self.invoke();self.assertEqual(code,0,out+err);prompt.assert_called_once();self.assertEqual(json.loads(self.preference.read_text())['place'],'Local Choice, Country')
    def test_unknown_or_linked_preferences_are_preserved(self):
        self.preference.write_text('{"place":"old","custom":"preserve"}');before=self.inventory();code,out,err=self.invoke();self.assertEqual(code,1,out+err);self.assertEqual(before,self.inventory())
        self.preference.unlink();target=self.home/'private';target.write_text('secret');self.preference.symlink_to(target);code,out,err=self.invoke();self.assertEqual(code,1);self.assertTrue(self.preference.is_symlink());self.assertEqual(target.read_text(),'secret')
    def test_unavailable_preview_is_incomplete_not_a_false_success_or_rollback(self):
        self.env['FAIL_FORECAST']='1';code,out,err=self.invoke();self.assertEqual(code,3,out+err);r,_,_=self.report(out);self.assertEqual(r['installation']['status'],'INSTALLED_ACCEPTANCE_PENDING');self.assertEqual(r['preview']['exit'],0);self.assertEqual(self.preference.exists(),True)
    def test_process_context_exports_only_owned_idle_session_fields_and_config_paths(self):
        api=runpy.run_path(str(self.artifact),run_name='trusted_observer_test');proc=self.home/'proc';proc.mkdir();child=proc/'123';child.mkdir();parent=proc/'222';parent.mkdir();(parent/'comm').write_text('Hyprland')
        fields=['0']*20;fields[0]='S';fields[1]='222';fields[2]='333';fields[3]='444';fields[19]='555'
        (child/'stat').write_text('123 (hypridle) '+' '.join(fields));(child/'comm').write_text('hypridle')
        (child/'environ').write_bytes(b'PASSWORD=never-export\0HYPRLAND_INSTANCE_SIGNATURE=instance123\0WAYLAND_DISPLAY=wayland-1\0')
        (child/'cmdline').write_bytes(b'hypridle\0-c\0/home/user/idle.conf\0--unknown\0never-export\0')
        context=api['owned_hypridle_context'](proc);self.assertTrue(context['scan_complete']);self.assertEqual(len(context['matches']),1);self.assertNotIn('never-export',json.dumps(context));self.assertEqual(context['matches'][0]['parent_comm'],'Hyprland');self.assertEqual(context['matches'][0]['config_arguments'],['/home/user/idle.conf'])
    def test_environment_override_is_preserved_and_fixed_preference_acceptance_stays_open(self):
        self.env['WEATHER_PLACE']='Temporary Override, Country';code,out,err=self.invoke();self.assertEqual(code,3,out+err);r,_,_=self.report(out);self.assertTrue(r['fixed_place_overridden']);self.assertEqual(json.loads(self.preference.read_text())['place'],'Example City, Region, Country');self.assertIn('Temporary Override',r['weather_output']['tooltip'])

if __name__=='__main__':unittest.main(verbosity=2)
