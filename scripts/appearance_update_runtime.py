"""Bounded appearance activation. Files, GSettings and added assets have distinct journals."""
import urllib.request
import ctypes
import time

THEME_REV = '67fe0058dc44c3b86898fee1c930d718fcc834dc'
THEME_SHA = '2fff0489d098848006858be0642c540e9c6a4bafdae558296c5ebe6a3eaf901d'
THEME_URL = 'https://codeload.github.com/L4ki/Colorful-Plasma-Themes/tar.gz/' + THEME_REV


def appearance_config(data, config, home):
    # The literal source repairs are selected first. Unknown personal edits stop
    # the entire file phase, not just the offending row.
    config_home = Path(os.environ.get('XDG_CONFIG_HOME', str(home / '.config')))
    if config_home != home / '.config':
        raise ValueError('Unreviewed XDG_CONFIG_HOME; preserved before activation')
    selected = select_personal_config(data, config, home, identity, parents)
    if selected.get('deferred_repairs'):
        raise ValueError('Appearance startup owner is unreviewed; preserved for review')
    payload = json.loads(base64.b64decode(selected['payload']))
    for version in (5, 6):
        name = f'.config/qt{version}ct/qt{version}ct.conf'
        path = home / name
        parents(home, path)
        before = identity(path)
        if before['kind'] != 'file':
            raise ValueError('Qt config must be an existing regular file; preserved: ' + str(path))
        raw = read_bounded_config(path)
        if digest(raw) != before['sha256']:
            raise ValueError('Qt configuration changed during selection; preserved')
        after = edit_qt_preferences(raw.decode(), version).encode()
        payload[name] = {'data': base64.b64encode(after).decode(), 'sha256': digest(after),
                         'before': before, 'mode': before['mode']}
    # Preserve the user's chosen theme and any existing custom resource. A
    # missing SVG is supplied next to the custom # config, where Kvantum loads it.
    selection = home / '.config/Kvantum/kvantum.kvconfig'
    parents(home, selection)
    raw = read_bounded_config(selection)
    if ini_preferences(raw.decode()).get('General', 'theme', fallback='') != KVANTUM_THEME:
        raise ValueError('Unreviewed Kvantum selection; preserved: ' + str(selection))
    selected['anchors']['.config/Kvantum/kvantum.kvconfig'] = {'kind': 'file', 'sha256': digest(raw)}
    for name, encoded in data['kvantum_assets'].items():
        relative = '.config/Kvantum/' + KVANTUM_THEME + '/' + name
        path = home / relative
        parents(home, path)
        before = identity(path)
        if before['kind'] == 'file':
            selected['anchors'][relative] = before
            continue
        if before['kind'] != 'absent':
            raise ValueError('Custom Kvantum resource is not a regular file; preserved: ' + str(path))
        raw = base64.b64decode(encoded, validate=True)
        payload[relative] = {'data': encoded, 'sha256': digest(raw), 'before': before, 'mode': 0o644}
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    selected.update(payload=base64.b64encode(raw).decode(), payload_sha256=digest(raw))
    return selected


