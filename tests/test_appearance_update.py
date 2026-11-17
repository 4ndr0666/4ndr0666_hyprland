"""Appearance ownership, partial failure, preservation and actual kit receiver contracts."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import appearance_profile as policy
import build_appearance_update as builder


class AppearanceReceiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory(prefix='appearance-kit-')
        cls.addClassCleanup(cls.shared.cleanup)
        if os.environ.get('APPEARANCE_ARTIFACT'):
            cls.script = Path(os.environ['APPEARANCE_ARTIFACT'])
        else:
            cls.script = Path(cls.shared.name) / 'update.py'
            cls.ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
            builder.build(cls.ref, cls.script)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="appearance user's ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home user's space"
        self.home.mkdir()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.ns = runpy.run_path(str(self.script), run_name='appearance_fixture')
        self.data = self.ns['PERSONAL']
        self.g = self.ns['appearance_main'].__globals__
        fixtures = ROOT / 'tests/fixtures/personal-paths/appearance-desktop'
        for path in fixtures.rglob('*'):
            if path.is_file() and path.name != 'provenance.json':
                dst = self.home / '.config/hypr' / path.relative_to(fixtures)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(path.read_bytes())
                dst.chmod(0o755 if path.suffix == '.sh' or path.name == 'gtkthemes' else 0o644)
        loader = self.home / '.config/hypr/hyprland.lua'
        loader.write_bytes((ROOT / 'tests/fixtures/workspace-pinning/desktop-current-hyprland.lua').read_bytes())
        shutil.copy2(ROOT / 'config/hypr/UserScripts/4ndr0init.sh', loader.parent / 'UserScripts/4ndr0init.sh')
        self.original_qt = '; personal comment\r\n[Appearance]\r\nstyle=Fusion\r\nicon_theme=Adwaita\r\ncustom_palette=false\r\ncolor_scheme_path=\r\nstandard_dialogs=default\r\n\r\n[Fonts]\r\nfixed="Fira Code,12,-1,5,50,0,0,0,0,0"\r\n\r\n[Privacy]\r\nrecent=private untouched value\r\n'
        for version in (5, 6):
            path = self.home / f'.config/qt{version}ct/qt{version}ct.conf'
            path.parent.mkdir(parents=True)
            path.write_bytes(self.original_qt.encode())
        selection = self.home / '.config/Kvantum/kvantum.kvconfig'
        selection.parent.mkdir(parents=True)
        selection.write_text('[General]\ntheme=Colorful-Dark-Kvantum#\n')
        custom = selection.parent / 'Colorful-Dark-Kvantum#/Colorful-Dark-Kvantum#.kvconfig'
        custom.parent.mkdir()
        custom.write_text('[General]\n# original custom choice\n')
        for name, raw in [('themes/Colorful-Dark/gtk-3.0/gtk.css', '/* theme */'), ('icons/Colorful-Dark-Icons/index.theme', '[Icon Theme]'), ('icons/Bibata-Modern-Ice/cursors/left_ptr', 'cursor fixture')]:
            path = self.home / '.local/share' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(raw)
        separate = self.home / '.config/hyprcat/scripts/gtkthemes'
        separate.parent.mkdir(parents=True)
        separate.write_text('external provider never touched\n')
        self.settings = self.root / 'gsettings.json'
        self.initial_settings = {key: "'Original " + key + "'" for key in policy.GTK_VALUES}
        self.settings.write_text(json.dumps(self.initial_settings))
        self.tool('gsettings', '''#!/usr/bin/env python3
import ast,json,os,sys
from pathlib import Path
p=Path(os.environ['GSETTINGS_STATE']);state=json.loads(p.read_text());action,_,key=sys.argv[1:4]
with open(os.environ['CALL_LOG'],'a') as log:log.write(' '.join(sys.argv[1:])+'\\n')
if action=='writable':print('false' if key==os.environ.get('READONLY_KEY') else 'true')
elif action=='get':
 if key==os.environ.get('GET_FAIL'):sys.exit(29)
 print(state[key])
elif action=='set':
 if key==os.environ.get('SET_FAIL'):sys.exit(23)
 value=sys.argv[4];state[key]=value if value.startswith("'") else repr(value);p.write_text(json.dumps(state))
elif action=='reset':state[key]="'Original "+key+"'";p.write_text(json.dumps(state))
else:sys.exit(2)
''')
        self.tool('dconf', '#!/bin/sh\nexit 1\n')
        self.tool('hyprctl', '#!/bin/sh\nprintf "hyprctl %s\\n" "$*" >> "$CALL_LOG"\nexit 0\n')
        self.tool('pkg-config', '#!/bin/sh\nexit 1\n')
        self.tool('fc-match', '#!/bin/sh\nprintf "Noto Sans\\n"\n')
        self.env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / '.config'), XDG_STATE_HOME=str(self.home / '.local/state'), XDG_DATA_HOME=str(self.home / '.local/share'), XDG_DATA_DIRS=str(self.root / 'no-system-providers'), PATH=str(self.bin) + ':/usr/bin:/bin', GSETTINGS_STATE=str(self.settings), CALL_LOG=str(self.root / 'calls'))
        self.before = self.inventory()

    def tool(self, name, raw):
        path = self.bin / name
        path.write_text(raw)
        path.chmod(0o755)

    def inventory(self):
        # Ignore audit/state output, not user configuration or resources.
        return {str(p.relative_to(self.home)): (p.read_bytes(), p.stat().st_mode & 0o777) for root in [self.home / '.config', self.home / '.local/share'] for p in root.rglob('*') if p.is_file()}

    def invoke(self, *args, host='theworkpc', entry='appearance_main'):
        output, error = io.StringIO(), io.StringIO()
        with mock.patch.object(socket, 'gethostname', return_value=host), mock.patch.object(Path, 'home', return_value=self.home), mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys, 'argv', [str(self.script), *args]), contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
            code = self.ns[entry](self.data)
        return code, output.getvalue(), error.getvalue()

    def report(self, output):
        path = Path(next(line.removeprefix('Return archive: ') for line in output.splitlines() if line.startswith('Return archive: ')))
        with tarfile.open(path) as archive:
            blobs = {m.name: archive.extractfile(m).read() for m in archive if m.isfile()}
        for row in blobs['SHA256SUMS'].decode().splitlines():
            pin, name = row.split('  ', 1)
            self.assertEqual(hashlib.sha256(blobs[name]).hexdigest(), pin)
        return json.loads(blobs['report.json'])

    def test_normal_receiver_preserves_personal_preferences_and_records_real_boundary(self):
        code, out, err = self.invoke()
        self.assertEqual(code, 0, err + out)
        report = self.report(out)
        self.assertEqual(report['gtk']['phase'], 'APPLIED')
        self.assertEqual(report['runtime_status'], 'NATIVE_ACCEPTANCE_INCOMPLETE')
        self.assertTrue(all(row['status'] == 'TOOLCHAIN_UNAVAILABLE' for row in report['qt_probes']))
        self.assertEqual(json.loads(self.settings.read_text()), {k: repr(v) for k, v in policy.GTK_VALUES.items()})
        for v in (5, 6):
            raw = (self.home / f'.config/qt{v}ct/qt{v}ct.conf').read_bytes()
            self.assertIn(b'fixed="Fira Code,12,-1,5,50,0,0,0,0,0"\r\n', raw)
            self.assertIn(b'recent=private untouched value\r\n', raw)
            self.assertIn(b'; personal comment\r\n', raw)
            self.assertTrue(policy.qt_profile_matches(raw.decode(), v))
        before_custom = self.before['.config/Kvantum/Colorful-Dark-Kvantum#/Colorful-Dark-Kvantum#.kvconfig']
        self.assertEqual(self.inventory()['.config/Kvantum/Colorful-Dark-Kvantum#/Colorful-Dark-Kvantum#.kvconfig'], before_custom)
        self.assertEqual(self.inventory()['.config/hyprcat/scripts/gtkthemes'], self.before['.config/hyprcat/scripts/gtkthemes'])
        startup = (self.home / '.config/hypr/configs/Startup_Apps.lua').read_text()
        self.assertIn('appearance_quote(UserScripts .. "/gtkthemes")', startup)
        self.assertIn('nm-applet --indicator', startup)
        self.assertIn('local lock = ', startup)  # manual lock preference retained
        env = (self.home / '.config/hypr/configs/ENVariables.lua').read_text()
        self.assertEqual(env.count('hl.env("QT_QPA_PLATFORMTHEME"'), 1)
        self.assertIn('"qt5ct"', env)
        self.assertIn('Dark/light switching was retired', (self.home / '.config/hypr/scripts/DarkLight.sh').read_text())
        self.assertNotIn('private untouched value', out)
        self.assertTrue(report['file_journal']['rows'])
        calls = (self.root / 'calls').read_text()
        self.assertNotIn('4ndr0init', calls)
        self.assertNotIn('Refresh', calls)

    def test_repeat_has_no_duplicate_file_transaction_and_no_setting_writes(self):
        self.assertEqual(self.invoke()[0], 0)
        after = self.inventory()
        count = len(list((self.home / '.local/state/gup-r7/user-tool-update').glob('user-tools-*')))
        (self.root / 'calls').write_text('')
        code, out, err = self.invoke()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.report(out)['installation']['status'], 'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(), after)
        self.assertEqual(len(list((self.home / '.local/state/gup-r7/user-tool-update').glob('user-tools-*'))), count)
        self.assertNotIn('set org.gnome', (self.root / 'calls').read_text())

    def test_plan_and_wrong_host_do_not_invoke_settings_or_assets(self):
        for args, host, expected in [(('--plan',), 'theworkpc', 0), ((), 'unrelated', 1)]:
            with self.subTest(args=args, host=host):
                code, out, err = self.invoke(*args, host=host)
                self.assertEqual(code, expected, err)
                self.assertEqual(self.inventory(), self.before)
                self.assertFalse((self.root / 'calls').exists())
                self.assertFalse(list((self.home / '.local/state/gup-r7/appearance').glob('review-*')))

    def test_unknown_source_or_personal_qt_choice_preserves_everything(self):
        for which in ['startup', 'qt', 'palette']:
            with self.subTest(which=which):
                path = self.home / ('.config/hypr/configs/Startup_Apps.lua' if which == 'startup' else '.config/qt5ct/qt5ct.conf')
                original = path.read_bytes()
                path.write_bytes(original + b'\n-- unreviewed user code' if which == 'startup' else original.replace(b'Fusion', b'Breeze') if which == 'qt' else original.replace(b'custom_palette=false', b'custom_palette=true'))
                before = self.inventory()
                code, out, err = self.invoke()
                self.assertEqual(code, 1, out)
                self.assertEqual(self.inventory(), before)
                self.assertFalse((self.root / 'calls').exists())
                path.write_bytes(original)

    def test_file_rollback_and_gtk_compensation_restore_exact_originals(self):
        code, out, err = self.invoke()
        self.assertEqual(code, 0, err)
        report = self.report(out)
        transaction = Path(report['installation']['transaction'])
        journal = next((self.home / '.local/state/gup-r7/appearance').glob('review-*/gtk.json'))
        self.assertEqual(self.invoke('--restore-gtk', str(journal))[0], 0)
        self.assertEqual(json.loads(self.settings.read_text()), self.initial_settings)
        self.assertEqual(self.invoke('--rollback', str(transaction / 'journal.json'))[0], 0)
        self.assertEqual(self.inventory(), self.before)

    def test_concurrent_setting_or_file_edits_are_not_overwritten_by_recovery(self):
        code, out, err = self.invoke()
        self.assertEqual(code, 0, err)
        report = self.report(out)
        journal = next((self.home / '.local/state/gup-r7/appearance').glob('review-*/gtk.json'))
        changed = json.loads(self.settings.read_text())
        changed['font-name'] = "'New personal font 11'"
        self.settings.write_text(json.dumps(changed))
        self.assertEqual(self.invoke('--restore-gtk', str(journal))[0], 1)
        self.assertEqual(json.loads(self.settings.read_text()), changed)
        path = self.home / '.config/hypr/UserScripts/gtkthemes'
        path.write_text('new personal GTK helper\n')
        before = self.inventory()
        self.assertEqual(self.invoke('--rollback', str(Path(report['installation']['transaction']) / 'journal.json'))[0], 1)
        self.assertEqual(self.inventory(), before)

    def test_failed_gtk_set_is_not_success_and_compensates_only_changed_settings(self):
        self.env['SET_FAIL'] = 'font-name'
        code, out, err = self.invoke()
        self.assertEqual(code, 3, err)
        report = self.report(out)
        self.assertEqual(report['gtk']['command']['exit'], 23)
        self.assertEqual(report['gtk']['phase'], 'PARTIAL_OR_FAILED')
        self.assertEqual(report['gtk']['recovery_record']['recovery'], 'RESTORED')
        self.assertEqual(json.loads(self.settings.read_text()), self.initial_settings)
        self.assertNotEqual(self.inventory(), self.before)  # files installed; truthful separate scope

    def test_readonly_preflight_changes_no_gtk_preference(self):
        self.env['READONLY_KEY'] = 'font-name'
        code, out, err = self.invoke()
        self.assertEqual(code, 3, err)
        self.assertEqual(json.loads(self.settings.read_text()), self.initial_settings)
        self.assertNotIn('set org.gnome', (self.root / 'calls').read_text())
        self.assertEqual(self.report(out)['gtk']['command']['exit'], 1)

    def test_file_phase_failure_recovers_before_any_gtk_write(self):
        original = self.g['atomic_file']
        count = 0
        def fail(*args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError('injected second publication failure')
            return original(*args, **kwargs)
        with mock.patch.dict(self.g, {'atomic_file': fail}):
            code, out, err = self.invoke()
        self.assertEqual(code, 1, err + out)
        self.assertEqual(self.report(out)['installation']['status'], 'RESTORED')
        self.assertEqual(self.inventory(), self.before)
        self.assertFalse((self.root / 'calls').exists())

    def test_outer_lock_and_unreviewed_config_root_stop_before_effects(self):
        import fcntl
        state = self.home / '.local/state/gup-r7/appearance'
        state.mkdir(parents=True)
        with (state / 'lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, out, err = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn('owns the lock', err)
        self.env['XDG_CONFIG_HOME'] = str(self.home / 'other-config')
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.inventory(), self.before)
        self.assertFalse((self.root / 'calls').exists())

    def test_existing_custom_svg_is_preserved_and_helper_executes_verified_copy(self):
        path = self.home / '.config/Kvantum/Colorful-Dark-Kvantum#/Colorful-Dark-Kvantum#.svg'
        path.write_text('<svg><!-- personal resource --></svg>')
        original = self.g['apply_gtk']
        def checked(helper, journal):
            self.assertNotEqual(helper, self.home / '.config/hypr/UserScripts/gtkthemes')
            self.assertEqual(helper.read_bytes(), (self.home / '.config/hypr/UserScripts/gtkthemes').read_bytes())
            return original(helper, journal)
        with mock.patch.dict(self.g, {'apply_gtk': checked}):
            code, out, err = self.invoke()
        self.assertEqual(code, 0, err)
        self.assertEqual(path.read_text(), '<svg><!-- personal resource --></svg>')
        report = self.report(out)
        self.assertIn('installed_helper_sha256', report['gtk'])
        self.assertEqual(len(report['gtk_runtime_probes']), 2)
        self.assertIn('gtk_ini', report['other_appearance_providers'])

    def test_unset_gtk_overrides_use_reset_and_retained_script_survives_temp_cleanup(self):
        self.tool('dconf', '#!/bin/sh\nexit 0\n')
        code, out, err = self.invoke()
        self.assertEqual(code, 0, err)
        report = self.report(out)
        import shlex
        recovery = shlex.split(report['gtk_recovery_command'])
        self.assertTrue(Path(recovery[1]).is_file())
        self.assertEqual(Path(recovery[1]).read_bytes(), self.script.read_bytes())
        self.assertNotEqual(recovery[1], str(self.script))
        journal = Path(recovery[-1])
        self.assertTrue(all(row['is_unset'] for row in json.loads(journal.read_text())['user_overrides'].values()))
        self.assertEqual(self.invoke('--restore-gtk', str(journal))[0], 0)
        calls = (self.root / 'calls').read_text()
        self.assertEqual(calls.count('reset org.gnome.desktop.interface '), 4)
        self.assertEqual(json.loads(self.settings.read_text()), self.initial_settings)

    def test_qt_followup_changes_one_font_field_without_gtk_write_or_reload(self):
        self.assertEqual(self.invoke()[0], 0)
        path = self.home / '.config/qt6ct/qt6ct.conf'
        path.write_bytes(path.read_bytes().replace(b'Noto Sans,9,-1,5,50,', b'Noto Sans,9,-1,5,400,'))
        before = self.inventory()
        settings_before = self.settings.read_bytes()
        (self.root / 'calls').write_text('')
        code, out, err = self.invoke(entry='qt_followup_main')
        self.assertEqual(code, 0, err + out)
        report = self.report(out)
        after = self.inventory()
        self.assertEqual({name for name in before if before[name] != after[name]}, {'.config/qt6ct/qt6ct.conf'})
        self.assertEqual(path.read_bytes(), before['.config/qt6ct/qt6ct.conf'][0].replace(b'Noto Sans,9,-1,5,400,', b'Noto Sans,9,-1,5,50,'))
        self.assertEqual(len(report['file_journal']['rows']), 1)
        self.assertEqual(self.settings.read_bytes(), settings_before)
        calls = (self.root / 'calls').read_text()
        self.assertNotIn('set org.gnome', calls)
        self.assertNotIn('hyprctl reload', calls)
        self.assertEqual(self.invoke(entry='qt_followup_main')[0], 0)
        self.assertEqual(self.inventory(), after)
        journal = Path(report['installation']['transaction']) / 'journal.json'
        self.assertEqual(self.invoke('--rollback', str(journal), entry='qt_followup_main')[0], 0)
        self.assertEqual(self.inventory(), before)

    def test_qt_followup_preserves_new_personal_choice_and_plan_is_readonly(self):
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.invoke('--plan', entry='qt_followup_main')[0], 0)
        path = self.home / '.config/qt6ct/qt6ct.conf'
        path.write_bytes(path.read_bytes().replace(b'Noto Sans,9,', b'Noto Sans,11,'))
        before = self.inventory()
        code, out, err = self.invoke(entry='qt_followup_main')
        self.assertEqual(code, 1, out)
        self.assertEqual(self.inventory(), before)

    def test_qt_probe_oracle_requires_unwrapped_engine_and_normal_weight(self):
        check = self.ns['qt_probe_matches']
        for version, normal in [(5, 50), (6, 400)]:
            good = {'style': 'qt5ct-style' if version == 5 else 'qt6ct-style',
                    'style_chain_complete': True, 'effective_style': 'kvantum',
                    'qt_version': str(version) + '.0.0', 'icon_theme': 'Colorful-Dark-Icons',
                    'folder_icon_resolves': True, 'requested_font': 'Noto Sans', 'resolved_font': 'Noto Sans',
                    'point_size': 9, 'font_weight': normal, 'resolved_font_weight': normal, 'render_saved': True}
            self.assertTrue(check(good, version))
            for changes in [{'effective_style': 'fusion'}, {'style_chain_complete': False},
                            {'font_weight': 900}, {'resolved_font_weight': 900}, {'render_saved': False}]:
                self.assertFalse(check({**good, **changes}, version))
        self.assertFalse(check(None, 6))

    def test_qt_probe_timeout_remains_typed_and_other_generation_is_attempted(self):
        out = self.root / 'probe-timeouts'
        out.mkdir()
        calls = []
        def timeout(argv, **kwargs):
            calls.append(argv)
            raise subprocess.TimeoutExpired(argv, 20)
        with mock.patch.dict(self.g, {'bounded_probe': lambda *a, **k: {'exit': 0, 'stdout': '', 'stderr': ''}}), mock.patch('shutil.which', return_value='/stub/tool'), mock.patch('subprocess.run', side_effect=timeout):
            rows = self.ns['qt_runtime_probes'](self.data['metadata'], self.home, out)
        self.assertEqual(len(calls), 2)
        self.assertEqual([row['status'] for row in rows], ['RUN_TIMED_OUT', 'RUN_TIMED_OUT'])
        self.assertTrue(all(row['run']['timed_out'] and row['run']['exit'] is None for row in rows))

    def test_actual_lua_startup_resolves_local_quoted_helper_and_keeps_apps(self):
        self.assertEqual(self.invoke('--plan')[0], 0)
        raw = builder.startup((ROOT / 'tests/fixtures/personal-paths/appearance-desktop/configs/Startup_Apps.lua').read_bytes()).decode()
        lua = "hl={}; calls={}; function hl.on(name,fn) fn() end; function hl.exec_cmd(cmd) table.insert(calls,cmd) end;\n" + raw.replace('return true', 'for _,cmd in ipairs(calls) do print(cmd) end')
        source = self.root / 'startup-test.lua'
        source.write_text(lua)
        interpreter = next((shutil.which(name) for name in ['lua', 'lua5.4', 'texlua'] if shutil.which(name)), None)
        self.assertIsNotNone(interpreter, 'A real Lua interpreter is required')
        result = subprocess.run([interpreter, str(source)], text=True, capture_output=True, env=self.env, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        import shlex
        calls = result.stdout.splitlines()
        command = next(c for c in calls if '/gtkthemes' in c)
        self.assertEqual(shlex.split(command), [str(self.home / '.config/hypr/UserScripts/gtkthemes')])
        self.assertTrue(any('nm-applet' in c for c in calls))
        self.assertFalse(any('LockScreen.sh' in c for c in calls))

    def test_asset_download_pin_and_traversal_guards_and_existing_tree_preservation(self):
        # Direct runtime adapter test; no network or live desktop state.
        for case in ['valid', 'wrong-pin', 'traversal', 'symlink']:
            with self.subTest(case=case):
                temp = self.root / case
                temp.mkdir()
                evidence = temp / 'evidence'
                evidence.mkdir()
                data = io.BytesIO()
                with tarfile.open(fileobj=data, mode='w:gz') as tar:
                    root = 'Colorful-Plasma-Themes-' + self.g['THEME_REV'] + '/'
                    for name in ['Colorful GTK Themes/gtk-3.0/gtk.css', 'Colorful Icons Themes/Colorful-Dark-Icons/index.theme']:
                        member = tarfile.TarInfo(root + name)
                        member.size = 1
                        tar.addfile(member, io.BytesIO(b'x'))
                    if case in {'traversal', 'symlink'}:
                        member = tarfile.TarInfo(root + 'Colorful GTK Themes/' + ('../escape' if case == 'traversal' else 'link'))
                        if case == 'symlink':
                            member.type = tarfile.SYMTYPE
                            member.linkname = '/tmp/outside'
                        tar.addfile(member)
                raw = data.getvalue()
                with mock.patch.dict(os.environ, {'XDG_DATA_HOME': str(temp / '.local/share'), 'XDG_DATA_DIRS': str(temp / 'none')}, clear=True), mock.patch.dict(self.g, {'THEME_SHA': 'bad' if case == 'wrong-pin' else hashlib.sha256(raw).hexdigest()}), mock.patch('urllib.request.urlopen', return_value=io.BytesIO(raw)):
                    if case == 'valid':
                        result = self.g['ensure_theme_assets'](temp, evidence)
                        self.assertEqual(len(result['added']), 2)
                        self.assertTrue((temp / '.local/share/themes/Colorful-Dark/gtk-3.0/gtk.css').is_file())
                    else:
                        with self.assertRaises(ValueError):
                            self.g['ensure_theme_assets'](temp, evidence)
                        self.assertFalse((temp / '.local/share/themes/Colorful-Dark').exists())
        stage = self.root / 'stage'
        stage.mkdir()
        target = self.root / 'existing'
        target.mkdir()
        with self.assertRaises(OSError):
            self.g['publish_directory'](stage, target)
        self.assertTrue(stage.is_dir())
        self.assertTrue(target.is_dir())


class PolicyTests(unittest.TestCase):
    def test_minimal_observed_fields_add_missing_fonts_and_idempotence(self):
        for version in (5, 6):
            raw = '[Appearance]\nstyle=Fusion\nicon_theme=Adwaita\ncustom_palette=false'
            after = policy.edit_qt_preferences(raw, version)
            self.assertTrue(policy.qt_profile_matches(after, version))
            self.assertEqual(policy.edit_qt_preferences(after, version), after)

    def test_invalid_duplicate_and_enabled_custom_palette_are_preserved(self):
        for raw in ['[Appearance]\nstyle=Fusion\nstyle=Fusion\n', '[Appearance]\nstyle=Breeze', '[Appearance]\ncustom_palette=true']:
            with self.assertRaises((ValueError, policy.configparser.Error)):
                policy.edit_qt_preferences(raw, 5)

    def test_firstboot_marks_only_success_and_never_overwrites_custom_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            gtk = home / '.config/hypr/UserScripts/gtkthemes'
            gtk.parent.mkdir(parents=True)
            bin_dir = home / 'bin'
            bin_dir.mkdir()
            for name in ['sleep', 'gsettings', 'kvantummanager']:
                path = bin_dir / name
                path.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$HOME/calls"\n')
                path.chmod(0o755)
            selection = home / '.config/Kvantum/kvantum.kvconfig'
            selection.parent.mkdir(parents=True)
            selection.write_text('[General]\ntheme=PersonalCustom#\n')
            custom = selection.parent / 'Colorful-Dark-Kvantum#/Colorful-Dark-Kvantum#.kvconfig'
            custom.parent.mkdir()
            custom.write_text('custom')
            env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'), PATH=str(bin_dir) + ':/usr/bin:/bin')
            marker = home / '.config/hypr/.initial_startup_done'
            for exit_code in (19, 0):
                gtk.write_text('#!/bin/sh\nexit ' + str(exit_code) + '\n')
                gtk.chmod(0o755)
                result = subprocess.run(['bash', str(ROOT / 'config/hypr/initial-boot.sh')], env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, exit_code, result.stderr)
                self.assertEqual(marker.exists(), exit_code == 0)
            self.assertNotIn('kvantummanager', (home / 'calls').read_text())
            self.assertIn('theme=PersonalCustom#', selection.read_text())


class WallpaperConsumers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='appearance-consumers-')
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.bin = self.home / 'bin'
        self.bin.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), PATH=str(self.bin) + ':/usr/bin:/bin')
        for name, text in {
            'wallust': '#!/bin/sh\nprintf "wallust %s\\n" "$*" >> "$HOME/calls"\nif [ "$*" = "theme list" ]; then [ -z "$LIST_FAIL" ] || exit 7; printf "Themes\\n- aurora\\n"; else [ -z "$GENERATE_FAIL" ] || exit 8; fi\n',
            'rofi': '#!/bin/sh\nprintf "rofi\\n" >> "$HOME/calls"\n[ -z "$CANCEL" ] || exit 1\nprintf "aurora\\n"\n',
            'notify-send': '#!/bin/sh\nprintf "notify %s\\n" "$*" >> "$HOME/calls"\n[ -z "$NOTIFY_FAIL" ] || exit 9\n',
            'hyprctl': '#!/bin/sh\nprintf "hyprctl %s\\n" "$*" >> "$HOME/calls"\n',
            'waybar-msg': '#!/bin/sh\nprintf "waybar-msg %s\\n" "$*" >> "$HOME/calls"\n[ -z "$CONSUMER_FAIL" ] || exit 10\n',
            'pkill': '#!/bin/sh\nprintf "pkill %s\\n" "$*" >> "$HOME/calls"\nexit 1\n',
        }.items():
            path = self.bin / name
            path.write_text(text)
            path.chmod(0o755)
        for name, raw in [('.config/waybar/wallust/colors-waybar.css', ''.join('@define-color color%d #123456;\n' % i for i in range(16))),
                          ('.config/rofi/wallust/colors-rofi.rasi', ''.join('color%d: #123456;\n' % i for i in range(16)) + 'selected-normal-background: #000000;\nselected-normal-foreground: #ffffff;\n'),
                          ('.config/kitty/kitty-themes/01-Wallust.conf', 'foreground #eeeeee\n'),
                          ('.config/hypr/wallust/wallust-hyprland.conf', '$color0 = rgb(123456)\n'),
                          ('.config/ghostty/wallust.conf', 'palette = 0:#123456\n')]:
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(raw)
        (self.home / 'wallpaper').write_text('image fixture')

    def run_helper(self, name, *args):
        result = subprocess.run(['bash', str(ROOT / 'config/hypr/scripts' / name), *args], env=self.env, capture_output=True, text=True, timeout=10)
        calls = (self.home / 'calls').read_text() if (self.home / 'calls').exists() else ''
        return result, calls

    def test_theme_generation_failure_is_not_success_or_consumer_reload(self):
        self.env['GENERATE_FAIL'] = '1'
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Global theme changed', calls)
        self.assertNotIn('hyprctl', calls)
        self.assertNotIn('pkill', calls)

    def test_theme_list_failure_and_cancellation_are_distinct(self):
        self.env['LIST_FAIL'] = '1'
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertEqual(result.returncode, 7)
        self.assertNotIn('rofi', calls)
        self.env.pop('LIST_FAIL')
        self.env['CANCEL'] = '1'
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertEqual(result.returncode, 0)
        self.assertNotIn('wallust theme --', calls)
        self.assertNotIn('hyprctl', calls)

    def test_missing_target_and_consumer_failure_do_not_emit_success(self):
        target = self.home / '.config/kitty/kitty-themes/01-Wallust.conf'
        before = target.read_bytes()
        target.unlink()
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Global theme changed', calls)
        target.write_bytes(before)
        self.env['CONSUMER_FAIL'] = '1'
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertEqual(result.returncode, 10)
        self.assertNotIn('Global theme changed', calls)

    def test_optional_notification_failure_retains_generated_and_reloaded_success(self):
        self.env['NOTIFY_FAIL'] = '1'
        result, calls = self.run_helper('ThemeChanger.sh')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(calls.index('hyprctl reload'), calls.index('Global theme changed'))
        self.assertIn('palette = 0=#123456', (self.home / '.config/ghostty/wallust.conf').read_text())
        signals = [line for line in calls.splitlines() if line.startswith('pkill')]
        self.assertTrue(signals)
        self.assertTrue(all('-x -u ' + str(os.getuid()) in row for row in signals))
        self.assertIn('notification delivery failed', result.stderr)

    def test_wallpaper_keeps_ghostty_normalization_and_scoped_reload(self):
        result, calls = self.run_helper('WallustAwww.sh', str(self.home / 'wallpaper'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('palette = 0=#123456', (self.home / '.config/ghostty/wallust.conf').read_text())
        self.assertIn('pkill -SIGUSR2 -x -u ' + str(os.getuid()) + ' -- ghostty', calls)
        self.assertIn('waybar-msg cmd reload', calls)

    def test_wallpaper_generator_failure_and_invalid_palette_skip_all_reload(self):
        self.env['GENERATE_FAIL'] = '1'
        result, calls = self.run_helper('WallustAwww.sh', str(self.home / 'wallpaper'))
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('pkill', calls)
        self.assertNotIn('waybar-msg', calls)
        self.env.pop('GENERATE_FAIL')
        (self.home / '.config/waybar/wallust/colors-waybar.css').write_text('invalid palette')
        result, calls = self.run_helper('WallustAwww.sh', str(self.home / 'wallpaper'))
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('pkill', calls)
        self.assertNotIn('waybar-msg', calls)

if __name__ == '__main__':
    unittest.main(verbosity=2)
