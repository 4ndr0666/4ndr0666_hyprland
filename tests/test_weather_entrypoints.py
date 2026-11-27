"""Actual shell entrypoints and real GNU timeout; network providers are fixtures."""
import json
import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
SOURCES=Path(os.environ.get('WEATHER_SCRIPT_ROOT',str(ROOT/'config/hypr/UserScripts')))


class WeatherShell(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='weather-shell-');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir();self.scripts=self.home/'helpers';self.scripts.mkdir()
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':/usr/bin:/bin'}
        for key in list(self.env):
            if key.startswith('WEATHER_'):self.env.pop(key)
        for name in ['WeatherWrap.sh','Weather.sh']:shutil.copyfile(SOURCES/name,self.scripts/name)
        self.config=self.home/'.config/hypr/UserConfigs/Weather.json';self.config.parent.mkdir(parents=True)
        p=self.bin/'timeout';p.write_text('''#!/usr/bin/python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:];assert a[0]=='--kill-after=2s' and a[1] in ['60s','30s'],a
with (Path(os.environ['HOME'])/'timeouts').open('a') as f:f.write(json.dumps(a)+'\\n')
os.execv('/usr/bin/timeout',['timeout','--kill-after=.1s','30s' if os.environ.get('LONG_WEATHER') else '.3s',*a[2:]])
''');p.chmod(0o755)
        self.dummy_primary('success')
        self.fallback=self.scripts/'Weather.sh';self.real_bash=self.fallback.read_bytes()
        self.fallback.write_text('''#!/usr/bin/env bash
printf '%s\\n' fallback >> "$HOME/calls"
printf '%s\\n' '{"text":"Fallback","alt":"Test","tooltip":"Test"}'
''')
        for name in ['ping','curl']:
            p=self.bin/name;p.write_text('#!/bin/sh\nprintf probe >> "$HOME/calls"\nexit 1\n');p.chmod(0o755)
    def dummy_primary(self,mode):
        (self.scripts/'Weather.py').write_text('''import json,os,sys,time
from pathlib import Path
h=Path(os.environ['HOME'])
with (h/'calls').open('a') as f:f.write('python\\n')
mode='''+repr(mode)+'''
if mode=='stall':
 (h/'backend-pid').write_text(str(os.getpid()));time.sleep(30)
if mode=='partial':print('{"text":');sys.exit(9)
if '--test' not in sys.argv:print(json.dumps({'text':'Cached','alt':'Test','tooltip':'Test'}))
''')
    def run_script(self,name='WeatherWrap.sh',*args,**env):
        p=subprocess.Popen(['bash',str(self.scripts/name),*args],env={**self.env,**env},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        try:out,err=p.communicate(timeout=8)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid,signal.SIGKILL);p.communicate();self.fail('Weather entrypoint escaped deadline')
        return p.returncode,out,err
    def calls(self):return (self.home/'calls').read_text().splitlines() if (self.home/'calls').exists() else []
    def native_bash(self):
        self.fallback.write_bytes(self.real_bash)
        p=self.bin/'curl';p.write_text('''#!/usr/bin/python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:];assert '--max-time' in a and a[a.index('--max-time')+1]=='8';assert '--connect-timeout' in a
h=Path(os.environ['HOME']);url=a[-1]
with (h/'urls').open('a') as f:f.write(url+'\\n')
if 'wttr.in/' not in url:sys.exit(90)
if os.environ.get('CURL_FAIL'):sys.exit(7)
unit='F' if '&u' in url else 'C'
place=os.environ.get('PROVIDER_PLACE','Test City');condition=os.environ.get('PROVIDER_CONDITION','Partly cloudy');temp='+21°'+unit
if os.environ.get('BAD_TEMP'):temp='not weather'
if '%0A' in url:print(place+'\\n'+condition+'\\n'+temp)
elif 'format=%25l' in url:print(place)
elif 'format=%25C' in url:print(condition)
elif 'format=%25t' in url:print(temp)
else:sys.exit(8)
''');p.chmod(0o755)
    def test_wrapper_uses_primary_without_rejecting_cached_output_on_failed_ping(self):
        code,out,err=self.run_script();self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['text'],'Cached');self.assertEqual(self.calls(),['python'])
    def test_primary_partial_failure_cannot_prepend_to_fallback_json(self):
        self.dummy_primary('partial');code,out,err=self.run_script();self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['text'],'Fallback');self.assertEqual(self.calls(),['python','fallback'])
    def test_backend_deadline_uses_fallback_once(self):
        self.dummy_primary('stall');code,out,err=self.run_script();self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['text'],'Fallback');self.assertEqual(self.calls(),['python','fallback'])
    def test_manual_backend_test_mode_keeps_empty_success_output(self):
        code,out,err=self.run_script('WeatherWrap.sh','--test');self.assertEqual(code,0,err);self.assertEqual(out,'');self.assertEqual(self.calls(),['python'])
    def test_fixed_preferences_and_units_reach_bash_without_ip_lookup(self):
        self.native_bash();self.config.write_text(json.dumps({'place':'Fixed City, Region'}))
        code,out,err=self.run_script('Weather.sh',WEATHER_UNITS='imperial');self.assertEqual(code,0,err);self.assertIn('°F',json.loads(out)['text']);urls=(self.home/'urls').read_text();self.assertIn('Fixed%20City%2C%20Region',urls);self.assertNotIn('ipinfo',urls)
    def test_environment_place_and_coordinates_override_fixed_preferences(self):
        self.native_bash();self.config.write_text(json.dumps({'place':'Fixed City'}))
        code,out,err=self.run_script('Weather.sh',WEATHER_PLACE='Other/City & Region');self.assertEqual(code,0,err);self.assertIn('Other%2FCity%20%26%20Region',(self.home/'urls').read_text())
        code,out,err=self.run_script('Weather.sh',WEATHER_LAT='0',WEATHER_LON='0');self.assertEqual(code,0,err);self.assertIn('/0%2C0?',(self.home/'urls').read_text())
    def test_bash_output_escapes_control_quote_backslash_and_unicode(self):
        self.native_bash();place='Québec "City"\\name\ttab'
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='Test City',PROVIDER_PLACE=place);self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['alt'],place)
    def test_incompatible_units_are_not_used_after_network_failure(self):
        self.native_bash();cache=self.home/'.cache/rbn/Weather.sh-Test_City_';cache.parent.mkdir(parents=True);cache.write_text('Test City\nSunny\n+21°C\n')
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='Test City',WEATHER_UNITS='imperial',CURL_FAIL='1');self.assertEqual(code,1);self.assertNotIn('°C',json.loads(out)['text']);self.assertEqual(cache.read_text(),'Test City\nSunny\n+21°C\n')
    def test_invalid_preferences_refuse_before_any_network(self):
        self.native_bash()
        for raw in ['{broken','{"place":false}','{"place":"bad\\nplace"}']:
            self.config.write_text(raw);code,out,err=self.run_script('Weather.sh');self.assertEqual(code,1);self.assertEqual(json.loads(out)['alt'],'Unavailable');self.assertFalse((self.home/'urls').exists())
    def test_linked_weather_cache_is_preserved(self):
        self.native_bash();folder=self.home/'.cache/rbn';folder.mkdir(parents=True);private=self.home/'private';private.write_text('private data');pin=hashlib.sha256(b'Test City\0\0metric').hexdigest();(folder/('Weather.sh-Test_City_-'+pin)).symlink_to(private)
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='Test City');self.assertEqual(code,1);self.assertEqual(private.read_text(),'private data');self.assertFalse((self.home/'urls').exists())
    def test_atomic_bash_cache_failure_keeps_prior_complete_weather(self):
        self.native_bash();cache=self.home/'.cache/rbn/Weather.sh-Test_City_';cache.parent.mkdir(parents=True);cache.write_text('Test City\nSunny\n+11°C\n');os.utime(cache,(1,1))
        p=self.bin/'mv';p.write_text('#!/bin/sh\nexit 8\n');p.chmod(0o755)
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='Test City');self.assertEqual(code,0,err);self.assertIn('11°C',json.loads(out)['text']);self.assertEqual(cache.read_text(),'Test City\nSunny\n+11°C\n');self.assertEqual(list(cache.parent.iterdir()),[cache])
    def isolate_path(self,extra=()):
        folder=self.home/'isolated-bin';folder.mkdir()
        for name in ['bash','dirname','mktemp','cat','rm','rmdir','awk','tr','sed','stat','date','tail','grep','mv','head','sha256sum',*extra]:
            target=shutil.which(name);self.assertIsNotNone(target);(folder/name).symlink_to(target)
        for name in ['timeout','curl']:
            (folder/name).symlink_to(self.bin/name)
        self.env['PATH']=str(folder)
    def test_no_python_wrapper_fallback_still_works(self):
        self.isolate_path();code,out,err=self.run_script();self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['text'],'Fallback');self.assertEqual(self.calls(),['fallback'])
    def test_no_python_or_jq_legacy_explicit_city_still_works(self):
        self.native_bash();self.isolate_path();code,out,err=self.run_script('Weather.sh',WEATHER_CITY='City/Region & Country');self.assertEqual(code,0,err);self.assertIn('21°C',json.loads(out)['text']);self.assertIn('City%2FRegion%20%26%20Country',(self.home/'urls').read_text())
    def test_fixed_preferences_without_python_use_real_jq_decoder(self):
        self.native_bash();self.config.write_text(json.dumps({'place':' Fixed City, Region '}));self.isolate_path(['jq']);code,out,err=self.run_script('Weather.sh');self.assertEqual(code,0,err);self.assertIn('Fixed%20City%2C%20Region',(self.home/'urls').read_text())
    def test_sanitized_name_collisions_do_not_reuse_another_city(self):
        self.native_bash()
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='City/Region',PROVIDER_PLACE='First');self.assertEqual(code,0,err)
        code,out,err=self.run_script('Weather.sh',WEATHER_CITY='City?Region',PROVIDER_PLACE='Second');self.assertEqual(code,0,err);self.assertEqual(json.loads(out)['alt'],'Second');self.assertEqual(len((self.home/'urls').read_text().splitlines()),2)
    def test_wrapper_cancellation_drains_owned_backend_and_does_not_launch_fallback(self):
        self.dummy_primary('stall');child=subprocess.Popen(['bash',str(self.scripts/'WeatherWrap.sh')],env={**self.env,'LONG_WEATHER':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        marker=self.home/'backend-pid'
        try:
            deadline=time.monotonic()+3
            while (not marker.exists() or not marker.stat().st_size) and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(marker.exists());pid=int(marker.read_text());child.terminate();child.communicate(timeout=3);self.assertEqual(child.returncode,143);self.assertEqual(self.calls(),['python'])
            proc=Path('/proc')/str(pid)/'stat';self.assertTrue(not proc.exists() or proc.read_text().rsplit(')',1)[1].split()[0]=='Z')
        finally:
            if child.poll() is None:os.killpg(child.pid,signal.SIGKILL);child.communicate()

if __name__=='__main__':unittest.main(verbosity=2)
