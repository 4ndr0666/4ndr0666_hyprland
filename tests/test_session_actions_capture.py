"""Read-only routing/receipt negatives; compositor queries are explicit fakes."""
import contextlib,hashlib,io,json,os,runpy,socket,subprocess,sys,tarfile,tempfile,types,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import build_session_actions_capture as builder


class Capture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.temp.cleanup)
        cls.artifact=Path(os.environ['SESSION_ACTIONS_ARTIFACT']) if os.environ.get('SESSION_ACTIONS_ARTIFACT') else Path(cls.temp.name)/'capture.py'
        if not os.environ.get('SESSION_ACTIONS_ARTIFACT'):builder.build('HEAD',cls.artifact)
        cls.module=types.ModuleType('session_actions');cls.module.__file__=str(cls.artifact);exec(compile(cls.artifact.read_text(),str(cls.artifact),'exec'),cls.module.__dict__)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.home=Path(self.tmp.name)/"home user's";self.home.mkdir();self.m=self.module
    def test_explicit_instance_wins_and_ambiguous_instances_are_not_guessed(self):
        rows=[dict(instance='first_123_4',pid=11,wl_socket='wayland-1'),dict(instance='second_125_6',pid=12,wl_socket='wayland-2')]
        with mock.patch.object(self.m,'compositor_identity',side_effect=lambda pid:str(pid)):
            self.assertEqual(self.m.select_instance(rows,'second_125_6')['pid'],12)
            with self.assertRaises(ValueError):self.m.select_instance(rows,'')
            with self.assertRaises(ValueError):self.m.select_instance(rows,'missing')
    def test_missing_foreign_or_malformed_instances_cannot_be_selected(self):
        with mock.patch.object(self.m,'compositor_identity',side_effect=ValueError('foreign')):
            with self.assertRaises(ValueError):self.m.select_instance([dict(instance='valid',pid=13)],'')
        for rows in [None,{},[dict(instance='../bad',pid=13)],[]]:
            with self.assertRaises(ValueError):self.m.select_instance(rows,'')
    def test_only_read_only_explicit_instance_commands_are_admitted(self):
        instance=dict(instance='target_123_4',pid=11,start_ticks='stamp')
        with mock.patch.object(self.m,'compositor_identity',return_value='stamp'),mock.patch.object(self.m,'query',return_value={'exit':0}) as query:
            for args in self.m.READS:self.m.ipc_read(instance,args)
            self.assertTrue(all(c.args[0][0:3]==['hyprctl','-i','target_123_4'] for c in query.call_args_list))
            for args in [['dispatch','exit'],['eval','hl.config({})'],['reload'],['setcursor','default','24']]:
                with self.assertRaises(ValueError):self.m.ipc_read(instance,args)
    def test_changed_compositor_identity_refuses_before_any_query(self):
        with mock.patch.object(self.m,'compositor_identity',return_value='new'),mock.patch.object(self.m,'query',side_effect=AssertionError('No stale IPC')):
            with self.assertRaises(ValueError):self.m.ipc_read(dict(instance='target',pid=11,start_ticks='old'),['version'])
    def collect(self,available=True):
        cursor=self.home/'.config/hypr/configs/SystemSettings.lua';cursor.parent.mkdir(parents=True);cursor.write_text('hl.config({cursor={no_hardware_cursors=1}})\n');cursor.chmod(0o644);self.cursor=cursor
        menu=self.home/'.config/wlogout/layout';menu.parent.mkdir(parents=True);menu.write_text('{"label":"logout","action":"legacy command for review"}')
        before={str(p.relative_to(self.home)):p.read_bytes() for p in self.home.rglob('*') if p.is_file()};commands=[]
        def query(argv):
            commands.append(argv)
            if argv==['hyprctl','-j','instances']:return dict(argv=argv,exit=0,stdout=json.dumps([dict(instance='target_123_4',pid=11,wl_socket='wayland-1')]) if available else '[]',stderr='')
            if argv[0]=='hyprctl':self.assertEqual(argv[1:3],['-i','target_123_4']);self.assertIn(argv[3:],self.m.READS)
            else:self.assertTrue(argv[0] in ['systemctl','loginctl']);self.assertIn('show' if argv[0]=='systemctl' else 'show-session',argv)
            return dict(argv=argv,exit=0,stdout='[]' if '-j' in argv else '',stderr='')
        output=io.StringIO()
        with mock.patch.object(Path,'home',return_value=self.home),mock.patch.object(self.m,'query',side_effect=query),mock.patch.object(self.m,'compositor_identity',return_value='stamp'),mock.patch.object(self.m,'process_context',return_value={'matches':[],'scan_complete':True}),mock.patch.object(self.m,'popup_processes',return_value={'matches':[],'scan_complete':True}),mock.patch.dict(os.environ,{'HYPRLAND_INSTANCE_SIGNATURE':'','XDG_CURRENT_DESKTOP':'niri'}),contextlib.redirect_stdout(output):code=self.m.collect_actions()
        lines=output.getvalue().splitlines();archive=Path(next(l.removeprefix('Return archive: ') for l in lines if l.startswith('Return archive: ')));pin=next(l.removeprefix('SHA256: ') for l in lines if l.startswith('SHA256: '));self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),pin)
        with tarfile.open(archive) as t:blobs={m.name:t.extractfile(m).read() for m in t}
        names=set()
        for line in blobs['SHA256SUMS'].decode().splitlines():
            digest,name=line.split('  ',1);self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(),digest);names.add(name)
        self.assertEqual(names,set(blobs)-{'SHA256SUMS'})
        for name,raw in before.items():self.assertEqual((self.home/name).read_bytes(),raw)
        self.assertEqual(cursor.stat().st_mode&0o777,0o644);return code,json.loads(blobs['report.json']),commands,blobs
    def test_receipt_preserves_user_software_cursor_and_captures_real_menu_files(self):
        code,r,commands,blobs=self.collect();self.assertEqual(code,0);self.assertEqual(r['selected_instance']['instance'],'target_123_4');self.assertIn(b'no_hardware_cursors=1',blobs['source/.config/hypr/configs/SystemSettings.lua']);self.assertIn('source/.config/wlogout/layout',blobs);self.assertEqual(r['calling_context']['XDG_CURRENT_DESKTOP'],'niri')
    def test_no_live_compositor_still_returns_file_receipt_without_any_ipc_mutation(self):
        code,r,commands,blobs=self.collect(False);self.assertEqual(code,3);self.assertIn('instance_selection_error',r);self.assertEqual([c for c in commands if c[0]=='hyprctl'],[['hyprctl','-j','instances']])
    def test_root_and_unknown_flags_never_collect(self):
        with mock.patch.object(self.m.os,'geteuid',return_value=0),self.assertRaises(ValueError):self.m.collect_actions()
        p=subprocess.run([sys.executable,'-B',str(self.artifact),'--help'],capture_output=True,text=True,timeout=3);self.assertEqual(p.returncode,0);self.assertIn('read-only',p.stdout.lower())


if __name__=='__main__':unittest.main(verbosity=2)
