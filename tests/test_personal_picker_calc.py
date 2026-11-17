"""Real shell entry points; inert clipboard/Rofi, real optional image/calculator providers."""
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'config/hypr/UserScripts'
PROVIDER = r'''#!/usr/bin/python3
import json,os,sys,time
from pathlib import Path
n=Path(sys.argv[0]).name;a=sys.argv[1:];h=Path(os.environ['HOME'])
with (h/'calls').open('a') as f:f.write(json.dumps([n,*a])+'\n')
if n==os.environ.get('FAIL'):sys.exit(23)
if n=='hyprpicker':
 print(os.environ.get('COLOR','#12aBcF'),end='');sys.exit(int(os.environ.get('PICK_RC','0')))
elif n=='rofi':
 p=h/'row';i=int(p.read_text()) if p.exists() else 0;p.write_text(str(i+1));rows=json.loads(os.environ.get('ROWS','[]'))
 if i>=len(rows):sys.exit(int(os.environ.get('MENU_END','1')))
 print(rows[i],end='')
elif n=='qalc':
 if os.environ.get('CALC_RC'):print('partial result');print('evaluation diagnostic',file=sys.stderr);sys.exit(int(os.environ['CALC_RC']))
 print(os.environ.get('ANSWER','4'))
elif n=='wl-copy':
 if os.environ.get('SLOW_COPY'):time.sleep(10)
 (h/'clipboard').write_bytes(sys.stdin.buffer.read())
elif n in ['magick','convert']:
 Path(a[-1]).write_bytes(b'preview')
elif n=='notify-send':
 icon=a[a.index('-i')+1];p=Path(icon)
 if p.is_file():(h/('preview-'+str(os.getpid()))).write_bytes(p.read_bytes());(h/'preview-mode').write_text(str(p.parent.stat().st_mode&0o777))
'''


