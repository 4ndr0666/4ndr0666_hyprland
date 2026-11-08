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

if __name__ == '__main__':
    unittest.main(verbosity=2)
