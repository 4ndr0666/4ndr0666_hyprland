"""Disposable receiver battery for the no-repository Pi utility update."""
import base64
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import shlex
import socket
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
def load(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/(name+'.py'))
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
runtime=load('user_tools_update_runtime');builder=load('build_hyprland_user_tools_update')
sha=lambda data:hashlib.sha256(data).hexdigest()

class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='hypr-update-');self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.home=self.base/'home with spaces';self.home.mkdir()
        self.state=self.base/'state';self.state.mkdir()
        self.repository=self.base/'author';self.repository.mkdir()
        for source in set(builder.FILES.values())|{'config/'+a for a in builder.ANCHORS}|{'scripts/collect_hyprland_integration.py'}:
            p=self.repository/source;p.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/source,p)
        old_lua=b'-- captured user baseline\nreturn true\n'
        old_hint=b'#!/bin/bash\nprintf "old hint"\n'
        (self.repository/'config/hypr/UserConfigs/UserKeybinds.lua').write_bytes(old_lua)
        (self.repository/'config/hypr/scripts/KeyHints.sh').write_bytes(old_hint)
        self.git('init','-q','--initial-branch=main');self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid');self.git('add','.');self.git('commit','-qm','captured baseline')
        self.report={'collector_sha256':'56087d28d28e77f08b7d7fdda1708dd1a23e9643f496a178dda1296569b03ece','uid':os.getuid(),'host':socket.gethostname(),'machine':platform.machine(),'files':{}}
        for target,source in builder.FILES.items():
            path=self.home/target
            if target.startswith('.config/hypr/'):
                path.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(self.repository/source,path)
                self.report['files'][target.removeprefix('.config/')]={'exists':True,'symlink':False,'sha256':sha(path.read_bytes())}
            else:self.report['files'][target.removeprefix('.config/')]={'exists':False,'symlink':False}
            shutil.copy2(ROOT/source,self.repository/source)
        for label in builder.ANCHORS:
            path=self.home/'.config'/label;path.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/('config/'+label),path)
            self.report['files'][label]={'exists':True,'symlink':False,'sha256':sha(path.read_bytes())}
        for name in builder.ALIASES:self.report['files']['local-bin/'+name]={'exists':False,'symlink':False}
        self.git('add','.');self.git('commit','-qm','new candidate');self.tip=self.git('rev-parse','HEAD')
        self.script=self.base/'update.py'
        with mock.patch.object(builder,'ROOT',self.repository):self.meta=builder.build(self.report,self.tip,self.script)
        code=self.script.read_text();tail=code.split('CONFIG=json.loads(base64.b64decode("')[1].split('"))')[0]
        self.config=json.loads(base64.b64decode(tail))
        self.original={str(p.relative_to(self.home)):(p.read_bytes(),p.stat().st_mode&0o777) for p in self.home.rglob('*') if p.is_file()}
    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.repository),*args],stderr=subprocess.PIPE,text=True,timeout=30).strip()
    def install(self):
        with mock.patch.object(runtime,'missing_dependencies',return_value=[]):return runtime.install(self.config,self.home,self.state,self.script)
    def assert_original(self):
        for name,(data,mode) in self.original.items():
            p=self.home/name;self.assertEqual(p.read_bytes(),data);self.assertEqual(p.stat().st_mode&0o777,mode)
        for name in builder.ALIASES:self.assertFalse((self.home/'.local/bin'/name).is_symlink())
        self.assertFalse((self.home/'.config/4ndr0tools/4ndr0pac/4ndr0pac').exists())
    def test_build_repeat_and_author_refs_are_preserved(self):
        before=self.git('show-ref');other=self.base/'repeat.py'
        with mock.patch.object(builder,'ROOT',self.repository):builder.build(self.report,self.tip,other)
        self.assertEqual(self.script.read_bytes(),other.read_bytes());self.assertEqual(self.git('show-ref'),before)
    def test_builder_accepts_installed_canonical_aliases_without_rewriting(self):
        self.install()
        for target in builder.FILES:
            p=self.home/target
            self.report['files'][target.removeprefix('.config/')]={'exists':True,'symlink':False,'sha256':sha(p.read_bytes())}
        for name,relative in builder.ALIASES.items():
            p=self.home/'.local/bin'/name
            self.report['files']['local-bin/'+name]={'path':str(p),'exists':True,'symlink':True,'executable':True,'link_target':str(self.home/relative),'sha256':sha(p.read_bytes())}
        other=self.base/'installed-update.py'
        before={n:(os.readlink(self.home/'.local/bin'/n),(self.home/'.local/bin'/n).lstat().st_ino) for n in builder.ALIASES}
        with mock.patch.object(builder,'ROOT',self.repository):builder.build(self.report,self.tip,other)
        encoded=other.read_text().split('CONFIG=json.loads(base64.b64decode("')[1].split('"))')[0]
        config=json.loads(base64.b64decode(encoded))
        with mock.patch.object(runtime,'missing_dependencies',return_value=[]):result,rc=runtime.install(config,self.home,self.state,other)
        self.assertEqual(rc,0);self.assertEqual(result['status'],'ALREADY_INSTALLED_ACCEPTANCE_PENDING')
        self.assertEqual(before,{n:(os.readlink(self.home/'.local/bin'/n),(self.home/'.local/bin'/n).lstat().st_ino) for n in builder.ALIASES})
    def test_builder_refuses_unreviewed_existing_alias(self):
        self.install()
        for name in builder.FILES:
            self.report['files'][name.removeprefix('.config/')]={'exists':True,'symlink':False,'sha256':sha((self.home/name).read_bytes())}
        target=str(self.home/'.config/4ndr0tools/4ndr0pac/4ndr0pac')
        original={'path':str(self.home/'.local/bin/4ndr0pac'),'exists':True,'symlink':True,'executable':True,'link_target':target,'sha256':sha((self.home/'.local/bin/4ndr0pac').read_bytes())}
        for changes in [{'symlink':False},{'link_target':'/foreign/tool'},{'sha256':'1'*64},{'exists':False},{'executable':False}]:
            row={**original,**changes};self.report['files']['local-bin/4ndr0pac']=row
            with mock.patch.object(builder,'ROOT',self.repository):
                with self.assertRaisesRegex(ValueError,'existing command'):builder.build(self.report,self.tip,self.base/'must-not-build.py')
            self.assertFalse((self.base/'must-not-build.py').exists())
    def test_apply_all_payload_and_aliases_then_repeat_noop(self):
        result,rc=self.install();self.assertEqual(rc,0);self.assertEqual(result['status'],'INSTALLED_ACCEPTANCE_PENDING')
        for target,source in builder.FILES.items():self.assertEqual((self.home/target).read_bytes(),(ROOT/source).read_bytes())
        for name,relative in builder.ALIASES.items():self.assertEqual(os.readlink(self.home/'.local/bin'/name),str(self.home/relative))
        count=len(list(self.state.iterdir()));again,rc=self.install();self.assertEqual(again['status'],'ALREADY_INSTALLED_ACCEPTANCE_PENDING');self.assertEqual(len(list(self.state.iterdir())),count)
    def test_missing_dependencies_change_no_config(self):
        with mock.patch.object(runtime,'missing_dependencies',return_value=['mpv']):result,rc=runtime.install(self.config,self.home,self.state,self.script)
        self.assertEqual(rc,3);self.assertEqual(result['application'],'UNCHANGED');self.assert_original()
    def test_package_stage_is_explicit_and_after_target_guards(self):
        original=runtime.subprocess.run;observed=[]
        def run(argv,**kwargs):
            if argv[0]=='sudo':observed.append(argv);return subprocess.CompletedProcess(argv,0)
            return original(argv,**kwargs)
        with mock.patch.object(runtime,'missing_dependencies',return_value=['mpv','notify-send']),mock.patch.object(runtime.sys.stdin,'isatty',return_value=True),mock.patch.object(runtime.subprocess,'run',side_effect=run):
            runtime.install_dependencies(self.config,self.home,self.state)
        self.assertEqual(observed,[['sudo','pacman','-Syu','--needed','libnotify','mpv']]);self.assert_original()
    def test_arch_prompt_toolkit_detection_uses_official_package_name(self):
        with mock.patch.object(runtime.shutil,'which',return_value='/fixture/tool'),mock.patch('importlib.util.find_spec',return_value=None):
            self.assertEqual(runtime.missing_dependencies(),['python-prompt_toolkit'])
        manifest=subprocess.check_output(['bash','-c','source "$1"; printf "%s\\n" "${CORE_PACKAGES[@]}"','manifest',str(ROOT/'install-scripts/core/package-manifest.sh')],text=True,timeout=15).splitlines()
        self.assertIn('python-prompt_toolkit',manifest)
        self.assertNotIn('python-prompt-toolkit',manifest)
    def test_dependency_hint_lists_exact_detected_providers(self):
        with mock.patch.object(runtime,'missing_dependencies',return_value=['lf','notify-send','python-prompt_toolkit']):
            result,rc=runtime.install(self.config,self.home,self.state,self.script)
        self.assertEqual(rc,3)
        self.assertEqual(shlex.split(result['package_command']),['sudo','pacman','-Syu','--needed','lf','libnotify','python-prompt_toolkit'])
        self.assert_original()
    def test_package_identity_and_retry_preserve_failed_dependency_record(self):
        old=self.state/'dependency-previous.json'
        old.write_text('{"phase":"PACKAGE_COMMAND_EXITED","exit":1,"argv":["sudo","pacman","-Syu","--needed","python-prompt-toolkit"]}\n')
        before=old.read_bytes();pending=['mpv','notify-send','python-prompt_toolkit','wofi'];observed=[]
        actual=runtime.subprocess.run
        def run(argv,**kwargs):
            if argv[0]!='sudo':return actual(argv,**kwargs)
            observed.append(argv)
            # Independent fixture registry: the hyphenated name is not a package.
            allowed={'libnotify','mpv','python-prompt_toolkit','wofi'}
            unknown=set(argv[4:])-allowed
            if unknown:return subprocess.CompletedProcess(argv,1)
            pending.clear();return subprocess.CompletedProcess(argv,0)
        with mock.patch.object(runtime,'missing_dependencies',side_effect=lambda *_:list(pending)),mock.patch.object(runtime.sys.stdin,'isatty',return_value=True),mock.patch.object(runtime.subprocess,'run',side_effect=run):
            runtime.install_dependencies(self.config,self.home,self.state)
            self.assert_original()
            result,rc=runtime.install(self.config,self.home,self.state,self.script)
        self.assertEqual(observed,[['sudo','pacman','-Syu','--needed','libnotify','mpv','python-prompt_toolkit','wofi']])
        self.assertEqual(rc,0);self.assertEqual(result['status'],'INSTALLED_ACCEPTANCE_PENDING')
        self.assertEqual(old.read_bytes(),before)
        for target,source in builder.FILES.items():self.assertEqual((self.home/target).read_bytes(),(ROOT/source).read_bytes())
    def test_changed_baseline_prevents_any_package_command(self):
        self.config['host']='wrong-host'
        with mock.patch.object(runtime.subprocess,'run') as calls:
            with self.assertRaisesRegex(ValueError,'target host'):runtime.install_dependencies(self.config,self.home,self.state)
        calls.assert_not_called();self.assert_original()
    def test_declined_package_transaction_applies_no_payload(self):
        original=runtime.subprocess.run
        def run(argv,**kwargs):
            return subprocess.CompletedProcess(argv,1) if argv[0]=='sudo' else original(argv,**kwargs)
        with mock.patch.object(runtime,'missing_dependencies',return_value=['mpv']),mock.patch.object(runtime.sys.stdin,'isatty',return_value=True),mock.patch.object(runtime.subprocess,'run',side_effect=run):
            with self.assertRaisesRegex(RuntimeError,'failed/declined'):runtime.install_dependencies(self.config,self.home,self.state)
        self.assert_original()
    def test_plan_makes_no_config_changes(self):
        with mock.patch.object(runtime,'missing_dependencies',return_value=[]):result,rc=runtime.install(self.config,self.home,self.state,self.script,True)
        self.assertEqual(result['status'],'PLAN_READY');self.assert_original();self.assertEqual(list(self.state.iterdir()),[])
    def test_unknown_personal_change_is_preserved_before_any_write(self):
        target=self.home/'.config/hypr/UserConfigs/UserKeybinds.lua';target.write_text('new personal customization')
        with self.assertRaisesRegex(ValueError,'destination changed'):self.install()
        self.assertEqual(target.read_text(),'new personal customization');self.assertFalse((self.home/'.config/4ndr0tools').exists())
    def test_new_user_alias_is_not_overwritten(self):
        p=self.home/'.local/bin/wofi_media.sh';p.parent.mkdir(parents=True);p.write_text('personal utility')
        with self.assertRaisesRegex(ValueError,'user command'):self.install()
        self.assertEqual(p.read_text(),'personal utility');self.assertFalse((self.home/'.config/4ndr0tools').exists())
    def test_symlink_parent_escape_is_refused(self):
        other=self.base/'other';other.mkdir();(self.home/'.local').symlink_to(other,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'parent'):self.install()
        self.assertEqual(list(other.iterdir()),[])
    def test_hardlinked_user_file_is_not_replaced(self):
        p=self.home/'.config/hypr/UserConfigs/UserKeybinds.lua';other=self.home/'linked-copy';os.link(p,other)
        with self.assertRaisesRegex(ValueError,'hardlinked'):self.install()
        self.assertEqual(p.stat().st_ino,other.stat().st_ino);self.assert_original()
    def test_plan_cannot_be_combined_with_mutating_modes(self):
        for args in [['--plan','--rollback','unused'],['--plan','--install-dependencies']]:
            p=subprocess.run([os.sys.executable,str(self.script),*args],env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.state)},capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,2,p.stderr)
        self.assertFalse((self.state/'gup-r7').exists());self.assert_original()
    def test_corrupt_payload_refused_before_config(self):
        self.config['payload_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'integrity'):self.install()
        self.assert_original()
    def test_wrong_host_is_refused(self):
        self.config['host']='different-host'
        with self.assertRaisesRegex(ValueError,'target host'):self.install()
        self.assert_original()
    def test_all_file_publication_failure_points_restore_originals(self):
        original=runtime.atomic_file
        for fail_at in range(1,9):
            calls=0
            def failing(*args,**kwargs):
                nonlocal calls
                calls+=1
                if calls==fail_at:raise OSError('injected file publication failure')
                return original(*args,**kwargs)
            with mock.patch.object(runtime,'atomic_file',side_effect=failing):
                with self.assertRaisesRegex(RuntimeError,'recovery=RESTORED'):self.install()
            self.assert_original()
    def test_failure_after_real_publication_is_recovered(self):
        original=runtime.atomic_file;calls=0
        def failing(*args,**kwargs):
            nonlocal calls
            calls+=1;original(*args,**kwargs)
            if calls==3:raise OSError('injected after publication')
        with mock.patch.object(runtime,'atomic_file',side_effect=failing):
            with self.assertRaisesRegex(RuntimeError,'recovery=RESTORED'):self.install()
        self.assert_original()
    def test_each_alias_failure_restores_files_and_prior_links(self):
        original=runtime.os.symlink
        for fail_at in range(1,4):
            count=0
            def fail(*args,**kwargs):
                nonlocal count
                count+=1
                if count==fail_at:raise OSError('injected alias failure')
                return original(*args,**kwargs)
            with mock.patch.object(runtime.os,'symlink',side_effect=fail):
                with self.assertRaisesRegex(RuntimeError,'recovery=RESTORED') as caught:self.install()
            self.assertTrue(Path(caught.exception.result['archive']).is_file());self.assert_original()
    def test_retained_intent_can_be_recovered_after_interruption(self):
        original=runtime.atomic_file;calls=0
        def fail(*args,**kwargs):
            nonlocal calls
            calls+=1;original(*args,**kwargs)
            if calls==3:raise OSError('simulated interruption after write')
        with mock.patch.object(runtime,'atomic_file',side_effect=fail),mock.patch.object(runtime,'restore',side_effect=OSError('recovery unavailable')):
            with self.assertRaisesRegex(RuntimeError,'recovery unavailable') as caught:self.install()
        journal=Path(caught.exception.result['journal']);self.assertEqual(json.loads(journal.read_text())['phase'],'RECOVERY_REQUIRED')
        runtime.restore(journal);self.assert_original()
    def test_tampered_backup_blocks_all_restoration(self):
        result,_=self.install();journal=Path(result['transaction'])/'journal.json'
        data=json.loads(journal.read_text());backup=journal.parent/next(row['backup'] for row in data['rows'] if 'backup' in row);backup.write_text('tampered')
        current=(self.home/'.config/hypr/scripts/KeyHints.sh').read_bytes()
        with self.assertRaisesRegex(ValueError,'backup differs'):runtime.restore(journal)
        self.assertEqual((self.home/'.config/hypr/scripts/KeyHints.sh').read_bytes(),current)
    def test_concurrent_cli_holds_existing_lock_inode(self):
        managed=self.state/'gup-r7/user-tool-update';managed.mkdir(parents=True);path=managed/'lock'
        with path.open('w') as lock:
            inode=path.stat().st_ino;fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            p=subprocess.run([os.sys.executable,str(self.script),'--plan'],env={**os.environ,'HOME':str(self.home),'XDG_STATE_HOME':str(self.state)},capture_output=True,text=True,timeout=15)
            self.assertEqual(p.returncode,1);self.assertIn('another update',p.stderr);self.assertEqual(path.stat().st_ino,inode)
        self.assert_original()
    def test_rollback_restores_exact_original_bytes_and_modes(self):
        result,_=self.install();journal=Path(result['transaction'])/'journal.json';data=runtime.restore(journal)
        self.assertEqual(data['phase'],'RESTORED');self.assert_original()
    def test_later_edit_blocks_entire_rollback(self):
        result,_=self.install();p=self.home/'.config/hypr/UserConfigs/UserKeybinds.lua';p.write_text('later user edit')
        before=(self.home/'.config/hypr/scripts/KeyHints.sh').read_bytes()
        with self.assertRaisesRegex(ValueError,'rollback destination changed'):runtime.restore(Path(result['transaction'])/'journal.json')
        self.assertEqual(p.read_text(),'later user edit');self.assertEqual((self.home/'.config/hypr/scripts/KeyHints.sh').read_bytes(),before)
    def test_unrelated_user_file_is_never_changed(self):
        p=self.home/'.config/hypr/UserConfigs/private.lua';p.write_text('keep my unrelated config')
        result,_=self.install();self.assertEqual(p.read_text(),'keep my unrelated config')
        runtime.restore(Path(result['transaction'])/'journal.json');self.assertEqual(p.read_text(),'keep my unrelated config')
    def test_custom_report_baseline_is_not_treated_as_canonical(self):
        label='hypr/UserConfigs/UserKeybinds.lua';self.report['files'][label]['sha256']='0'*64
        with mock.patch.object(builder,'ROOT',self.repository):
            with self.assertRaisesRegex(ValueError,'custom baseline'):builder.build(self.report,self.tip,self.base/'custom.py')
    def test_fetched_style_script_does_not_contain_unresolved_templates(self):
        compile(self.script.read_bytes(),str(self.script),'exec')
        self.assertEqual(sha(self.script.read_bytes()),self.meta['sha256'])

if __name__=='__main__':unittest.main()
