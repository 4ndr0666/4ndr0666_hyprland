"""Trace dispatch behavior with inert applications and actual HTTP transfers."""
import importlib.util
import json
import os
from pathlib import Path
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'config/4ndr0tools/dispatch'
SPEC = importlib.util.spec_from_file_location('dispatch_links', SOURCE/'open.py')
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class Dispatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='link-dispatch-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root/'home with spaces'
        self.home.mkdir()
        self.bin = self.root/'providers'
        self.bin.mkdir()
        self.log = self.root/'calls.jsonl'
        self.env = {**os.environ, 'HOME':str(self.home), 'PATH':str(self.bin)+':/usr/bin:/bin',
                    'LOG':str(self.log), 'XDG_CACHE_HOME':str(self.home/'.cache'),
                    'CHOICE':'copy url', 'XDG_DATA_HOME':str(self.home/'.local/share'), 'XDG_DATA_DIRS':str(self.root/'system share'), 'TMPDIR':str(self.root), 'BROWSER':'browser --private',
                    'TERMINAL':'terminal --title test', 'EDITOR':'editor -f'}
        self.env.pop('HYPRLAND_INSTANCE_SIGNATURE', None)
        for name in ('browser', 'terminal', 'mpv', 'nsxiv', 'feh', 'zathura', 'setbg', 'swaybg', 'qndl'):
            self.stub(name, 'record(sys.argv[1:])')
        self.stub('wl-copy', 'record(sys.stdin.read())')
        self.stub('wl-paste', 'print(os.environ.get("CLIP", ""), end="")')
        self.stub('wofi', 'record(sys.stdin.read()); print(os.environ["CHOICE"]); sys.exit(int(os.environ.get("MENU_EXIT", "0")))')

    def stub(self, name, body):
        path = self.bin/name
        path.write_text(f'#!{sys.executable}\nimport os,sys,json\nfrom pathlib import Path\n'
                        'def record(value):\n with open(os.environ["LOG"],"a") as f: f.write(json.dumps([Path(sys.argv[0]).name,value])+"\\n")\n'+body+'\n')
        path.chmod(0o700)

    def call(self, entry, feed=None):
        return subprocess.run([sys.executable, '-B', str(SOURCE/'open.py'), entry,
                               *(['--',feed] if feed is not None else [])],
                              env=self.env, capture_output=True, text=True, timeout=15)

    def calls(self, name):
        return [value for command,value in map(json.loads,self.log.read_text().splitlines()) if command==name] if self.log.exists() else []

    def test_quoted_clipboard_is_passed_positionally_to_fixed_shell_program(self):
        feed="https://example.invalid/a'; touch /tmp/unsafe; echo '$(id)?x=1"
        self.env.update(CHOICE='ytf',CLIP=feed)
        p = self.call('wl-handler')
        self.assertEqual(p.returncode,0,p.stderr)
        args,=self.calls('terminal')
        self.assertEqual(args[-1],feed)
        self.assertNotIn(feed,args[-3])
        self.assertEqual(args[-3],'ytf "$1"; read -r "?ENTER to close… "')

    def test_all_advertised_actions_route_and_yt_dlp_is_no_longer_a_noop(self):
        local=self.home/'document quote.pdf';local.write_bytes(b'pdf')
        for action in mod.CHOICES:
            with self.subTest(action=action):
                self.env['CHOICE']=action
                p=self.call('wl-handler',str(local) if action in ('zathura','text editor','feh','setbg') else 'https://example.invalid/a')
                self.assertEqual(p.returncode,0,p.stderr)
        queues=self.calls('qndl')
        self.assertIn(['https://example.invalid/a'],queues)
        self.assertIn(['https://example.invalid/a','curl -LO'],queues)
        self.assertTrue(any('bestaudio' in row[-1] for row in queues))
        self.assertEqual(self.calls('wl-copy'),['https://example.invalid/a'])
        self.assertEqual(self.calls('mpv')[0],['--quiet','--','https://example.invalid/a'])

    def test_cancellation_unknown_action_and_empty_clipboard_do_not_launch(self):
        self.env.update(MENU_EXIT='1',CHOICE='mpv')
        self.assertEqual(self.call('wl-handler','https://example.invalid').returncode,0)
        self.assertFalse(self.calls('mpv'))
        self.env.update(MENU_EXIT='0',CHOICE='unknown')
        self.assertEqual(self.call('dmenuhandler','https://example.invalid').returncode,1)
        self.assertFalse(self.calls('mpv'))
        self.assertEqual(self.call('linkhandler').returncode,0)

    def test_auto_routes_ignore_query_case_and_do_not_match_host_substrings(self):
        scenarios=[('https://example.invalid/A.PDF?token=x','zathura'),
                   ('https://youtu.be/clip','mpv'),('https://youtube.com/','browser'),
                   ('https://www.youtube.com/watch?v=1','mpv'),('https://youtube.com.evil.invalid/watch','browser'),
                   ('https://example.invalid/A.OPUS?source=x','qndl')]
        with mock.patch.object(mod,'dispatch') as invoke:
            for feed,provider in scenarios:
                action,actual=mod.automatic(feed)
                expected={'zathura':'zathura','qndl':'queue download'}.get(provider,provider)
                self.assertEqual(action,expected)
        path=self.home/'-local \'quote.MP4';path.touch()
        p=self.call('linkhandler',str(path));self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls('mpv'),[['--quiet','--',str(path)]])

    def server(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(404 if 'fail' in self.path else 200);self.end_headers();self.wfile.write(b'%PDF fixture')
            def log_message(self,*args): pass
        server=socketserver.TCPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join(timeout=3)))
        return f'http://127.0.0.1:{server.server_address[1]}'

    def test_real_http_downloads_unique_paths_and_cleanup_failure_and_viewer_lifetime(self):
        url=self.server()
        self.stub('zathura','path=Path(sys.argv[-1]); record([str(path),path.read_text(),oct(path.parent.stat().st_mode&0o777)])')
        self.env['CHOICE']='zathura'
        for _ in range(2):
            p=self.call('dmenuhandler',url+'/same.pdf?x=%2F..');self.assertEqual(p.returncode,0,p.stderr)
        rows=self.calls('zathura');self.assertEqual(len(rows),2)
        self.assertNotEqual(rows[0][0],rows[1][0])
        for path,body,mode in rows:
            self.assertEqual(body,'%PDF fixture');self.assertEqual(mode,'0o700')
            self.assertFalse(Path(path).parent.exists())
        p=self.call('dmenuhandler',url+'/fail.pdf');self.assertEqual(p.returncode,1)
        self.assertEqual(len(self.calls('zathura')),2)
        self.assertFalse(list(self.root.glob('4ndr0-document-*')))
        self.stub('zathura','record(sys.argv[1:]); sys.exit(7)')
        self.assertEqual(self.call('dmenuhandler',url+'/ok.pdf').returncode,1)
        self.assertFalse(list(self.root.glob('4ndr0-document-*')))

    def test_persistent_wallpaper_deduplicates_and_rejects_replaced_cache_entry(self):
        url=self.server();self.env['CHOICE']='setbg'
        for _ in range(2):self.assertEqual(self.call('wl-handler',url+'/a.png').returncode,0)
        first,second=self.calls('setbg');self.assertEqual(first,second)
        path=Path(first[0]);self.assertEqual(path.read_bytes(),b'%PDF fixture')
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        self.assertEqual(list(path.parent.iterdir()),[path])
        path.unlink();foreign=self.home/'private';foreign.write_text('keep');path.symlink_to(foreign)
        self.assertEqual(self.call('wl-handler',url+'/a.png').returncode,1)
        self.assertEqual(foreign.read_text(),'keep')
        self.assertEqual(len(self.calls('setbg')),2)
        self.assertFalse(list(path.parent.glob('.incoming-*')))

    def test_local_paths_and_file_uris_do_not_download_and_browser_flags_stay_literal(self):
        path=self.home/'quoted; file.pdf';path.write_bytes(b'pdf')
        for feed in (str(path),path.as_uri()):
            p=self.call('linkhandler',feed);self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls('zathura'),[['--',str(path)],['--',str(path)]])
        self.assertEqual(self.call('linkhandler','https://example.invalid/a;echo x').returncode,0)
        self.assertEqual(self.calls('browser'),[['--private','https://example.invalid/a;echo x']])
        self.env['CHOICE']='zathura'
        for value in ('ftp://example.invalid/a.pdf','file://foreign/path.pdf','https://user:password@example.invalid/a.pdf'):
            self.assertEqual(self.call('wl-handler',value).returncode,1)

    def test_concurrent_documents_are_distinct_and_failed_cache_parent_is_preserved(self):
        url=self.server();self.env['CHOICE']='zathura'
        self.stub('zathura','path=Path(sys.argv[-1]); record([str(path),path.read_text()])')
        argv=[sys.executable,'-B',str(SOURCE/'open.py'),'dmenuhandler',url+'/same.pdf']
        processes=[subprocess.Popen(argv,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        for process in processes:
            stdout,stderr=process.communicate(timeout=15)
            self.assertEqual(process.returncode,0,stderr)
        rows=self.calls('zathura');self.assertEqual(len(rows),2)
        self.assertEqual(len({row[0] for row in rows}),2)
        self.assertFalse(list(self.root.glob('4ndr0-document-*')))
        other=self.home/'other';other.mkdir();cache=self.home/'.cache';cache.symlink_to(other,target_is_directory=True)
        self.env['CHOICE']='setbg'
        self.assertEqual(self.call('wl-handler',url+'/same.png').returncode,1)
        self.assertFalse(list(other.iterdir()))

    def test_wallpaper_daemon_detaches_and_menu_falls_back_to_dmenu(self):
        local=self.home/'image.png';local.write_bytes(b'image')
        with mock.patch.dict(os.environ,self.env,clear=True),mock.patch.object(mod.subprocess,'Popen') as launch:
            mod.dispatch('setbg',str(local),'dmenuhandler')
            self.assertTrue(launch.call_args.kwargs['start_new_session'])
            self.assertEqual(launch.call_args.args[0][0],'swaybg')
        with mock.patch.object(mod.shutil,'which',side_effect=lambda name: None if name=='wofi' else '/bin/dmenu'),mock.patch.object(mod.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'zathura\n','')) as invoke:
            self.assertEqual(mod.menu('Open it with?',mod.CHOICES),'zathura')
            self.assertEqual(invoke.call_args.args[0],['dmenu','-i','-p','Open it with?'])

    def test_hyprland_wallpaper_choosers_use_controller_without_swaybg(self):
        self.env.update(CHOICE='setbg', HYPRLAND_INSTANCE_SIGNATURE='test')
        image = self.home/'wallpaper.png'
        image.write_bytes(b'image')
        self.stub('WallpaperSelect.sh', 'record(sys.argv[1:])')
        controller = self.home/'.config/hypr/UserScripts/WallpaperSelect.sh'
        controller.parent.mkdir(parents=True)
        (self.bin/'WallpaperSelect.sh').rename(controller)
        for entry in ('dmenuhandler', 'wl-handler'):
            result = self.call(entry, str(image))
            self.assertEqual(result.returncode, 0, result.stderr)
        direct, remembered = self.calls('WallpaperSelect.sh')
        self.assertEqual(direct[0], '--set-image')
        self.assertEqual(remembered, ['--remember-image', direct[1]])
        self.assertEqual(Path(direct[1]).read_bytes(), b'image')
        self.assertFalse(self.calls('swaybg'))
        self.assertFalse(self.calls('setbg'))

    def test_requested_feh_and_desktop_editor_use_literal_selected_file(self):
        path=self.home/"quote ' image.png";path.write_bytes(b'image')
        self.env['CHOICE']='feh'
        self.assertEqual(self.call('dmenuhandler',str(path)).returncode,0)
        self.assertEqual(self.calls('feh'),[['--sort','mtime','--no-jump-on-resort','--tap-zones','--start-at',str(path)]])
        self.env['CHOICE']='text editor'
        self.assertEqual(self.call('dmenuhandler',str(path)).returncode,0)
        self.assertEqual(self.calls('terminal')[-1],['--title','test','-e','editor','-f','--',str(path)])
        desktop=Path(self.env['XDG_DATA_HOME'])/'applications/text.desktop'
        desktop.parent.mkdir(parents=True);desktop.write_text('[Desktop Entry]\nType=Application\nExec=editor %u\n')
        self.stub('gio','record(sys.argv[1:])')
        self.assertEqual(self.call('dmenuhandler',str(path)).returncode,0)
        self.assertEqual(self.calls('gio'),[['launch',str(desktop),str(path)]])
        self.stub('gio','sys.exit(5)')
        self.assertEqual(self.call('dmenuhandler',str(path)).returncode,1)
        self.assertEqual(len(self.calls('terminal')),1)

    def test_installed_shell_entry_works_when_invoked_by_bash(self):
        import shutil
        target=self.home/'.config/4ndr0tools/dispatch';shutil.copytree(SOURCE,target)
        wrapper=self.home/'dmenuhandler';shutil.copyfile(SOURCE/'dmenuhandler',wrapper)
        self.env['CHOICE']='copy url'
        p=subprocess.run(['bash',str(wrapper),'https://example.invalid/'],env=self.env,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls('wl-copy'),['https://example.invalid/'])


if __name__=='__main__': unittest.main(verbosity=2)