def theme_providers(home):
    data_home = Path(os.environ.get('XDG_DATA_HOME', str(home / '.local/share')))
    data_dirs = [Path(p) for p in os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share').split(':') if p]
    roots = {'gtk': [home / '.themes', data_home / 'themes'] + [p / 'themes' for p in data_dirs],
             'icons': [home / '.icons', data_home / 'icons'] + [p / 'icons' for p in data_dirs]}
    return {'gtk': [str(p / GTK_VALUES['gtk-theme']) for p in roots['gtk'] if (p / GTK_VALUES['gtk-theme'] / 'gtk-3.0/gtk.css').is_file()],
            'icons': [str(p / GTK_VALUES['icon-theme']) for p in roots['icons'] if (p / GTK_VALUES['icon-theme'] / 'index.theme').is_file()],
            'cursor': [str(p / GTK_VALUES['cursor-theme']) for p in roots['icons'] if (p / GTK_VALUES['cursor-theme'] / 'cursors/left_ptr').is_file()]}


def publish_directory(stage, target):
    # Linux renameat2(RENAME_NOREPLACE) closes the empty-directory race too.
    libc = ctypes.CDLL(None, use_errno=True)
    operation = getattr(libc, 'renameat2', None)
    if operation is None:
        raise ValueError('Atomic no-replace directory publication is unavailable; stage retained')
    operation.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if operation(-100, os.fsencode(stage), -100, os.fsencode(target), 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def ensure_theme_assets(home, evidence):
    """Add absent official directories; never merge or overwrite a user's tree."""
    providers = theme_providers(home)
    needed = [kind for kind in ('gtk', 'icons') if not providers[kind]]
    record = {'before': providers, 'added': [], 'source_url': THEME_URL,
              'sha256': THEME_SHA, 'rollback_scope': 'Added theme directories are retained; file/GTK recovery does not remove them.'}
    save(evidence / 'assets.json', record)
    if not needed:
        record['status'] = 'EXISTING_PROVIDERS_PRESERVED'
        save(evidence / 'assets.json', record)
        return record
    data_home = Path(os.environ.get('XDG_DATA_HOME', str(home / '.local/share')))
    if not data_home.is_absolute() or not data_home.is_relative_to(home):
        raise ValueError('Missing theme assets require a user-owned data directory under HOME; existing paths preserved')
    target_names = {'gtk': (data_home / 'themes/Colorful-Dark', 'Colorful GTK Themes'),
                    'icons': (data_home / 'icons/Colorful-Dark-Icons', 'Colorful Icons Themes/Colorful-Dark-Icons')}
    for kind in needed:
        target = home / target_names[kind][0]
        parents(home, target)
        if target.exists() or target.is_symlink():
            raise ValueError('Existing incomplete theme directory preserved: ' + str(target))
    archive = evidence / 'official-themes.tar.gz'
    # Explicit bounded HTTPS download, SHA checked before parsing any members.
    with urllib.request.urlopen(THEME_URL, timeout=30) as response, archive.open('xb') as output:
        size = 0
        deadline = time.monotonic() + 120
        while True:
            if time.monotonic() > deadline:
                raise ValueError('Theme download exceeded the 120-second bound')
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > 64 * 1024 * 1024:
                raise ValueError('Theme download exceeds 64MiB')
            output.write(chunk)
    if digest(archive.read_bytes()) != THEME_SHA:
        raise ValueError('Official theme archive SHA256 mismatch; not extracted')
    root = 'Colorful-Plasma-Themes-' + THEME_REV + '/'
    with tarfile.open(archive) as source:
        members = source.getmembers()
        if len(members) > 40000:
            raise ValueError('Theme archive has too many members')
        for kind in needed:
            target = home / target_names[kind][0]
            prefix = root + target_names[kind][1] + '/'
            selected = [m for m in members if m.name.startswith(prefix)]
            if not selected or sum(m.size for m in selected) > 256 * 1024 * 1024:
                raise ValueError('Missing/oversized theme subtree')
            names = set()
            for member in selected:
                relative = member.name[len(prefix):].rstrip('/')
                if not relative:  # subtree directory itself
                    continue
                if relative in names or Path(relative).is_absolute() or any(p in {'', '.', '..'} for p in relative.split('/')):
                    raise ValueError('Unsafe/duplicate theme member')
                names.add(relative)
                if not (member.isdir() or member.isfile()) or member.size > 8 * 1024 * 1024:
                    raise ValueError('Linked/special/oversized theme asset refused')
            # All names/types are checked before the first extraction write.
            target.parent.mkdir(parents=True, exist_ok=True)
            parents(home, target)
            stage = Path(tempfile.mkdtemp(prefix='.appearance-assets-', dir=target.parent))
            record['staged_directory'] = str(stage)
            save(evidence / 'assets.json', record)
            manifest = {}
            for member in selected:
                relative = member.name[len(prefix):].rstrip('/')
                if not relative:
                    continue
                path = stage / relative
                if member.isdir():
                    path.mkdir(parents=True, exist_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    raw = source.extractfile(member).read()
                    path.write_bytes(raw)
                    path.chmod(0o644)
                    manifest[relative] = digest(raw)
            sentinel = stage / ('gtk-3.0/gtk.css' if kind == 'gtk' else 'index.theme')
            if not sentinel.is_file():
                raise ValueError('Staged theme lacks its entrypoint')
            # Refuse an externally created destination, including an empty dir.
            if target.exists() or target.is_symlink():
                raise ValueError('Theme destination changed; staged assets retained')
            # A cooperative appearance lock serializes this updater. os.rename
            # is atomic for the directory publication; external writers are a limit.
            record['publication_intent'] = str(target)
            save(evidence / 'assets.json', record)
            publish_directory(stage, target)
            record['added'].append({'path': str(target), 'files': manifest})
            record.pop('publication_intent', None)
            record.pop('staged_directory', None)
            save(evidence / 'assets.json', record)
    record.update(after=theme_providers(home), status='MISSING_OFFICIAL_ASSETS_ADDED')
    save(evidence / 'assets.json', record)
    return record


def gtk_snapshot():
    snapshot = {}
    for key in GTK_VALUES:
        row = bounded_probe(['gsettings', 'get', GTK_SCHEMA, key])
        if row.get('exit') != 0 or row.get('timed_out'):
            raise ValueError('Cannot read GTK preference ' + key + ': ' + str(row))
        snapshot[key] = row['stdout'].strip()
    return snapshot


def restore_gtk(path):
    row = json.loads(read_bounded_config(path))
    if row['uid'] != os.getuid() or row['host'] != socket.gethostname():
        raise ValueError('GTK journal belongs to another user/host')
    now = gtk_snapshot()
    if set(row['before']) != set(GTK_VALUES):
        raise ValueError('Preference journal keys differ from the declared scope')
    allowed = {key: "'" + value + "'" for key, value in GTK_VALUES.items()}
    if any(now[key] not in {row['before'][key], allowed[key]} for key in GTK_VALUES):
        raise ValueError('GTK preferences changed since update; all current values preserved')
    results = []
    for key, value in row['before'].items():
        if now[key] == value:
            continue
        # Recheck the whole preference set at each mutation boundary.
        observed = gtk_snapshot()
        if observed != now:
            raise ValueError('GTK preferences raced recovery; remaining values preserved')
        argv = ['gsettings', 'reset', GTK_SCHEMA, key] if row.get('user_overrides', {}).get(key, {}).get('is_unset') else ['gsettings', 'set', GTK_SCHEMA, key, value]
        result = bounded_probe(argv)
        results.append(result)
        if result.get('exit') != 0 or result.get('timed_out'):
            row.update(recovery='PARTIAL', recovery_commands=results)
            save(path, row)
            raise ValueError('GTK recovery failed; inspect retained preference journal')
        now = gtk_snapshot()
        if now[key] != value:
            row.update(recovery='PARTIAL_DEFAULT_CHANGED', recovery_commands=results)
            save(path, row)
            raise ValueError('GTK recovery resolved to a changed default; inspect journal')
    row.update(recovery='RESTORED', recovery_commands=results)
    save(path, row)
    return row


def apply_gtk(helper, journal):
    before = gtk_snapshot()
    overrides = {}
    for key in GTK_VALUES:
        observed = bounded_probe(['dconf', 'read', '/org/gnome/desktop/interface/' + key])
        overrides[key] = {'command': observed}
        if observed.get('exit') == 0 and not observed.get('timed_out'):
            overrides[key]['is_unset'] = not observed.get('stdout', '').strip()
    record = {'host': socket.gethostname(), 'uid': os.getuid(), 'before': before, 'user_overrides': overrides,
              'phase': 'APPLYING', 'scope': 'Four org.gnome.desktop.interface preference values; preserve unset overrides when dconf read succeeds, otherwise restore effective values only. Separate from file/asset rollback.'}
    save(journal, record)
    record['command'] = bounded_probe(['bash', str(helper)])
    record['after'] = gtk_snapshot()
    record['phase'] = 'APPLIED' if record['command'].get('exit') == 0 and not record['command'].get('timed_out') and record['after'] == {key: "'" + value + "'" for key, value in GTK_VALUES.items()} else 'PARTIAL_OR_FAILED'
    save(journal, record)
    if record['phase'] != 'APPLIED':
        # A failed helper must not convert a partial setting into success. Restore
        # only the values still attributable to this attempt; never blind reset.
        try:
            restore_gtk(journal)
        except (OSError, ValueError) as error:
            record['compensation_error'] = str(error)
        record['recovery_record'] = json.loads(journal.read_text())
    return record


def qt_probe_matches(actual, version):
    # Proxy style names are not the underlying engine. Require an inspected,
    # complete chain and actual normal requested/resolved font weights too.
    if not isinstance(actual, dict) or version not in (5, 6):
        return False
    if not isinstance(actual.get('effective_style'), str):
        return False
    normal_weight = 50 if version == 5 else 400
    return (actual.get('style_chain_complete') is True
            and actual.get('effective_style', '').lower() == 'kvantum'
            and str(actual.get('qt_version', '')).split('.')[0] == str(version)
            and actual.get('icon_theme') == GTK_VALUES['icon-theme']
            and actual.get('folder_icon_resolves') is True
            and actual.get('requested_font') == 'Noto Sans'
            and actual.get('resolved_font') == 'Noto Sans'
            and actual.get('point_size') == 9
            and actual.get('font_weight') == normal_weight
            and actual.get('resolved_font_weight') == normal_weight
            and actual.get('render_saved') is True)


def qt_runtime_probes(data, home, out):
    rows = []
    source = out / 'qt_probe.cpp'
    source.write_bytes(base64.b64decode(data['qt_probe_source'], validate=True))
    for version in (5, 6):
        row = {'generation': version, 'status': 'TOOLCHAIN_UNAVAILABLE'}
        if not (shutil.which('c++') and shutil.which('pkg-config')):
            rows.append(row)
            continue
        flags = bounded_probe(['pkg-config', '--cflags', '--libs', f'Qt{version}Widgets'])
        row['flags'] = flags
        if flags.get('exit') != 0 or flags.get('timed_out'):
            rows.append(row)
            continue
        executable = out / f'qt{version}-probe'
        row['compile'] = bounded_probe(['c++', '-std=c++17', '-fPIC', str(source), '-o', str(executable), *shlex.split(flags['stdout'])], timeout=60)
        if row['compile'].get('exit') != 0 or row['compile'].get('timed_out'):
            row['status'] = 'BUILD_FAILED'
            rows.append(row)
            continue
        # Offscreen selects no compositor/window surface. Probe the real user
        # configs read-only; ct plugins read them at construction, no GUI editor.
        env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='qt5ct')
        env.pop('QT_STYLE_OVERRIDE', None)
        argv = [str(executable), str(out / f'qt{version}.png')]
        try:
            child = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as error:
            row['run'] = {'argv': argv, 'error': str(error), 'exit': None,
                          'timed_out': isinstance(error, subprocess.TimeoutExpired)}
            row['status'] = 'RUN_TIMED_OUT' if isinstance(error, subprocess.TimeoutExpired) else 'RUN_FAILED'
            rows.append(row)
            continue
        row['run'] = {'argv': [str(executable), str(out / f'qt{version}.png')], 'exit': child.returncode, 'stdout': child.stdout, 'stderr': child.stderr,
                      'environment_overrides': {'QT_QPA_PLATFORM': 'offscreen', 'QT_QPA_PLATFORMTHEME': 'qt5ct', 'QT_STYLE_OVERRIDE': None}}
        try:
            actual = json.loads(child.stdout)
            row['observed'] = actual
            passed = child.returncode == 0 and qt_probe_matches(actual, version)
            row['status'] = 'OFFSCREEN_VERIFIED_VISUAL_PENDING' if passed else 'PREFERENCE_OR_PROVIDER_MISMATCH'
        except (ValueError, KeyError, TypeError) as error:
            row.update(status='INVALID_PROBE_RESULT', error=str(error))
        rows.append(row)
    return rows


def gtk_runtime_probes():
    # Connect to the existing display to read actual Gtk.Settings. Create no
    # windows, run no event loop, install no introspection/Python packages.
    rows = []
    for version in (3, 4):
        source = """import gi,json
import sys
gi.require_version('Gtk', sys.argv[1] + '.0')
from gi.repository import Gtk
version = int(sys.argv[1])
result = Gtk.init_check([]) if version == 3 else Gtk.init_check()
ready = result[0] if isinstance(result,tuple) else result
if not ready: raise RuntimeError('GTK cannot connect to the calling graphical session')
settings = Gtk.Settings.get_default()
if settings is None: raise RuntimeError('No default Gtk.Settings')
values = {}
for key in ['gtk-theme-name','gtk-icon-theme-name','gtk-font-name','gtk-cursor-theme-name','gtk-cursor-theme-size','gtk-application-prefer-dark-theme']:
    try: values[key] = settings.get_property(key)
    except (TypeError,AttributeError) as error: values[key] = {'unsupported': str(error)}
print(json.dumps({'generation': version, 'values': values}))
"""
        row = bounded_probe([sys.executable, '-c', source, str(version)])
        row['generation'] = version
        row['status'] = 'PROVIDER_OR_SESSION_UNAVAILABLE'
        if row.get('exit') == 0 and not row.get('timed_out'):
            try:
                actual = json.loads(row['stdout'])
                row['observed'] = actual
                keys = {'gtk-theme-name': 'gtk-theme', 'gtk-icon-theme-name': 'icon-theme',
                        'gtk-font-name': 'font-name', 'gtk-cursor-theme-name': 'cursor-theme'}
                row['status'] = 'SETTINGS_VERIFIED_VISUAL_PENDING' if all(actual['values'].get(k) == GTK_VALUES[v] for k, v in keys.items()) else 'ACTIVE_SETTINGS_MISMATCH'
            except (ValueError, KeyError, TypeError) as error:
                row.update(status='INVALID_PROBE_RESULT', error=str(error))
        rows.append(row)
    return rows


def other_appearance_providers(home):
    # Presence is useful diagnosis, never a substitute for loading the plugin.
    roots = [Path('/usr/lib/qt/plugins'), Path('/usr/lib/qt6/plugins'),
             Path('/usr/lib/x86_64-linux-gnu/qt5/plugins'), Path('/usr/lib/x86_64-linux-gnu/qt6/plugins')]
    result = {'plugin_files': [], 'gtk_ini': {}, 'limits': 'Read-only selected providers; GTK/libadwaita application rendering remains visual acceptance.'}
    for root in roots:
        for name in ['styles/libkvantum.so', 'platformthemes/libqt5ct.so', 'platformthemes/libqt6ct.so']:
            path = root / name
            if path.is_file():
                result['plugin_files'].append({'path': str(path), 'bytes': path.stat().st_size})
    if shutil.which('pacman'):
        result['packages'] = bounded_probe(['pacman', '-Q', 'kvantum', 'kvantum-qt5', 'qt5ct', 'qt6ct', 'noto-fonts'])
    for generation in (3, 4):
        path = home / f'.config/gtk-{generation}.0/settings.ini'
        row = {'path': str(path)}
        try:
            raw = read_bounded_config(path)
            parser = ini_preferences(raw.decode())
            keys = ['gtk-theme-name', 'gtk-icon-theme-name', 'gtk-font-name', 'gtk-cursor-theme-name', 'gtk-cursor-theme-size', 'gtk-application-prefer-dark-theme']
            row.update(sha256=digest(raw), settings={key: parser.get('Settings', key) for key in keys if parser.has_option('Settings', key)})
        except (OSError, ValueError, UnicodeError, configparser.Error) as error:
            row['unavailable'] = str(error)
        result['gtk_ini'][str(generation)] = row
    return result


def appearance_bundle(out, report):
    save(out / 'report.json', report)
    names = ['report.json', 'assets.json', 'gtk.json', 'qt_probe.cpp', 'qt5.png', 'qt6.png']
    blobs = {name: (out / name).read_bytes() for name in names if (out / name).is_file()}
    # The asset receipt includes hashes, not the 49MiB downloaded source archive.
    blobs['SHA256SUMS'] = ''.join(digest(raw) + '  ' + name + '\n' for name, raw in sorted(blobs.items())).encode()
    archive = out / 'appearance-review.tar.gz'
    with archive.open('xb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as tar:
        for name, raw in blobs.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mode = 0o600
            tar.addfile(info, io.BytesIO(raw))
    archive.chmod(0o600)
    return archive


def appearance_main(data):
    home = Path.home().resolve(strict=True)
    # Help/plan/file rollback never download assets or invoke graphical helpers.
    if len(sys.argv) > 1 and sys.argv[1] not in {'--restore-gtk', '--rollback'}:
        return main(data['config'], lambda config, home: appearance_config(data['metadata'], config, home))
    state = home / '.local/state/gup-r7/appearance'
    try:
        parents(home, state)
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if state.is_symlink() or state.stat().st_uid != os.getuid() or os.geteuid() == 0:
            raise ValueError('Run as the normal desktop user in owner-controlled state')
        fd = os.open(state / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Another appearance activation/recovery owns the lock')
            if len(sys.argv) > 1:
                if sys.argv[1] == '--rollback':
                    return main(data['config'])
                if len(sys.argv) != 3:
                    raise ValueError('Use --restore-gtk with the exact printed journal path')
                journal = Path(sys.argv[2]).resolve(strict=True)
                if not journal.is_relative_to(state):
                    raise ValueError('Preference journal is outside managed appearance state')
                restored = restore_gtk(journal)
                print(json.dumps({'status': restored['recovery'], 'scope': restored['scope']}, indent=2))
                return 0
            # Validate the full file transaction before any provider download or
            # persistent preference write, then repeat guards under the core lock.
            selected = appearance_config(data['metadata'], data['config'], home)
            prepare(selected, home)
            out = Path(tempfile.mkdtemp(prefix='review-', dir=state))
            report = {'candidate': data['metadata']['candidate'], 'certification': 'NOT_CERTIFIED',
                      'scope': 'User-local file repair, four GTK preferences, absent official theme resources, offscreen Qt probes. No package commands, wallpaper generation, initializer, portal or service restart.'}
            status = 0
            # Recovery must survive deletion of the temporary download folder.
            shutil.copy2(Path(__file__).resolve(), out / 'update.py')
            try:
                report['assets'] = ensure_theme_assets(home, out)
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    status = main(data['config'], lambda config, home: appearance_config(data['metadata'], config, home))
                report['installation'] = json.loads(output.getvalue()) if output.getvalue().strip() else {'status': 'FILE_PRECHECK_FAILED'}
                if status == 0:
                    # Don't run a changed/substituted helper after core unlock.
                    helper = home / '.config/hypr/UserScripts/gtkthemes'
                    expected = {digest(base64.b64decode(raw, validate=True)) for raw in data['metadata']['files']['.config/hypr/UserScripts/gtkthemes']['variants'].values()}
                    if helper.is_symlink() or digest(read_bounded_config(helper)) not in expected:
                        raise ValueError('GTK helper changed after publication; not invoked')
                    # Run a private copy of the verified bytes so an external
                    # edit to the installed path cannot substitute executable code.
                    verified_helper = out / 'verified-gtkthemes'
                    helper_bytes = read_bounded_config(helper)
                    if digest(helper_bytes) not in expected:
                        raise ValueError('GTK helper changed during capture; not invoked')
                    verified_helper.write_bytes(helper_bytes)
                    verified_helper.chmod(0o600)
                    report['gtk'] = apply_gtk(verified_helper, out / 'gtk.json')
                    report['gtk']['installed_helper_sha256'] = digest(helper_bytes)
                    if report['gtk']['phase'] != 'APPLIED':
                        status = 3
                    report['session_commands'] = [bounded_probe(argv) for argv in [['hyprctl', 'reload'], ['hyprctl', 'configerrors'], ['hyprctl', 'version']]]
                    report['qt_preferences'] = qt_preferences(home)
                    report['gtk_runtime_probes'] = gtk_runtime_probes()
                    report['other_appearance_providers'] = other_appearance_providers(home)
                    report['font_match'] = bounded_probe(['fc-match', '-f', '%{family}\n', 'Noto Sans'])
                    report['qt_probes'] = qt_runtime_probes(data['metadata'], home, out)
                    report['providers'] = theme_providers(home)
                    report['calling_terminal_environment'] = {key: os.environ[key] for key in ['QT_QPA_PLATFORMTHEME', 'QT_STYLE_OVERRIDE', 'XDG_CONFIG_HOME', 'HYPRCURSOR_THEME', 'XCURSOR_THEME'] if key in os.environ}
                    clean = all(row.get('exit') == 0 and not row.get('timed_out') for row in report['session_commands'][:2]) and not report['session_commands'][1].get('stdout', '').strip()
                    report['runtime_status'] = 'OFFSCREEN_VERIFIED_VISUAL_PENDING' if clean and status == 0 and all(row['status'] == 'OFFSCREEN_VERIFIED_VISUAL_PENDING' for row in report['qt_probes']) and all(report['providers'].values()) and all(row['status'] == 'SETTINGS_VERIFIED_VISUAL_PENDING' for row in report['gtk_runtime_probes']) else 'NATIVE_ACCEPTANCE_INCOMPLETE'
                    if not clean:
                        status = 3
                    restore_command = shlex.join([sys.executable, str(out / 'update.py'), '--restore-gtk', str(out / 'gtk.json')])
                    report['gtk_recovery_command'] = restore_command
                    print('GTK recovery:', restore_command)
                    if report['installation'].get('rollback_command'):
                        print('Config recovery:', report['installation']['rollback_command'])
            except (OSError, ValueError, RuntimeError, UnicodeError, configparser.Error, subprocess.SubprocessError, tarfile.TarError) as error:
                report['error'] = str(error)
                status = 3
            if report.get('installation', {}).get('transaction'):
                report['file_journal'] = json.loads((Path(report['installation']['transaction']) / 'journal.json').read_text())
            archive = appearance_bundle(out, report)
            print(json.dumps({key: report[key] for key in ['installation', 'runtime_status', 'error'] if key in report}, indent=2))
            print('Return archive:', archive)
            print('SHA256:', digest(archive.read_bytes()))
            return status
    except (OSError, ValueError, RuntimeError, configparser.Error) as error:
        print('Appearance operation stopped:', error, file=sys.stderr)
        return 1


def select_qt_followup(data, config, home):
    selected = appearance_config(data, config, home)
    payload = json.loads(base64.b64decode(selected['payload']))
    destination = '.config/qt6ct/qt6ct.conf'
    narrowed = {}
    for name, row in payload.items():
        if name == destination:
            before_bytes = read_bounded_config(home / name)
            parsed = ini_preferences(before_bytes.decode())
            expected_font = '"Noto Sans,9,-1,5,50,0,0,0,0,0"'
            old_font = '"Noto Sans,9,-1,5,400,0,0,0,0,0"'
            actual_font = parsed.get('Fonts', 'general', fallback='')
            if (parsed.get('Appearance', 'style', fallback='') != 'kvantum'
                    or parsed.get('Appearance', 'icon_theme', fallback='') != GTK_VALUES['icon-theme']
                    or actual_font not in {old_font, expected_font}
                    or before_bytes.count(actual_font.encode()) != 1):
                raise ValueError('Unreviewed Qt6 appearance/font choice; preserved')
            expected_bytes = before_bytes.replace(actual_font.encode(), expected_font.encode(), 1)
            if base64.b64decode(row['data']) != expected_bytes:
                raise ValueError('Followup exceeds the one-field font scope; preserved')
            narrowed[name] = row
        else:
            before = row['before']
            if before.get('kind') != 'file' or before.get('sha256') != row['sha256']:
                raise ValueError('Prior appearance repair differs; preserved: ' + name)
            selected['anchors'][name] = before
    raw = json.dumps(narrowed, sort_keys=True, separators=(',', ':')).encode()
    selected.update(payload=base64.b64encode(raw).decode(), payload_sha256=digest(raw))
    return selected


def qt_followup_main(data):
    # Dedicated followup: only Qt6 general-font serialization can change. No
    # GSettings write, asset download, compositor reload or helper execution.
    configure = lambda config, home: select_qt_followup(data['metadata'], config, home)
    if len(sys.argv) > 1:
        return main(data['config'], configure)
    output, error = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error):
        status = main(data['config'], configure)
    report = {'candidate': data['metadata']['candidate'], 'purpose': 'qt-font-followup',
              'installation': json.loads(output.getvalue()) if output.getvalue().strip() else {'status': 'PRECHECK_STOPPED'},
              'diagnostic': error.getvalue(), 'certification': 'NOT_CERTIFIED',
              'scope': 'Qt6 general-font serialization only. All other reviewed files are anchors. Observe real proxy/base-style and font weights; no GTK writes, downloads, reload or daemon action.'}
    home = Path.home()
    state = home / '.local/state/gup-r7/appearance'
    try:
        parents(home, state)
        state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if state.is_symlink() or state.stat().st_uid != os.getuid() or os.geteuid() == 0:
            raise ValueError('Untrusted appearance evidence directory')
        out = Path(tempfile.mkdtemp(prefix='qt-followup-', dir=state))
        if status == 0:
            report['qt_preferences'] = qt_preferences(home)
            try:
                report['gtk_effective_values'] = gtk_snapshot()
            except (OSError, ValueError) as error:
                report['gtk_observation_error'] = str(error)
            report['qt_probes'] = qt_runtime_probes(data['metadata'], home, out)
            report['session_commands'] = [bounded_probe(argv) for argv in [['hyprctl', 'configerrors'], ['hyprctl', 'version']]]
            clean = report['session_commands'][0].get('exit') == 0 and not report['session_commands'][0].get('timed_out') and not report['session_commands'][0].get('stdout', '').strip()
            report['runtime_status'] = 'QT_OFFSCREEN_VERIFIED_VISUAL_PENDING' if clean and all(row['status'] == 'OFFSCREEN_VERIFIED_VISUAL_PENDING' for row in report['qt_probes']) else 'NATIVE_ACCEPTANCE_INCOMPLETE'
            if not clean:
                status = 3
        if report['installation'].get('transaction'):
            report['file_journal'] = json.loads((Path(report['installation']['transaction']) / 'journal.json').read_text())
        archive = appearance_bundle(out, report)
        print(json.dumps({key: report[key] for key in ['installation', 'runtime_status', 'diagnostic'] if key in report}, indent=2))
        print('Return archive:', archive)
        print('SHA256:', digest(archive.read_bytes()))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print('Qt followup evidence incomplete:', exc, file=sys.stderr)
        return 3
    return status
