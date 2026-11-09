#!/usr/bin/env python3
"""Behavioral gates. Package commands are fake executables; no package changes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / '4ndr0pac.sh'
FRONTEND = ROOT / '4ndr0pac'

class RuntimeContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='pac-audit-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'; self.bin.mkdir()
        self.log = self.root / 'calls'
        self.env = dict(os.environ, PATH=f'{self.bin}:/usr/bin:/bin', HOME=str(self.root),
                        TMPDIR=str(self.root), CALL_LOG=str(self.log), TERM='dumb')
        self.shim('sudo', 'exec "$@"')
        self.shim('pacman', '''printf '%s\\n' "$*" >> "$CALL_LOG"
if [[ "${1:-}" == -Qq ]]; then printf '%s\\n' example; fi
exit "${PACMAN_RC:-0}"''')
        self.shim('pacman-key', 'printf "key %s\\n" "$*" >> "$CALL_LOG"')
        self.shim('pacman-conf', 'printf "%s/db\\n" "$HOME"')
        self.shim('uname', 'printf "%s\\n" "${TEST_ARCH:-aarch64}"')
        # Never permit an unexpected package helper or network request.
        for name in ['curl','reflector','pacman-mirrors','yay','paru','flatpak','snap']:
            self.shim(name, 'printf "unexpected %s\\n" "$0" >> "$CALL_LOG"; exit 91')

    def shim(self, name, body):
        p = self.bin / name
        p.write_text('#!/bin/bash\nset -euo pipefail\n' + body + '\n'); p.chmod(0o700)

    def run_command(self, args, *, input='', **env):
        return subprocess.run(args, env=dict(self.env, **env), input=input, text=True,
                              capture_output=True, timeout=15)

    def backend(self, *args, **kw):
        return self.run_command(['bash', str(BACKEND), *args], **kw)

    def function(self, code, **kw):
        # The real source exposes functions but performs no startup when sourced.
        return self.run_command(['bash', '-c', 'source "$1"; '+code, 'test', str(BACKEND)], **kw)

    def calls(self):
        return self.log.read_text() if self.log.exists() else ''

    def test_version_never_sweeps_another_invocation(self):
        sentinel = self.root / '4ndr0pac-user-backup'; sentinel.mkdir()
        (sentinel/'keep').write_text('user data')
        p = self.backend('version')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual((sentinel/'keep').read_text(), 'user data')
        self.assertEqual(list(self.root.glob('4ndr0pac.*')), [])
        self.assertEqual(self.calls(), '')

    def test_cleanup_failure_reports_owned_path_and_exit(self):
        self.shim('rm','exit 79')
        p=self.backend('version')
        self.assertEqual(p.returncode,79)
        self.assertIn('owned temporary directory',p.stderr)
        self.assertEqual(len(list(self.root.glob('4ndr0pac.*'))),1)

    def test_primary_failure_survives_cleanup_failure(self):
        self.shim('rm','exit 79')
        p=self.backend('unknown')
        self.assertEqual(p.returncode,2)
        self.assertIn('owned temporary directory',p.stderr)

    def test_cli_native_install_preserves_argv(self):
        self.shim('pacman','python3 -c \'import json,os,sys;open(os.environ["CALL_LOG"],"w").write(json.dumps(sys.argv[1:]))\' "$@"')
        p=self.backend('i','two words',"quote'arg",'$(touch nope)')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(self.calls()),['-S','--','two words',"quote'arg",'$(touch nope)'])
        self.assertFalse((self.root/'nope').exists())

    def test_file_query_does_not_sync_database(self):
        p=self.backend('f','libfoo.so')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls().strip(),'-F -- libfoo.so')

    def test_diff_supports_space_and_apostrophe_paths(self):
        a=self.root/"a ' file"; b=self.root/'b file'
        a.write_text('old\n'); b.write_text('new\n')
        p=self.backend('diff',str(a),str(b))
        self.assertEqual(p.returncode,1,p.stderr)
        self.assertIn('old',p.stdout); self.assertIn('new',p.stdout)

    def test_update_failure_never_runs_secondary_updates(self):
        p=self.function('AUR_Helper=pacman; func_u',PACMAN_RC='42')
        self.assertEqual(p.returncode,42)
        self.assertEqual(self.calls().splitlines(),['-Syu --color always'])

    def test_interactive_failure_returns_menu_without_continuing_directive(self):
        # One child process per directive restores errexit in its execution.
        self.shim('yay','printf "update failed\\n" >> "$CALL_LOG"; exit 42')
        p=self.backend(input='u\n\nq\n')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('Task failed (exit 42)',p.stderr)
        self.assertEqual(self.calls().splitlines(),['update failed'])

    def test_arm_mirrors_never_call_desktop_generators(self):
        p=self.function('_refresh_mirrors')
        self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(self.calls(),'')

    def test_arm_repositories_rejected_before_any_mutation(self):
        for key in ['c','g']:
            p=self.backend(key,input='1\n')
            self.assertEqual(p.returncode,2,p.stderr)
        self.assertEqual(self.calls(),'')

    def test_existing_database_lock_is_preserved(self):
        db=self.root/'db'; db.mkdir(); lock=db/'db.lck'; lock.write_text('owned')
        p=self.backend('z',input='yes\n')
        self.assertNotEqual(p.returncode,0)
        self.assertEqual(lock.read_text(),'owned'); self.assertEqual(self.calls(),'')

    def test_failed_signed_upgrade_decline_preserves_status(self):
        p=self.backend('z',input='n\n',PACMAN_RC='44')
        self.assertEqual(p.returncode,44,p.stderr)
        self.assertEqual(self.calls().splitlines(),['-Syu'])

    def test_missing_trust_anchors_never_relaxes_signatures(self):
        p=self.function('_repair_keyring')
        self.assertEqual(p.returncode,1,p.stderr)
        self.assertIn('verified distribution recovery media',p.stderr)
        self.assertEqual(self.calls().splitlines(),['-Qq'])

    def test_frontend_denial_and_dry_run_never_execute_backend(self):
        fake=self.bin/'fake'; self.shim('fake','printf "called\\n" >> "$CALL_LOG"; exit 37')
        for directive in ['Remove Packages','rollback','chaotic','remove-de']:
            p=self.run_command(['python3',str(FRONTEND),'--backend',str(fake),directive],input='n\n')
            self.assertEqual(p.returncode,130,p.stderr)
        p=self.run_command(['python3',str(FRONTEND),'--backend',str(fake),'--dry-run','Remove Packages','example'])
        self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(self.calls(),'')

    def test_frontend_safe_status_propagates(self):
        fake=self.bin/'fake'; self.shim('fake','exit 37')
        p=self.run_command(['python3',str(FRONTEND),'--backend',str(fake),'Package Info','example'])
        self.assertEqual(p.returncode,37,p.stderr)

    def test_picker_database_failure_never_installs_partial_output(self):
        self.shim('pacman','printf "partial-package\\n"; exit 49')
        self.shim('fzf','cat')
        p=self.backend('i')
        self.assertEqual(p.returncode,49,p.stderr)
        self.assertEqual(self.calls(),'')

    def test_picker_cancel_is_success_without_transaction(self):
        self.shim('pacman','printf "example\\n"')
        self.shim('fzf','cat >/dev/null; exit 130')
        p=self.backend('i')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls(),'')

    def test_empty_orphan_query_and_real_failure_are_distinct(self):
        self.shim('pacman','exit 1')
        p=self.function('WORK_DIR="$HOME"; result=(); _query_orphans result; echo "count=${#result[@]}"')
        self.assertEqual(p.returncode,0,p.stderr); self.assertIn('count=0',p.stdout)
        self.shim('pacman','echo "database unavailable" >&2; exit 1')
        p=self.function('WORK_DIR="$HOME"; result=(); _query_orphans result')
        self.assertEqual(p.returncode,1,p.stderr); self.assertIn('database unavailable',p.stderr)

    def test_report_never_turns_provider_failure_into_zero(self):
        self.shim('checkupdates', 'echo "mirror unavailable" >&2; exit 1')
        p=self.function('WORK_DIR="$HOME"; _report_count Updates 2 checkupdates')
        self.assertEqual(p.returncode,1)
        self.assertIn('unavailable (exit 1)',p.stdout)
        self.assertNotIn('Updates: 0',p.stdout)
        self.shim('checkupdates','exit 2')
        p=self.function('WORK_DIR="$HOME"; _report_count Updates 2 checkupdates')
        self.assertEqual(p.returncode,0)
        self.assertIn('Updates: 0',p.stdout)

    def test_flag_forwarding_before_after_and_literal_separator(self):
        for args in [('flag=--needed','i','example'),('i','flag=--needed','example')]:
            self.log.unlink(missing_ok=True)
            p=self.backend(*args)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(self.calls().strip(),'--needed -S -- example')
        self.log.unlink(missing_ok=True)
        p=self.backend('i','--','flag=literal')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls().strip(),'-S -- flag=literal')

    def test_helper_provider_matrix_preserves_arguments_and_exit(self):
        for helper in ['yay','paru','pikaur','aurman','pakku','trizen','pacaur','pamac']:
            self.shim(helper,'printf "%s\\n" "$*" > "$CALL_LOG"; exit 38')
            p=self.function(f'AUR_Helper={helper}; aur_exec -S -- "a package"')
            self.assertEqual(p.returncode,38,p.stderr)
            self.assertIn('a package',self.calls())
            if helper=='pamac':self.assertEqual(self.calls().strip(),'install -- a package')

    def test_pamac_translates_flags_and_rejects_unknown_options(self):
        self.shim('pamac','printf "%s\\n" "$*" > "$CALL_LOG"')
        p=self.function('AUR_Helper=pamac; argument_flag=(--noconfirm --needed); aur_exec -S pkg')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(self.calls().strip(),'install --no-confirm --no-reinstall -- pkg')
        self.log.unlink()
        p=self.function('AUR_Helper=pamac; argument_flag=(--invalid-option); aur_exec -S pkg')
        self.assertEqual(p.returncode,2);self.assertEqual(self.calls(),'')

    def test_failed_retry_picker_cannot_remove_partial_output(self):
        self.shim('pacman','if [[ "${1:-}" == -Qq ]]; then echo example; exit 0; fi; echo "remove" >> "$CALL_LOG"; exit 42')
        self.shim('fzf', 'if [[ -e "$HOME/picked" ]]; then echo example; exit 79; fi; touch "$HOME/picked"; cat')
        p=self.backend('r',input='1\n')
        self.assertEqual(p.returncode,79,p.stderr)
        self.assertEqual(self.calls().splitlines(),['remove'])

class RollbackContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec=importlib.util.spec_from_file_location('rollback',ROOT/'rollback_plan.py')
        cls.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.module)

    def test_exact_versions_not_filename_order(self):
        m=self.module
        history=m.events(['[date] [ALPM] upgraded example (1.9-1 -> 1.10-1)'])
        plan=m.make_plan(history,[0],{'example':'1.10-1'},['z-cache','a-cache'],
                         lambda p:('example','1.9-1' if p=='z-cache' else '1.8-1'))
        self.assertEqual(plan['install'],['z-cache'])
        self.assertEqual(plan['remove'],[])
        repeat=m.make_plan(history,[0],{'example':'1.9-1'},[],lambda p:None)
        self.assertEqual(repeat['install'],[])
        self.assertEqual(repeat['remove'],[])

    def test_missing_cache_blocks_entire_mixed_plan(self):
        m=self.module
        history=m.events(['[date] [ALPM] installed newpkg (1-1)',
                          '[date] [ALPM] removed oldpkg (2-1)'])
        with self.assertRaisesRegex(ValueError,'Required cached versions missing'):
            m.make_plan(history,[0,1],{'newpkg':'1-1'},[],lambda p:None)

    def test_skipped_later_events_and_changed_state_are_rejected(self):
        m=self.module
        history=m.events(['[date] [ALPM] upgraded pkg (1 -> 2)',
                          '[date] [ALPM] upgraded pkg (2 -> 3)'])
        with self.assertRaisesRegex(ValueError,'every subsequent'):
            m.desired_states(history,[0],{'pkg':'3'})
        with self.assertRaisesRegex(ValueError,'installed state differs'):
            m.desired_states(history,[0,1],{'pkg':'4'})
        self.assertEqual(m.desired_states(history,[0,1],{'pkg':'3'}),{'pkg':'1'})

    def test_installed_removed_downgraded_and_reinstalled_events(self):
        m=self.module
        history=m.events(['[d] [ALPM] installed a (1)', '[d] [ALPM] removed b (2)',
                          '[d] [ALPM] downgraded c (4 -> 3)', '[d] [ALPM] reinstalled d (5)'])
        self.assertEqual(m.desired_states(history,[0,1,2,3],{'a':'1','c':'3','d':'5'}),
                         {'a':None,'b':'2','c':'4','d':'5'})

class RepositoryContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec=importlib.util.spec_from_file_location('repos',ROOT/'repository_setup.py')
        cls.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(cls.module)

    def test_repository_configuration_preserves_other_sections_and_repeats(self):
        m=self.module
        original='# user comment\n[options]\nSigLevel = Required DatabaseOptional\n[core]\nInclude = /etc/pacman.d/mirrorlist\n'
        for provider in ['chaotic','cachyos']:
            result=m.configure(original,provider,'add')
            self.assertIn('SigLevel = Required DatabaseOptional',result)
            self.assertIn('[core]\nInclude = /etc/pacman.d/mirrorlist',result)
            self.assertEqual(m.configure(result,provider,'add'),result)
            removed=m.configure(result,provider,'remove')
            self.assertNotIn('[chaotic-aur]',removed); self.assertNotIn('[cachyos]',removed)
            self.assertIn('[core]',removed)
            self.assertEqual(m.configure(removed,provider,'remove'),removed)

    def test_comments_are_not_active_repositories(self):
        text='[options]\n# [chaotic-aur]\n[core]\n'
        self.assertIn('\n[chaotic-aur]\n',self.module.configure(text,'chaotic','add'))

    def test_full_fingerprint_parser_ignores_subkeys_and_requires_primary(self):
        value='pub:::::::::\nfpr:::::::::PRIMARY:\nsub:::::::::\nfpr:::::::::SUBKEY:\n'
        self.assertEqual(self.module.primary_fingerprints(value),['PRIMARY'])

    def test_unrelated_concurrent_config_change_is_preserved(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'pacman.conf';p.write_bytes(b'original');st=p.stat();p.write_bytes(b'other writer')
            with self.assertRaisesRegex(RuntimeError,'changed concurrently'):
                self.module.restore_if_unchanged(p,b'candidate',b'original',st)
            self.assertEqual(p.read_bytes(),b'other writer')

    def test_configuration_failure_restores_bytes_and_records_package_boundary(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        m=self.module
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);conf=root/'pacman.conf';initial=b'[options]\n[chaotic-aur]\nInclude = /fake\n[core]\n'
            conf.write_bytes(initial);conf.chmod(0o640)
            with patch.object(m,'run',return_value=SimpleNamespace(stdout='')),patch.object(m.subprocess,'run',return_value=SimpleNamespace(returncode=37)):
                with self.assertRaises(subprocess.CalledProcessError):
                    m.transaction('chaotic','remove',conf,root/'state')
            self.assertEqual(conf.read_bytes(),initial)
            self.assertEqual(conf.stat().st_mode & 0o777,0o640)
            journal=json.loads(next((root/'state').glob('*/journal.json')).read_text())
            self.assertEqual(journal['status'],'FAILED');self.assertTrue(journal['config_restored'])
            self.assertTrue(journal['package_changes_may_remain'])
            self.assertEqual(journal['commands'][0]['exit'],37)

    def test_wrong_key_stops_before_import(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        m=self.module
        with patch.object(m,'run',return_value=SimpleNamespace(stdout='pub:::::::::\nfpr:::::::::WRONG:\n')) as calls:
            with self.assertRaisesRegex(RuntimeError,'fingerprint'):
                m.verify_key(Path('/key'),Path('/private'),m.FINGERPRINTS['chaotic'])
            self.assertEqual(calls.call_count,1)

    def test_rename_followed_by_failure_still_restores_configuration(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        m=self.module
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);conf=root/'pacman.conf';initial=b'[options]\n[chaotic-aur]\nInclude = /fake\n[core]\n';conf.write_bytes(initial)
            real=m.atomic_replace;count=0
            def interrupted(*args):
                nonlocal count
                count+=1;real(*args)
                if count==1:raise OSError('directory fsync failed after rename')
            with patch.object(m,'run',return_value=SimpleNamespace(stdout='')),patch.object(m,'atomic_replace',side_effect=interrupted):
                with self.assertRaises(OSError):m.transaction('chaotic','remove',conf,root/'state')
            self.assertEqual(conf.read_bytes(),initial)
            journal=json.loads(next((root/'state').glob('*/journal.json')).read_text())
            self.assertTrue(journal['config_restored'])

if __name__ == '__main__':
    unittest.main(verbosity=2)