class Helpers(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.home=self.base/"home user's";self.home.mkdir();self.bin=self.base/'bin';self.bin.mkdir();self.tmp=self.base/'tmp';self.tmp.mkdir()
        theme=self.home/'.config/rofi/config-calc.rasi';theme.parent.mkdir(parents=True);theme.write_text('/* unchanged personal theme */')
        for n in ['hyprpicker','rofi','qalc','wl-copy','notify-send','magick','convert','pkill','pgrep']:
            p=self.bin/n;p.write_text(PROVIDER);p.chmod(0o755)
        for n in ['bash','timeout','mktemp','rm','cat']:(self.bin/n).symlink_to(shutil.which(n))
        self.env={**os.environ,'HOME':str(self.home),'XDG_CONFIG_HOME':str(self.home/'.config'),'TMPDIR':str(self.tmp),'PATH':str(self.bin)}
        self.env.pop('BASH_ENV',None)
    def invoke(self,name='colorpicker',**env):
        p=subprocess.run(['bash',str(SCRIPTS/name)],env={**self.env,**env},capture_output=True,text=True,timeout=12)
        self.assertFalse(list(self.tmp.glob('colorpicker.*')));self.assertFalse(list(self.tmp.glob('rofi-calc.*')))
        return p
    def calls(self):return [json.loads(x) for x in (self.home/'calls').read_text().splitlines()] if (self.home/'calls').exists() else []
    def reset(self):
        for n in ['calls','row','clipboard']:(self.home/n).unlink(missing_ok=True)
    def test_color_exact_bytes_private_preview_and_no_predicted_path_write(self):
        victim=self.home/'keep';victim.write_text('user data');link=self.tmp/'colorpicker_12aBcF.png';link.symlink_to(victim)
        p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertEqual((self.home/'clipboard').read_bytes(),b'#12aBcF');self.assertEqual(victim.read_text(),'user data');self.assertTrue(link.is_symlink());self.assertEqual((self.home/'preview-mode').read_text(),str(0o700));self.assertIn('copied to clipboard.',self.calls()[-1][-1]);self.assertEqual(len(list(self.home.glob('preview-*'))),2)
    def test_color_cancel_and_provider_failure_never_copy_or_notify(self):
        for env,code in [({'COLOR':'','PICK_RC':'2'},0),({'COLOR':''},0),({'COLOR':'','PICK_RC':'1'},1),({'COLOR':'#123456','PICK_RC':'23'},23)]:
            self.reset();p=self.invoke(**env);self.assertEqual(p.returncode,code,p.stderr);self.assertEqual([c[0] for c in self.calls()],['hyprpicker'])
    def test_malformed_or_multiline_color_is_never_a_magick_expression(self):
        for color in ['#123','red','@/etc/passwd','#123456\n#abcdef','$(touch bad)','#12345678']:
            self.reset();p=self.invoke(COLOR=color);self.assertEqual(p.returncode,1);self.assertFalse((self.home/'clipboard').exists());self.assertEqual([c[0] for c in self.calls()],['hyprpicker'])
    def test_clipboard_failure_never_claims_copied(self):
        p=self.invoke(FAIL='wl-copy');self.assertEqual(p.returncode,23);self.assertIn('clipboard copy failed',p.stderr);self.assertFalse(any(c[0] in ['magick','notify-send'] for c in self.calls()))
    def test_clipboard_timeout_is_bounded_and_cleans_private_directory(self):
        p=self.invoke(SLOW_COPY='1');self.assertEqual(p.returncode,124);self.assertIn('clipboard copy failed',p.stderr);self.assertFalse(any(c[0]=='notify-send' for c in self.calls()))
    def test_optional_preview_and_notification_failure_preserve_copy_success(self):
        for n in ['magick','notify-send']:
            self.reset();p=self.invoke(FAIL=n);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual((self.home/'clipboard').read_bytes(),b'#12aBcF')
            if n=='magick':self.assertIn('color-select',self.calls()[-1])
    def test_convert_fallback_and_missing_preview_still_notify_truthfully(self):
        (self.bin/'magick').unlink();p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(any(c[0]=='convert' for c in self.calls()))
        (self.bin/'convert').unlink();self.reset();p=self.invoke();self.assertEqual(p.returncode,0,p.stderr);self.assertIn('color-select',self.calls()[-1])
    def test_real_imagemagick_renders_48px_color_and_cleanup(self):
        real=shutil.which('magick')
        if not real:self.skipTest('ImageMagick7 unavailable')
        (self.bin/'magick').unlink();(self.bin/'magick').symlink_to(real);p=self.invoke(COLOR='#123456');self.assertEqual(p.returncode,0,p.stderr)
        preview=next(p for p in self.home.glob('preview-*') if p.name!='preview-mode');r=subprocess.run([real,'identify','-format','%wx%h %[pixel:p{0,0}]',str(preview)],capture_output=True,text=True,timeout=5);self.assertEqual(r.returncode,0,r.stderr);self.assertIn('48x48',r.stdout);self.assertIn('18,52,86',r.stdout)
    def test_concurrent_color_invocations_use_distinct_private_outputs(self):
        with concurrent.futures.ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:subprocess.run(['/bin/bash',str(SCRIPTS/'colorpicker')],env=self.env,capture_output=True,text=True,timeout=10),range(2)))
        self.assertTrue(all(r.returncode==0 for r in results));paths=[c[-1] for c in self.calls() if c[0]=='magick'];self.assertEqual(len(set(paths)),2)
        self.assertFalse(list(self.tmp.iterdir()))
    def test_calculator_preserves_quoted_theme_repeated_results_and_clipboard_newline(self):
        p=self.invoke('RofiCalc.sh',ROWS=json.dumps(['2+2','-3+1']));self.assertEqual(p.returncode,0,p.stderr);calls=self.calls();self.assertEqual([c for c in calls if c[0]=='qalc'],[['qalc','-t','--','2+2'],['qalc','-t','--','-3+1']]);menus=[c for c in calls if c[0]=='rofi'];self.assertIn(str(self.home/'.config/rofi/config-calc.rasi'),menus[0]);self.assertIn('2+2      =    4',menus[1]);self.assertEqual((self.home/'clipboard').read_bytes(),b'4\n');self.assertFalse(any(c[0] in ['pgrep','pkill'] for c in calls))
    def test_calculator_empty_and_cancel_no_copy_and_real_menu_error_propagates(self):
        p=self.invoke('RofiCalc.sh',ROWS='[""]');self.assertEqual(p.returncode,0,p.stderr);self.assertFalse(any(c[0]=='qalc' for c in self.calls()));self.reset();p=self.invoke('RofiCalc.sh',MENU_END='2');self.assertEqual(p.returncode,2);self.assertIn('Rofi failed',p.stderr)
    def test_calculator_failure_reopens_menu_and_does_not_copy_partial_output(self):
        p=self.invoke('RofiCalc.sh',ROWS='["bad expression"]',CALC_RC='1');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('evaluation diagnostic',p.stderr);self.assertFalse((self.home/'clipboard').exists());self.assertIn('Calculation failed',[c for c in self.calls() if c[0]=='rofi'][-1][-1])
    def test_calculator_copy_failure_is_visible_in_next_menu(self):
        p=self.invoke('RofiCalc.sh',ROWS='["2+2"]',FAIL='wl-copy');self.assertEqual(p.returncode,0,p.stderr);self.assertIn('clipboard copy failed',p.stderr);self.assertIn('clipboard copy failed',[c for c in self.calls() if c[0]=='rofi'][-1][-1])
    def test_calculator_escapes_markup_only_for_display_not_clipboard(self):
        p=self.invoke('RofiCalc.sh',ROWS='["2<3 & 4>1"]',ANSWER='<result> & value');self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual((self.home/'clipboard').read_bytes(),b'<result> & value\n');self.assertEqual([c for c in self.calls() if c[0]=='rofi'][-1][-1],'2&lt;3 &amp; 4&gt;1      =    &lt;result&gt; &amp; value')
    def test_provider_missing_or_theme_absent_has_no_clipboard_effect(self):
        (self.home/'.config/rofi/config-calc.rasi').unlink();p=self.invoke('RofiCalc.sh');self.assertEqual(p.returncode,1);self.assertFalse(self.calls());(self.bin/'hyprpicker').unlink();p=self.invoke();self.assertEqual(p.returncode,127);self.assertFalse(self.calls())
    def test_fresh_install_owns_helper_providers_and_preserves_active_callers(self):
        manifest=ROOT/'install-scripts/core/package-manifest.sh'
        result=subprocess.run(['bash','-c','source "$1"; printf "%s\\n" "${CORE_PACKAGES[@]}"','fixture',str(manifest)],capture_output=True,text=True,timeout=5)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue({'hyprpicker','libqalculate','wl-clipboard','coreutils','rofi','libnotify','imagemagick'}<=set(result.stdout.splitlines()))
        self.assertIn('UserScripts .. "/colorpicker"',(ROOT/'config/hypr/UserConfigs/UserKeybinds.lua').read_text());self.assertIn('UserScripts .. "/RofiCalc.sh"',(ROOT/'config/hypr/configs/Keybinds.lua').read_text())
    @unittest.skipUnless(os.environ.get('PERSONAL_QALC_REAL'),'Isolated real qalc provider not supplied')
    def test_real_qalc_arithmetic_units_and_leading_minus_through_actual_script(self):
        (self.bin/'qalc').unlink();(self.bin/'qalc').symlink_to(os.environ['PERSONAL_QALC_REAL'])
        p=self.invoke('RofiCalc.sh',ROWS=json.dumps(['2+2','-3+1','1m to cm']));self.assertEqual(p.returncode,0,p.stderr);self.assertEqual((self.home/'clipboard').read_bytes(),b'100 cm\n');menus=[c[-1] for c in self.calls() if c[0]=='rofi'];self.assertIn('2+2      =    4',menus);self.assertIn('-3+1      =    −2',menus)


if __name__=='__main__':unittest.main(verbosity=2)
