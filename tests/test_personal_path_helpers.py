"""Exercise personal launcher/provider boundaries without running real applications."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
class PersonalPathTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='personal helper ');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.home=self.base/'home with spaces';self.home.mkdir()
        self.scripts=self.home/'.config/hypr/UserScripts';self.scripts.mkdir(parents=True)
        for name in ['kitty4ndr0666','alacritty4ndr0666','alacritty4ndr066','asroot','rofi_askpass','RofiSearch.sh']:
            shutil.copy2(ROOT/'config/hypr/UserScripts'/name,self.scripts/name)
        self.bin=self.base/'fake providers';self.bin.mkdir();self.capture=self.base/'argv.json'
        stub='''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
if name=='rofi':
    if os.environ.get('ROFI_STATUS'):
        raise SystemExit(int(os.environ['ROFI_STATUS']))
    if 'SEARCH_QUERY' in os.environ:
        print(os.environ['SEARCH_QUERY']);raise SystemExit(0)
Path(os.environ['CAPTURE']).write_text(json.dumps({'program':name,'argv':sys.argv[1:],'askpass':os.environ.get('SUDO_ASKPASS')}))
'''
        for name in ['kitty','alacritty','sudo','rofi','xdg-open','pkill','pgrep','notify-send']:
            p=self.bin/name;p.write_text(stub);p.chmod(0o700)
        self.env={**os.environ,'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'.config'),'PATH':str(self.bin)+':'+os.environ['PATH'],'CAPTURE':str(self.capture)}
    def run_helper(self,name,*args,**env):
        return subprocess.run(['bash',str(self.scripts/name),*args],env={**self.env,**env},capture_output=True,text=True,timeout=10)
    def recorded(self):
        # xdg-open intentionally runs asynchronously; wait for its actual argv
        # receipt rather than assuming it ran before the launcher returned.
        deadline=time.monotonic()+3
        while True:
            try:return json.loads(self.capture.read_text())
            except (FileNotFoundError,json.JSONDecodeError):
                if time.monotonic()>=deadline:raise
                time.sleep(0.01)
    def test_kitty_modes_keep_config_and_argument_boundaries(self):
        config=self.home/'.config/kitty/kitty.conf';config.parent.mkdir();config.write_text('# personal')
        for mode,klass in [('-f','kitty-float'),('-F','kitty-fullscreen')]:
            result=self.run_helper('kitty4ndr0666',mode,'sh','-c','printf "literal spaces"')
            self.assertEqual(result.returncode,0,result.stderr);args=self.recorded()['argv']
            self.assertIn(str(config),args);self.assertIn(klass,args);self.assertEqual(args[-3:],['sh','-c','printf "literal spaces"'])
            self.assertNotIn(mode,args)
    def test_kitty_without_custom_config_uses_default_and_preserves_args(self):
        result=self.run_helper('kitty4ndr0666','--title','two words')
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(self.recorded()['argv'],['--title','two words'])
    def test_original_alacritty_name_reaches_real_provider_for_both_modes(self):
        for mode,klass in [('-f','alacritty-float,alacritty-float'),('-F','alacritty-fullscreen,alacritty-fullscreen')]:
            p=self.run_helper('alacritty4ndr066',mode,'-e','printf','literal spaces')
            self.assertEqual(p.returncode,0,p.stderr);row=self.recorded();self.assertEqual(row['program'],'alacritty');self.assertIn(klass,row['argv']);self.assertEqual(row['argv'][-3:],['-e','printf','literal spaces'])
    def test_asroot_uses_adjacent_askpass_and_keeps_full_command(self):
        p=self.run_helper('asroot','/path with spaces/app','--flag','two words','$(touch should-not-run)')
        self.assertEqual(p.returncode,0,p.stderr);row=self.recorded()
        self.assertEqual(row['program'],'sudo');self.assertEqual(row['argv'],['-E','-A','--','/path with spaces/app','--flag','two words','$(touch should-not-run)'])
        self.assertEqual(row['askpass'],str(self.scripts/'rofi_askpass'))
    def test_asroot_without_command_never_invokes_sudo(self):
        p=self.run_helper('asroot');self.assertEqual(p.returncode,2);self.assertIn('Usage:',p.stderr);self.assertFalse(self.capture.exists())
    def test_askpass_theme_with_spaces_is_one_argument(self):
        theme=self.home/'.config/rofi/askpass.rasi';theme.parent.mkdir();theme.write_text('/* personal */')
        p=self.run_helper('rofi_askpass');self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.recorded()['argv'],['-dmenu','-password','-i','-p','Root','-theme',str(theme)])
    def test_askpass_missing_theme_uses_rofi_defaults(self):
        p=self.run_helper('rofi_askpass');self.assertEqual(p.returncode,0,p.stderr);self.assertNotIn('-theme',self.recorded()['argv'])
    def test_askpass_preserves_cancel_without_secret_output(self):
        p=self.run_helper('rofi_askpass',ROFI_STATUS='1');self.assertEqual(p.returncode,1);self.assertEqual(p.stdout,'');self.assertFalse(self.capture.exists())
    def prepare_search(self,engine):
        config=self.home/'.config/hypr/UserConfigs';config.mkdir()
        (config/'01-UserDefaults.lua').write_text('local search_engine = "'+engine+'"\n')
        self.assertTrue(shutil.which('jq'),'real URI encoder required')
    def test_search_template_substitutes_encoded_query_in_place(self):
        self.prepare_search('https://example.invalid/?q={}&again={}')
        p=self.run_helper('RofiSearch.sh',SEARCH_QUERY='a & b/é')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.recorded()['argv'],['https://example.invalid/?q=a%20%26%20b%2F%C3%A9&again=a%20%26%20b%2F%C3%A9'])
    def test_search_prefix_remains_supported(self):
        self.prepare_search('https://example.invalid/?q=')
        p=self.run_helper('RofiSearch.sh',SEARCH_QUERY='two words')
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.recorded()['argv'],['https://example.invalid/?q=two%20words'])
    def test_search_cancel_is_clean_and_does_not_open_browser(self):
        self.prepare_search('https://example.invalid/?q={}')
        p=self.run_helper('RofiSearch.sh',ROFI_STATUS='1');self.assertEqual(p.returncode,0,p.stderr);self.assertFalse(self.capture.exists())
    def test_search_provider_error_is_not_reported_as_cancel(self):
        self.prepare_search('https://example.invalid/?q={}')
        p=self.run_helper('RofiSearch.sh',ROFI_STATUS='2');self.assertEqual(p.returncode,2);self.assertFalse(self.capture.exists())
if __name__=='__main__':unittest.main(verbosity=2)
