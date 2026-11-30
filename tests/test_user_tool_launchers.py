"""Integration contracts for config-owned utility sources and native launch names."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import socket
import threading
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('deploy_user_tools',ROOT/'scripts/deploy_user_tools.py')
module=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(module)

class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='hypr-user-tools-');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.home=self.base/'home with spaces';self.home.mkdir()
        self.tools=self.home/'.config/4ndr0tools'
        shutil.copytree(ROOT/'config/4ndr0tools',self.tools)
        self.bin=self.home/'.local/bin'
    def test_all_canonical_names_and_repeat_are_idempotent(self):
        result=module.deploy(self.home);self.assertEqual(result['status'],'LINKED')
        before={p.name:(os.readlink(p),p.lstat().st_ino) for p in self.bin.iterdir()}
        result=module.deploy(self.home);self.assertTrue(all(r['status']=='already-linked' for r in result['commands']))
        self.assertEqual(before,{p.name:(os.readlink(p),p.lstat().st_ino) for p in self.bin.iterdir()})
    def test_existing_executable_user_command_is_preserved(self):
        self.bin.mkdir(parents=True);command=self.bin/'wofi_media.sh';command.write_text('#!/bin/bash\nexit 0\n');command.chmod(0o700)
        before=command.read_bytes();result=module.deploy(self.home)
        self.assertEqual(command.read_bytes(),before);self.assertFalse(command.is_symlink())
        self.assertEqual(next(r for r in result['commands'] if r['name']=='wofi_media.sh')['status'],'retained-user-command')
    def test_existing_unavailable_command_is_preserved_and_reported(self):
        self.bin.mkdir(parents=True);command=self.bin/'4ndr0pac';command.write_text('private user file')
        result=module.deploy(self.home);self.assertEqual(result['status'],'PRESERVED_UNAVAILABLE');self.assertEqual(command.read_text(),'private user file')
    def test_payload_validation_precedes_alias_creation(self):
        (self.tools/'4ndr0pac/repository_setup.py').unlink()
        with self.assertRaisesRegex(ValueError,'payload'):module.deploy(self.home)
        self.assertFalse(self.bin.exists())
    def test_invalid_backend_is_rejected_before_links(self):
        (self.tools/'4ndr0pac/4ndr0pac.sh').write_text('if broken\n')
        with self.assertRaisesRegex(ValueError,'invalid Bash'):module.deploy(self.home)
        self.assertFalse(self.bin.exists())
    def test_parent_symlink_does_not_redirect_writes(self):
        other=self.base/'other';other.mkdir();(self.home/'.local').symlink_to(other,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'parent'):module.deploy(self.home)
        self.assertEqual(list(other.iterdir()),[])
    def test_symlink_payload_is_rejected(self):
        path=self.tools/'wl-media/wl-media';path.unlink();path.symlink_to('/bin/true')
        with self.assertRaisesRegex(ValueError,'payload'):module.deploy(self.home)
        self.assertFalse(self.bin.exists())
    def test_partial_failure_removes_only_owned_links(self):
        original=module.os.symlink;count=0
        def failing(target,path):
            nonlocal count
            count+=1
            if count==2:raise OSError('injected publication failure')
            return original(target,path)
        with mock.patch.object(module.os,'symlink',side_effect=failing):
            with self.assertRaisesRegex(OSError,'injected'):module.deploy(self.home)
        self.assertEqual(list(self.bin.iterdir()),[])
    def test_rollback_preserves_a_link_edited_during_failure(self):
        original=module.os.symlink;count=0
        def failing(target,path):
            nonlocal count
            count+=1
            if count==2:
                first=self.bin/'4ndr0pac';first.unlink();first.write_text('intervening user edit')
                raise OSError('injected publication failure')
            return original(target,path)
        with mock.patch.object(module.os,'symlink',side_effect=failing):
            with self.assertRaises(OSError):module.deploy(self.home)
        self.assertEqual((self.bin/'4ndr0pac').read_text(),'intervening user edit')
    def test_actual_frontend_alias_can_report_version_without_backend_actions(self):
        module.deploy(self.home)
        p=subprocess.run([str(self.bin/'4ndr0pac'),'--version'],env={**os.environ,'HOME':str(self.home)},capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr);self.assertTrue(p.stdout.strip())
    def test_actual_media_alias_can_cancel_with_no_local_bin_in_path(self):
        module.deploy(self.home);fake=self.base/'providers';fake.mkdir()
        for name in ['wofi','jq','socat','mpv','notify-send']:
            path=fake/name;path.write_text('#!/bin/bash\n'+('printf "Exit\\n"\n' if name=='wofi' else 'exit 0\n'));path.chmod(0o700)
        p=subprocess.run([str(self.bin/'wofi_media.sh')],env={**os.environ,'HOME':str(self.home),'PATH':str(fake)+':/usr/bin:/bin'},capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
    def test_real_lua_bindings_route_to_the_installed_aliases(self):
        lua=shutil.which('lua') or shutil.which('lua5.4') or shutil.which('texlua')
        self.assertTrue(lua,'Native Lua runtime required for the binding contract')
        harness=self.base/'binding-test.lua'
        harness.write_text('''local binds = {}
hl = {dsp = {exec_cmd = function(command) return command end, focus = function(_) return {} end, layout = function(_) return {} end}, bind = function(key, command, _) binds[key] = command end, unbind = function(key) binds[key] = nil end}
dofile(arg[1])
print(binds["SUPER + SHIFT + F8"])
print(binds["SUPER + SHIFT + F10"])
print(binds["SUPER + F10"])
print(binds["SUPER + F2"])
''')
        p=subprocess.run([lua,str(harness),str(ROOT/'config/hypr/UserConfigs/UserKeybinds.lua')],env={**os.environ,'HOME':str(self.home)},capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr);rows=p.stdout.splitlines()
        self.assertEqual(shlex.split(rows[0]),['kitty','-e',str(self.bin/'4ndr0pac')])
        self.assertEqual(shlex.split(rows[1]),[str(self.bin/'wofi_media.sh')])
        self.assertEqual(shlex.split(rows[2]),['mpv','--player-operation-mode=pseudo-gui']);self.assertEqual(shlex.split(rows[3]),['kitty','-e','lf'])
    def test_empty_directory_is_a_normal_media_result(self):
        fake=self.base/'providers';fake.mkdir();directory=self.base/'empty media';directory.mkdir()
        for name in ['wofi','mpv','notify-send']:
            p=fake/name;p.write_text('#!/bin/bash\nexit 0\n');p.chmod(0o700)
        result=subprocess.run(['bash','-c','source "$1"; generate_and_play_playlist "$2"','media-test',str(ROOT/'config/4ndr0tools/wl-media/wl-media'),str(directory)],env={**os.environ,'HOME':str(self.home),'PATH':str(fake)+':/usr/bin:/bin'},capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(list((self.home/'.config/mpv/playlists').iterdir()),[])
    def test_normal_copy_workflow_wires_after_payload_and_restores(self):
        source=(ROOT/'copy.sh').read_text()
        call='python3 "$SOURCE_ROOT/scripts/deploy_user_tools.py"'
        self.assertGreater(source.index(call),source.index('restore_hypr_files "$LOG"'))
        self.assertIn('4ndr0tools',(ROOT/'scripts/lib_copy.sh').read_text())

MEDIA_SPEC=importlib.util.spec_from_file_location('media_ipc',ROOT/'config/4ndr0tools/wl-media/media_ipc.py')
media=importlib.util.module_from_spec(MEDIA_SPEC);MEDIA_SPEC.loader.exec_module(media)

COLLECT_SPEC=importlib.util.spec_from_file_location('collect_hyprland',ROOT/'scripts/collect_hyprland_integration.py')
collector=importlib.util.module_from_spec(COLLECT_SPEC);COLLECT_SPEC.loader.exec_module(collector)

class NativeCollectorTests(unittest.TestCase):
    def test_only_read_only_probes_and_selected_bind_identities_are_retained(self):
        with tempfile.TemporaryDirectory(prefix='hypr-collector-test-') as td:
            base=Path(td);home=base/'home';config=home/'.config/hypr/UserConfigs';config.mkdir(parents=True)
            sentinel=config/'UserKeybinds.lua';sentinel.write_text('user-owned configuration')
            before=sentinel.read_bytes();observed=[]
            def run(argv,**kwargs):
                observed.append(argv)
                if argv[-1]=='binds':
                    data=json.dumps([{'key':'F10','modmask':65,'dispatcher':'exec','arg':str(home/'secret-private-command')}, {'key':'F1','modmask':64,'dispatcher':'exec','arg':'secret that must not be retained'}]).encode()
                elif argv[-1]=='monitors':data=b'[{"disabled":false}]'
                else:data=b'\n'
                return subprocess.CompletedProcess(argv,0,data,b'')
            with mock.patch.object(collector.subprocess,'run',side_effect=run):result=collector.capture(home,base/'state')
            self.assertEqual(sentinel.read_bytes(),before)
            self.assertEqual(observed,[['hyprctl','version'],['hyprctl','configerrors'],['hyprctl','-j','monitors'],['hyprctl','instances'],['hyprctl','-j','binds']])
            report_path=Path(result['evidence_directory'])/'report.json';report=json.loads(report_path.read_text())
            self.assertEqual(report['status'],'COLLECTED_NEEDS_REVIEW');self.assertEqual(result['active_monitors'],1)
            self.assertNotIn('secret-private-command',report_path.read_text());self.assertFalse((report_path.parent/'binds.stdout').exists())
            self.assertEqual(hashlib.sha256(Path(result['archive']).read_bytes()).hexdigest(),result['sha256'])
    def test_missing_compositor_is_observed_without_fabricating_acceptance(self):
        with tempfile.TemporaryDirectory(prefix='hypr-collector-test-') as td:
            home=Path(td);(home/'.config').mkdir()
            with mock.patch.object(collector.subprocess,'run',side_effect=FileNotFoundError('hyprctl unavailable')):
                result=collector.capture(home,home/'state')
            report=json.loads((Path(result['evidence_directory'])/'report.json').read_text())
            self.assertTrue(all(row['error'] for row in report['commands']))
            self.assertFalse(result['configerrors']['exit_zero']);self.assertFalse(result['full_certification'])

class MediaIPCTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='mpv-ipc-');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.path=self.base/'socket with spaces';self.requests=[]
    def server(self,error='success'):
        self.listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.listener.bind(str(self.path));self.listener.listen();self.listener.settimeout(3)
        self.addCleanup(self.listener.close)
        def serve():
            try:
                connection,_=self.listener.accept()
                with connection:
                    connection.settimeout(3);data=b''
                    while b'\n' not in data:
                        part=connection.recv(4096)
                        if not part:return
                        data+=part
                    self.requests.append(json.loads(data.split(b'\n')[0]))
                    connection.sendall((json.dumps({'event':'idle'})+'\n'+json.dumps({'request_id':1,'error':error})+'\n').encode())
            except (OSError,ValueError):return
        thread=threading.Thread(target=serve,daemon=True);thread.start();self.addCleanup(lambda:thread.join(timeout=4))
    def test_queue_preserves_paths_and_requires_acknowledgement(self):
        self.server();name='movie "quoted"; $safe.mp4'
        with mock.patch.object(media,'discover',return_value={str(self.path):{os.getpid()}}),mock.patch.object(media,'is_mpv',return_value=True):media.queue(str(self.path),name)
        self.assertEqual(self.requests,[{'command':['loadfile',name,'append-play'],'request_id':1}])
    def test_foreign_peer_is_rejected_before_any_command(self):
        self.server()
        with mock.patch.object(media,'discover',return_value={str(self.path):{os.getpid()+10000}}),mock.patch.object(media,'is_mpv',return_value=True):
            with self.assertRaisesRegex(ValueError,'peer'):media.queue(str(self.path),'movie.mp4')
        self.assertEqual(self.requests,[])
    def test_unknown_socket_is_not_contacted(self):
        with mock.patch.object(media,'discover',return_value={}):
            with self.assertRaisesRegex(ValueError,'not an accessible mpv'):media.queue(str(self.path),'movie.mp4')
    def test_mpv_error_response_is_not_success(self):
        self.server('invalid parameter')
        with mock.patch.object(media,'discover',return_value={str(self.path):{os.getpid()}}),mock.patch.object(media,'is_mpv',return_value=True):
            with self.assertRaisesRegex(ValueError,'rejected'):media.queue(str(self.path),'movie.mp4')
    def test_all_player_controls_verify_state_and_do_not_retry_attempted_peers(self):
        candidates = {'/run/user/mpv one.sock': {11}, '/tmp/mpv alias.sock': {11},
                      '/tmp/mpv other.sock': {12}}
        commands = []
        def request(_, command, request_id):
            commands.append((command, request_id))
            if request_id == 2:
                return len(commands) == 2

        with mock.patch.object(media, 'discover', return_value=candidates), \
             mock.patch.object(media, 'verified_peer', side_effect=lambda _, path, owners: next(iter(owners))) as peer, \
             mock.patch.object(media, 'request', side_effect=request):
            confirmed, failed = media.set_all_paused(True)
        self.assertEqual(confirmed, {11})
        self.assertEqual(list(failed), ['/tmp/mpv other.sock'])
        self.assertEqual(peer.call_count, 2)
        self.assertEqual(commands, [(['set_property', 'pause', True], 1), (['get_property', 'pause'], 2)] * 2)

    def test_all_player_partial_failure_is_nonzero_and_never_retries_after_send(self):
        candidates = {'/tmp/first': {11}, '/tmp/second': {11}}
        with mock.patch.object(media, 'discover', return_value=candidates), \
             mock.patch.object(media, 'verified_peer', return_value=11) as peer, \
             mock.patch.object(media, 'request', side_effect=TimeoutError('deadline')) as request:
            confirmed, failures = media.set_all_paused(False)
        self.assertFalse(confirmed)
        self.assertEqual(failures, {'/tmp/first': 'deadline'})
        peer.assert_called_once()
        request.assert_called_once()

    def test_discovery_preserves_full_paths_and_filters_other_processes(self):
        self.listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.listener.bind(str(self.path));self.addCleanup(self.listener.close)
        proc=self.base/'proc';(proc/'123/fd').mkdir(parents=True);(proc/'net').mkdir()
        (proc/'123/exe').symlink_to('/usr/bin/mpv');(proc/'123/fd/7').symlink_to('socket:[456]')
        (proc/'net/unix').write_text('Num RefCount Protocol Flags Type St Inode Path\n000: 2 0 00010000 0001 01 456 '+str(self.path)+'\n')
        self.assertEqual(media.discover(proc),{str(self.path):{123}})
        (proc/'123/exe').unlink();(proc/'123/exe').symlink_to('/usr/bin/other-app')
        self.assertEqual(media.discover(proc),{})
    def test_a_running_mpv_survives_package_binary_replacement(self):
        proc=self.base/'proc';(proc/'123').mkdir(parents=True)
        (proc/'123/exe').symlink_to('/usr/bin/mpv (deleted)')
        self.assertTrue(media.is_mpv(123,proc))

if __name__=='__main__':unittest.main()
