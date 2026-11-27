"""Run the manual-lock entrypoint without touching a real login session."""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=Path(os.environ.get('LOCK_WEATHER_HELPER',str(ROOT/'config/hypr/scripts/LockScreen.sh')))


class LockWeather(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='lock-path-');self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"home user's";self.home.mkdir();self.bin=self.home/'bin';self.bin.mkdir()
        self.env=dict(os.environ,HOME=str(self.home),PATH=str(self.bin)+':/usr/bin:/bin',XDG_STATE_HOME=str(self.home/'.local/state'))
        p=self.bin/'python3';p.write_text('''#!/usr/bin/python3
import json,os,sys,time
from pathlib import Path
assert sys.argv[1]=='-c' and 'def request_lock():' in sys.argv[2]
h=Path(os.environ['HOME'])
with (h/'events').open('a') as f:f.write(json.dumps(['lock','current-compositor'])+'\\n')
if os.environ.get('STALL_LOCK'):time.sleep(30)
sys.exit(int(os.environ.get('FAIL_LOCK','0')))
''');p.chmod(0o755)
        # Explicit deadline adapter: retain the production argv oracle but use
        # real GNU timeout with a shorter fixture deadline for stalled providers.
        p=self.bin/'timeout';p.write_text('''#!/usr/bin/python3
import json,os,sys
from pathlib import Path
a=sys.argv[1:];assert a[0]=='--kill-after=2s' and a[1] in ['10s','15s'],a
with (Path(os.environ['HOME'])/'deadlines').open('a') as f:f.write(json.dumps(a)+'\\n')
os.execv('/usr/bin/timeout',['timeout','--kill-after=.1s','30s' if os.environ.get('LONG_DEADLINE') else '.2s',*a[2:]])
''');p.chmod(0o755)
        self.weather=self.home/'.config/hypr/UserScripts/WeatherWrap.sh';self.weather.parent.mkdir(parents=True)
        self.weather.write_text('''#!/usr/bin/env bash
printf '%s\\n' weather >> "$HOME/events"
if [[ -n "${STALL_WEATHER:-}" ]]; then sleep 30 & printf '%s\\n' "$!" > "$HOME/weather-child"; wait "$!"; fi
exit "${FAIL_WEATHER:-0}"
''')
    def invoke(self,*args,**env):
        child=subprocess.Popen(['bash',str(SCRIPT),*args],env={**self.env,**env},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        try:out,err=child.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid,signal.SIGKILL);child.communicate();self.fail('Entrypoint did not bound provider work')
        return child.returncode,out,err
    def events(self):return (self.home/'events').read_text().splitlines() if (self.home/'events').exists() else []
    def test_lock_request_precedes_optional_weather(self):
        code,out,err=self.invoke();self.assertEqual(code,0,err);self.assertEqual(self.events(),['["lock", "current-compositor"]','weather'])
        a=[json.loads(v) for v in (self.home/'deadlines').read_text().splitlines()];self.assertEqual([v[1] for v in a],['10s','15s'])
    def test_lock_failure_skips_weather_and_preserves_exit(self):
        code,out,err=self.invoke(FAIL_LOCK='7');self.assertEqual(code,7);self.assertEqual(self.events(),['["lock", "current-compositor"]']);self.assertIn('unconfirmed',err)
    def test_weather_failure_is_optional_and_does_not_reissue_lock(self):
        code,out,err=self.invoke(FAIL_WEATHER='8');self.assertEqual(code,0,err);self.assertEqual(len(self.events()),2);self.assertIn('weather',err.lower())
    def test_missing_weather_is_optional(self):
        self.weather.unlink();code,out,err=self.invoke();self.assertEqual(code,0,err);self.assertEqual(self.events(),['["lock", "current-compositor"]'])
    def test_lock_deadline_skips_weather_without_claiming_locked(self):
        code,out,err=self.invoke(STALL_LOCK='1');self.assertEqual(code,124);self.assertEqual(self.events(),['["lock", "current-compositor"]']);self.assertIn('unconfirmed',err)
    def test_weather_deadline_keeps_successful_lock_request(self):
        code,out,err=self.invoke(STALL_WEATHER='1');self.assertEqual(code,0,err);self.assertEqual(self.events(),['["lock", "current-compositor"]','weather'])
    def test_help_and_invalid_args_do_not_request_lock_or_weather(self):
        for args,code in [(('--help',),0),(('unexpected',),2)]:
            status,out,err=self.invoke(*args);self.assertEqual(status,code);self.assertIn('LockScreen.sh',out+err);self.assertFalse(self.events())
    def test_cancellation_stops_only_owned_optional_weather_group(self):
        child=subprocess.Popen(['bash',str(SCRIPT)],env={**self.env,'LONG_DEADLINE':'1','STALL_WEATHER':'1'},stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
        marker=self.home/'weather-child'
        try:
            deadline=time.monotonic()+3
            while not marker.exists() and time.monotonic()<deadline:time.sleep(.01)
            self.assertTrue(marker.exists());pid=int(marker.read_text());child.terminate();child.communicate(timeout=3);self.assertEqual(child.returncode,143)
            statfile=Path('/proc')/str(pid)/'stat'
            # The direct timeout child may exit before a signaled descendant is
            # scheduled to complete termination. Assert bounded disappearance,
            # not one immediately sampled /proc state.
            deadline=time.monotonic()+1
            while statfile.exists() and time.monotonic()<deadline:
                try:
                    if statfile.read_text().rsplit(')',1)[1].split()[0]=='Z':break
                except FileNotFoundError:break
                time.sleep(.01)
            self.assertTrue(not statfile.exists() or statfile.read_text().rsplit(')',1)[1].split()[0]=='Z','weather descendant still running after cleanup deadline')
        finally:
            if child.poll() is None:os.killpg(child.pid,signal.SIGKILL);child.communicate()

if __name__=='__main__':unittest.main(verbosity=2)
