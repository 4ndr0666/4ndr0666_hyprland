"""Check reviewed menu and local tool behavior with inert providers."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / 'config/4ndr0tools/wl-media/wl-media'
TOOLS = ROOT / 'scripts/local-bin-tooling'
sys.path.insert(0, str(ROOT/'scripts'))
from local_bin_transforms import repair_dmenuhandler, repair_rssget, repair_ytdlp


class Tools(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='local-bin-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / 'home with spaces'
        self.home.mkdir()
        self.providers = self.root / 'providers'
        self.providers.mkdir()
        self.log = self.root / 'commands.jsonl'
        self.env = {
            **os.environ, 'HOME':str(self.home), 'PATH': str(self.providers) + ':/usr/bin:/bin',
            'LOG': str(self.log), 'XDG_DATA_HOME': str(self.root/'user share'),
            'XDG_CONFIG_HOME': str(self.root/'user config'), 'XDG_RUNTIME_DIR': str(self.root),
        }
        self.env.pop('BASH_ENV',None)
        self.stub('notify-send','pass')
        self.stub('mpv','record(sys.argv[1:])')
        self.stub('wl-copy','record(sys.stdin.read())')
        self.stub('wtype','record(sys.argv[1:])')
        self.stub('setsid','record(sys.argv[1:])')

    def stub(self,name,body):
        preamble = '''import os,sys,json
from pathlib import Path
def record(data):
    with open(os.environ["LOG"],"a") as stream:
        stream.write(json.dumps([Path(sys.argv[0]).name,data])+"\\n")
'''
        path=self.providers/name
        path.write_text(f'#!{sys.executable}\n'+preamble+body+'\n')
        path.chmod(0o700)

    def menus(self,choices):
        path=self.root/'menu.json'
        path.write_text(json.dumps(choices))
        self.env['MENUS']=str(path)
        program='''state=Path(os.environ["MENUS"])
choices=json.loads(state.read_text()); choice=choices.pop(0)
state.write_text(json.dumps(choices))
rows=sys.stdin.read().splitlines()
record(rows)
if isinstance(choice,int):
    print(rows[choice])
elif isinstance(choice,dict):
    print(choice.get("stdout",""))
    sys.exit(choice["exit"])
else:
    print(choice)
'''
        for name in ('wofi','dmenu','rofi'):
            self.stub(name,program)

    def invoke(self,*argv):
        return subprocess.run(argv,env=self.env,capture_output=True,text=True,timeout=15)

    def commands(self,name):
        if not self.log.exists():
            return []
        return [row for cmd,row in map(json.loads,self.log.read_text().splitlines()) if cmd==name]

    def test_media_wofi_entry_preserves_playdir_and_exact_control_character_path(self):
        root=self.home/'Downloads'
        root.mkdir()
        media=root/"a 'quoted'\nname.mp4"
        media.touch()
        self.env['WL_MEDIA_ENTRY']='wofi_media.sh'
        self.menus([str(root),'Browse Files',0,'Play Now','Exit'])
        p=self.invoke('bash',str(MEDIA))
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.commands('mpv'), [['--profile=playdir','--',str(media)]])
        self.assertIn('1.',self.commands('wofi')[2][0])

    def test_legacy_dmenu_entry_cancels_even_if_provider_prints_a_selection(self):
        self.env['WL_MEDIA_ENTRY']='dmenumedia'
        self.menus([{'exit':1,'stdout':'/tmp'}])
        p=self.invoke('bash',str(MEDIA))
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(len(self.commands('dmenu')),1)
        self.assertFalse(self.commands('mpv'))
        self.assertFalse((self.home/'.config').exists())

    def test_legacy_dmenu_playlist_keeps_config_and_returns_to_directory_menu(self):
        folder = self.home / 'Downloads'
        folder.mkdir()
        (folder / 'sample.mp4').touch()
        self.env['WL_MEDIA_ENTRY'] = 'dmenumedia'
        self.menus([str(folder), 'Play Entire Directory', 'Exit'])
        p = self.invoke('bash', str(MEDIA))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(self.commands('dmenu')), 3)
        play, = self.commands('mpv')
        self.assertIn(f'--config-dir={self.home / ".config/mpv"}', play)
        self.assertIn('--loop-playlist=inf', play)

    def test_playlist_preserved_on_invalid_path_and_deterministic_for_valid_paths(self):
        folder=self.home/'Videos'
        deep=folder/'nested'
        deep.mkdir(parents=True)
        path=deep/'video 9.webm'
        path.touch()
        args=('bash','-c','source "$1"; generate_and_play_playlist "$2"','fixture',str(MEDIA),str(folder))
        p=self.invoke(*args)
        self.assertEqual(p.returncode,0,p.stderr)
        playlists=list((self.home/'.config/mpv/playlists').glob('*.m3u8'))
        self.assertEqual(len(playlists),1)
        self.assertEqual(playlists[0].read_text(),str(path)+'\n')
        (deep/'incompatible\nname.mp4').touch()
        p=self.invoke(*args)
        self.assertEqual(p.returncode,1,p.stderr)
        self.assertEqual(playlists[0].read_text(),str(path)+'\n')
        self.assertEqual(list(playlists[0].parent.iterdir()),playlists)
        self.assertEqual(len(self.commands('mpv')),1)

    def test_rssadd_handles_multiple_urls_exact_duplicates_and_descriptor(self):
        dest=Path(self.env['XDG_CONFIG_HOME'])/'newsboat/urls'
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b'https://example.invalid/feed?key=a.b "keep tag"')
        descriptor=self.home/'feed descriptor.html'
        descriptor.write_text('<base href="https://example.invalid/blog/"><link rel="alternate" type="application/rss+xml" href="../rss?x=1&amp;y=2">')
        p=self.invoke(sys.executable,str(TOOLS/'rssadd'),'https://example.invalid/feed?key=a.b',
                      'https://example.invalid/feed?key=axb',descriptor.as_uri())
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(dest.read_bytes(),b'https://example.invalid/feed?key=a.b "keep tag"\nhttps://example.invalid/feed?key=axb\nhttps://example.invalid/rss?x=1&y=2\n')
        before=dest.read_bytes()
        p=self.invoke(sys.executable,str(TOOLS/'rssadd'),'https://next.invalid/rss','ftp://foreign.invalid/feed')
        self.assertEqual(p.returncode,1)
        self.assertEqual(dest.read_bytes(),before)

    def test_getkeys_resolves_xdg_copies_and_rejects_traversal(self):
        folder=Path(self.env['XDG_DATA_HOME'])/'4ndr0666/getkeys'
        folder.mkdir(parents=True)
        (folder/'vim').write_text('save and exit\n')
        (folder.parent/'private').write_text('private')
        p=self.invoke('bash',str(TOOLS/'getkeys'),'../private','vim')
        self.assertEqual(p.returncode,1)
        self.assertIn('save and exit',p.stdout)
        self.assertNotIn('private',p.stdout)

    @unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'), 'Exact local-bin fixture unavailable')
    def test_rssget_passes_a_chosen_feed_and_optional_tags_to_rssadd(self):
        original = Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE']) / 'rssget'
        getter = self.home / 'rssget'
        getter.write_bytes(repair_rssget(original.read_bytes()))
        adder = self.providers / 'rssadd'
        shutil.copyfile(TOOLS / 'rssadd', adder)
        adder.chmod(0o700)
        self.stub('ifinstalled', 'pass')
        p = self.invoke('bash', str(getter), 'https://www.reddit.com/r/example', 'news "desktop tools"')
        self.assertEqual(p.returncode, 0, p.stderr)
        p = self.invoke('bash', str(getter), 'https://www.reddit.com/r/other')
        self.assertEqual(p.returncode, 0, p.stderr)
        dest = Path(self.env['XDG_CONFIG_HOME']) / 'newsboat/urls'
        self.assertEqual(dest.read_text(), 'https://www.reddit.com/r/example.rss "news" "desktop tools"\n'
                                          'https://www.reddit.com/r/other.rss\n')

    def test_unicode_reads_the_share_tables_and_checks_clipboard_choice(self):
        chars=Path(self.env['XDG_DATA_HOME'])/'4ndr0666/chars'
        chars.mkdir(parents=True)
        (chars/'emoji').write_text('😀 smile; words\n')
        (chars/'emoji-duplicate').write_text('😀 smile; words\n')
        (chars/'font-awesome').write_text('★ star; words\n')
        (chars/'local-symbols').write_text('π pi; formula\n')
        self.menus([0, 1, 2, 'typed forgery', {'exit':1,'stdout':'😀 smile'}])
        args=('bash',str(TOOLS/'dmenuunicode'))
        self.assertEqual(self.invoke(*args).returncode,0)
        self.assertEqual(self.invoke(*args,'type').returncode,0)
        self.assertEqual(self.invoke(*args).returncode,0)
        self.assertEqual(self.invoke(*args).returncode,1)
        self.assertEqual(self.invoke(*args).returncode,0)
        self.assertEqual(self.commands('wl-copy'),['😀','π'])
        self.assertEqual(self.commands('wtype'),[['★']])

    @unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'),'Exact local-bin fixture unavailable')
    def test_dmenuhandler_copy_shell_argument_and_private_download(self):
        saved=Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])
        script=self.home/'handler'
        script.write_bytes(repair_dmenuhandler((saved/'dmenuhandler').read_bytes()))
        self.menus(['copy url','ytf','PDF','PDF'])
        self.stub('curl','record(sys.argv[1:]); Path(sys.argv[sys.argv.index("--output")+1]).write_text("fixture")')
        address="https://example.invalid/it's;literal.pdf?"
        for _ in range(4):
            p=self.invoke('/bin/sh',str(script),address)
            self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.commands('wl-copy'),[address])
        args=self.commands('setsid')[0]
        self.assertEqual(args[-1],address)
        self.assertNotIn(address,args[-3])
        downloads=self.commands('curl')
        outputs=[Path(args[args.index('--output')+1]) for args in downloads]
        self.assertEqual(len(set(outputs)),2)
        self.assertTrue(all(p.name=='document.pdf' and p.parent.stat().st_mode&0o777==0o700 for p in outputs))

    @unittest.skipUnless(os.environ.get('LOCAL_BIN_NATIVE_FIXTURE'),'Exact local-bin fixture unavailable')
    def test_ytdlp_browser_rewrite_is_limited_to_browser_argument(self):
        native=Path(os.environ['LOCAL_BIN_NATIVE_FIXTURE'])/'yt-dlp'
        body=repair_ytdlp(native.read_bytes())
        self.assertTrue(body.startswith(b'#!/bin/bash\n'))
        stub=self.providers/'yt-dlp-provider'
        self.stub(stub.name,'record(sys.argv[1:])')
        script=self.home/'yt-dlp'
        self.assertEqual(body.count(b'exec /usr/bin/yt-dlp '),1)
        script.write_bytes(body.replace(b'exec /usr/bin/yt-dlp ', b'exec yt-dlp-provider '))
        p=self.invoke('bash',str(script),'--cookies-from-browser=thorium:Profile 1',
                      '--cookies-from-browser','thorium+kwallet','https://thorium.invalid','--','thorium')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.commands(stub.name)[0][-6:],['--cookies-from-browser=chromium:Profile 1',
                         '--cookies-from-browser','chromium+kwallet','https://thorium.invalid','--','thorium'])


if __name__=='__main__':
    unittest.main(verbosity=2)
