"""Real caller/provider integration with inert IPC; optional explicit real ImageMagick mode."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT=Path(__file__).resolve().parents[1]
BASH=shutil.which('bash')
EFFECTS=['No Effects','Black & White','Blurred','Charcoal','Edge Detect','Emboss','Frame Raised','Frame Sunk','Negate','Oil Paint','Posterize','Polaroid','Sepia Tone','Solarize','Sharpen','Vignette','Vignette-black','Zoomed']
PROVIDER=r'''#!/usr/bin/python3
import json,os,shutil,subprocess,sys
from pathlib import Path
name=Path(sys.argv[0]).name;args=sys.argv[1:];home=Path(os.environ['HOME'])
with (home/'calls.jsonl').open('a') as f:f.write(json.dumps([name,*args])+'\n')
if os.environ.get('FAIL_IMAGE') and name=='awww' and args[0]=='img':sys.exit(23)
if os.environ.get('FAIL_PROVIDER')==name:print(name+' injected failure',file=sys.stderr);sys.exit(23)
if name=='hyprctl':print(json.dumps([dict(name='fixture-display',focused=True,disabled=False)]*int(os.environ.get('FOCUSED_COUNT','1'))))
elif name=='rofi':print(os.environ.get('MENU_CHOICE','Blurred'));sys.exit(int(os.environ.get('MENU_EXIT','0')))
elif name=='magick':
 if os.environ.get('REAL_MAGICK'):sys.exit(subprocess.run([os.environ['REAL_MAGICK'],*args],timeout=30).returncode)
 if args[-1]=='info:':
  if '%m' in args:print('GIF' if Path(args[0].removesuffix('[0]')).read_bytes().startswith(b'GIF') else 'WEBP' if Path(args[0].removesuffix('[0]')).read_bytes().startswith(b'RIFF') else 'PNG')
  else:print('15')
 else:shutil.copyfile(args[0],args[-1])
elif name=='wallust':
 (home/'.config/waybar/wallust/colors-waybar.css').write_text(''.join('@define-color color%d #123456;\n'%i for i in range(16)) if not os.environ.get('BAD_PALETTE') else '@define-color color0 #123456;\n')
 (home/'.config/rofi/wallust/colors-rofi.rasi').write_text(''.join('color%d: #234567;\n'%i for i in range(16)))
 if os.environ.get('PALETTE_FAULT')=='duplicate':
  with (home/'.config/waybar/wallust/colors-waybar.css').open('a') as f:f.write('@define-color color0 #123456;\n')
 if os.environ.get('PALETTE_FAULT')=='missing-rofi':(home/'.config/rofi/wallust/colors-rofi.rasi').write_text('color12: #123456;\n')
 if os.environ.get('PALETTE_FAULT')=='unrendered':
  with (home/'.config/rofi/wallust/colors-rofi.rasi').open('a') as f:f.write('other: {{unrendered}};\n')
elif name in ['pidof','pkill','killall']:sys.exit(1)
'''


def png():
    def chunk(name,raw):return struct.pack('!I',len(raw))+name+raw+struct.pack('!I',zlib.crc32(name+raw)&0xffffffff)
    data=b''.join(b'\0'+bytes(c for x in range(48) for c in (x*5,y*7,80)) for y in range(32))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',48,32,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(data))+chunk(b'IEND',b'')


class Wallpaper(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name);self.home=self.base/"home user's";self.bin=self.base/'bin';self.bin.mkdir();self.home.mkdir()
        self.root=self.home/'.config/hypr';self.current=self.root/'wallpaper_effects/.wallpaper_current';self.current.parent.mkdir(parents=True);self.original=png();self.current.write_bytes(self.original);self.output=self.current.with_name('.wallpaper_modified');self.output.write_bytes(b'prior-output')
        for name in ['scripts/WallustAwww.sh','UserScripts/WallpaperEffects.sh']:
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((ROOT/'config/hypr'/name).read_bytes());p.chmod(0o755)
        p=self.root/'UserScripts/WallpaperSelect.sh';p.write_text('#!/bin/sh\n# WALLPAPER_PREPARE_IMAGE_V1\nprintf \'["prepare-image"]\\n\' >> "$HOME/calls.jsonl"\n');p.chmod(0o755)
        p=self.root/'scripts/Refresh.sh';p.write_text('#!/bin/sh\nprintf \'["refresh"]\\n\' >> "$HOME/calls.jsonl"\n');p.chmod(0o755)
        for path,raw in [('.config/rofi/config-wallpaper-effect.rasi','/* fixture */'),('.config/rofi/wallust/colors-rofi.rasi','old-rofi'),('.config/waybar/wallust/colors-waybar.css','old-waybar')]:
            p=self.home/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(raw)
        self.preview=self.home/'.config/rofi/.current_wallpaper';self.preview.symlink_to(self.current)
        for name in ['hyprctl','rofi','magick','wallust','awww','waybar-msg','notify-send','pidof','pkill','killall']:
            p=self.bin/name;p.write_text(PROVIDER);p.chmod(0o755)
        self.env={**os.environ,'HOME':str(self.home),'PATH':str(self.bin)+':/usr/bin:/bin','REAL_MAGICK':os.environ.get('WALLPAPER_REAL_MAGICK',''),'PYTHONDONTWRITEBYTECODE':'1'}
    def invoke(self,*args,**env):
        return subprocess.run([BASH,str(self.root/'UserScripts/WallpaperEffects.sh'),*args],env={**self.env,**env},capture_output=True,text=True,timeout=40)
    def palette(self,*args,**env):
        return subprocess.run([BASH,str(self.root/'scripts/WallustAwww.sh'),*args],env={**self.env,**env},capture_output=True,text=True,timeout=10)
    def calls(self):
        p=self.home/'calls.jsonl';return [json.loads(s) for s in p.read_text().splitlines()] if p.exists() else []
    def state(self):return self.current.read_bytes(),self.output.read_bytes(),os.readlink(self.preview)
    def test_all18_choices_preserve_original_and_use_validated_provider_in_order(self):
        for choice in EFFECTS:
            with self.subTest(effect=choice):
                (self.home/'calls.jsonl').unlink(missing_ok=True)
                p=self.invoke('--effect',choice);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertTrue(self.output.read_bytes().startswith(b'\x89PNG'))
                calls=self.calls();names=[r[0] for r in calls];self.assertIn('wallust',names);self.assertLess(names.index('awww'),names.index('wallust'));self.assertLess(names.index('wallust'),names.index('refresh'));self.assertNotIn('pkill',names);self.assertNotIn('killall',names)
                image=next(r for r in calls if r[:2]==['awww','img']);self.assertEqual(image[2:4],['-o','fixture-display']);self.assertEqual(image[4],str(self.current if choice=='No Effects' else self.output));self.assertIn('--transition-type',image)
                if choice=='No Effects':self.assertEqual(self.output.read_bytes(),self.original)
                if self.env['REAL_MAGICK']:
                    identified=subprocess.run([self.env['REAL_MAGICK'],'identify','-format','%m %w %h',str(self.output)],capture_output=True,text=True,timeout=5);self.assertEqual(identified.returncode,0,identified.stderr);self.assertTrue(identified.stdout.startswith('PNG '));w,h=map(int,identified.stdout.split()[1:]);self.assertGreater(w,0);self.assertGreater(h,0)
                    if choice=='Zoomed':self.assertEqual(w,h)
                    if choice=='Black & White':
                        pixels=subprocess.check_output([self.env['REAL_MAGICK'],str(self.output),'-depth','8','rgb:-'],timeout=5);self.assertTrue(all(pixels[i]==pixels[i+1]==pixels[i+2] for i in range(0,len(pixels),3)))
                self.assertEqual(list(self.current.parent.glob('.wallpaper.*')),[])
    def test_real_menu_cancel_errors_invalid_choice_and_help_do_not_change_state(self):
        state=self.state()
        for args,env,code in [((),dict(MENU_EXIT='1'),0),((),dict(MENU_EXIT='2'),2),(('--effect','unrecognized'),{},2),(('--help',),{},0),(('--effect',),{},2)]:
            (self.home/'calls.jsonl').unlink(missing_ok=True);p=self.invoke(*args,**env);self.assertEqual(p.returncode,code,p.stderr);self.assertEqual(self.state(),state);self.assertFalse(any(r[0] in ['magick','awww','wallust','refresh'] for r in self.calls()))
        p=self.invoke(MENU_CHOICE='Blurred');self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(any(r[0]=='rofi' for r in self.calls()))
    def test_missing_original_and_ambiguous_focused_outputs_are_nonmutating(self):
        before=self.state();p=self.invoke('--effect','Blurred',FOCUSED_COUNT='2');self.assertNotEqual(p.returncode,0);self.assertEqual(self.state(),before);self.assertFalse(any(r[0]=='magick' for r in self.calls()))
        self.current.unlink();p=self.invoke('--effect','Blurred');self.assertEqual(p.returncode,1);self.assertIn('Current wallpaper is missing',p.stderr)
    def test_conversion_failure_preserves_output_original_and_cleans_temporary(self):
        before=self.state();p=self.invoke('--effect','Blurred',FAIL_PROVIDER='magick');self.assertEqual(p.returncode,23,p.stderr);self.assertEqual(self.state(),before);self.assertEqual(list(self.current.parent.glob('.wallpaper.*')),[]);self.assertFalse(any(r[0] in ['wallust','refresh'] or r[:2]==['awww','img'] for r in self.calls()))
    def test_unready_daemon_never_converts_or_generates_palette(self):
        before=self.state();p=self.invoke('--effect','Blurred',FAIL_PROVIDER='awww');self.assertEqual(p.returncode,23);self.assertEqual(self.state(),before);self.assertFalse(any(r[0] in ['magick','wallust','refresh'] for r in self.calls()))
    def test_image_request_failure_stops_palette_and_refresh(self):
        p=self.invoke('--effect','Negate',FAIL_IMAGE='1');self.assertEqual(p.returncode,23,p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertNotIn('wallust',[r[0] for r in self.calls()]);self.assertNotIn('refresh',[r[0] for r in self.calls()])
    def test_palette_failure_never_refreshes_or_overwrites_original(self):
        p=self.invoke('--effect','Negate',FAIL_PROVIDER='wallust');self.assertEqual(p.returncode,1,p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertEqual(os.readlink(self.preview),str(self.current));self.assertNotIn('refresh',[r[0] for r in self.calls()]);self.assertFalse(any('effects applied' in r for r in self.calls()))
    def test_malformed_palette_keeps_original_preview_and_suppresses_refresh(self):
        p=self.invoke('--effect','Negate',BAD_PALETTE='1');self.assertEqual(p.returncode,1,p.stderr);self.assertIn('structural validation',p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertEqual(os.readlink(self.preview),str(self.current));self.assertNotIn('refresh',[r[0] for r in self.calls()])
    def test_provider_default_commits_only_after_success_preserve_mode_keeps_original(self):
        other=self.home/"new image's.png";other.write_bytes(b'new-image')
        p=self.palette(str(other),BAD_PALETTE='1');self.assertEqual(p.returncode,1);self.assertEqual(self.current.read_bytes(),self.original);self.assertEqual(os.readlink(self.preview),str(self.current))
        p=self.palette('--preserve-original',str(other));self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertEqual(os.readlink(self.preview),str(other))
        p=self.palette(str(other));self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.current.read_bytes(),b'new-image');self.assertEqual(list(self.current.parent.glob('.wallpaper-snapshot.*')),[])
    def test_duplicate_missing_rofi_or_unrendered_palette_never_commits_or_refreshes(self):
        for fault in ['duplicate','missing-rofi','unrendered']:
            (self.home/'calls.jsonl').unlink(missing_ok=True);p=self.invoke('--effect','Negate',PALETTE_FAULT=fault);self.assertEqual(p.returncode,1,p.stderr);self.assertEqual(self.current.read_bytes(),self.original);self.assertEqual(os.readlink(self.preview),str(self.current));self.assertNotIn('refresh',[r[0] for r in self.calls()])
    def test_animated_gif_and_webp_keep_frames_delay_and_reversible_original(self):
        for extension in ['gif','webp']:
            original=(ROOT/'tests/fixtures/wallpaper-effects'/('animated.'+extension)).read_bytes();self.current.write_bytes(original)
            for choice in [*EFFECTS[1:],'No Effects']:
                p=self.invoke('--effect',choice);self.assertEqual(p.returncode,0,p.stdout+p.stderr);self.assertEqual(self.current.read_bytes(),original)
                if self.env['REAL_MAGICK']:
                    p=subprocess.run([self.env['REAL_MAGICK'],'identify','-format','%n %T ',str(self.output)],capture_output=True,text=True,timeout=5);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.split(),['2','10','2','20'],(extension,choice,p.stdout))
                else:self.assertEqual(self.output.read_bytes(),original)
            self.assertEqual(self.output.read_bytes(),original)
    def test_mixed_version_old_picker_is_not_executed_as_a_controller(self):
        p=self.root/'UserScripts/WallpaperSelect.sh';p.write_text('#!/bin/sh\nprintf \'["unexpected-legacy-picker"]\\n\' >> "$HOME/calls.jsonl"\n');p.chmod(0o755)
        result=self.invoke('--effect','No Effects');self.assertEqual(result.returncode,0,result.stderr);self.assertNotIn('unexpected-legacy-picker',[r[0] for r in self.calls()])
    def test_no_effects_after_effect_restores_original_output_and_palette_input(self):
        p=self.invoke('--effect','Negate');self.assertEqual(p.returncode,0,p.stderr);p=self.invoke('--effect','No Effects');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(self.state(),(self.original,self.original,str(self.current)));wallust=[r for r in self.calls() if r[0]=='wallust'];self.assertEqual(wallust[-1][-1],str(self.current))


if __name__=='__main__':unittest.main(verbosity=2)
