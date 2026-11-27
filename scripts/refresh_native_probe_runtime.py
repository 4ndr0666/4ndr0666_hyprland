"""Native handoff for reviewed refresh helpers; never restart desktop daemons."""
import configparser
import signal


def bounded_probe(argv, timeout=15):
    record = {'argv': argv, 'timeout_seconds': timeout}
    try:
        child = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, start_new_session=True)
    except OSError as error:
        record['error'] = str(error)
        return record
    try:
        out, err = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        record['timed_out'] = True
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            out, err = child.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            out, err = child.communicate()
    record.update(exit=child.returncode, stdout=out, stderr=err)
    return record


def read_bounded_config(path):
    actual = path.resolve(strict=True)
    with os.fdopen(os.open(actual, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), 'rb') as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > 262144:
            raise ValueError('Not a regular configuration file under256KiB')
        raw = source.read(262145)
        after = os.fstat(source.fileno())
    if len(raw) > 262144 or (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError('Configuration changed during capture')
    return raw


def qt_preferences(home):
    # Export appearance settings only, never recent-file lists or dialog history.
    selected = {'Appearance': {'style', 'icon_theme', 'color_scheme_path', 'custom_palette', 'standard_dialogs'},
                'Fonts': {'fixed', 'general'}, 'General': {'theme'}}
    result = {}
    for name in ['qt5ct/qt5ct.conf', 'qt6ct/qt6ct.conf', 'Kvantum/kvantum.kvconfig']:
        path = home / '.config' / name
        row = {'path': str(path)}
        try:
            raw = read_bounded_config(path)
            parser = configparser.ConfigParser(interpolation=None)
            parser.read_string(raw.decode())
            row.update(sha256=digest(raw), preferences={section: {key: parser.get(section, key, raw=True) for key in keys if parser.has_option(section, key)} for section, keys in selected.items() if parser.has_section(section)})
        except (OSError, ValueError, UnicodeError, configparser.Error, RuntimeError) as error:
            row['error'] = str(error)
        result[name] = row
    return result


def refresh_native_main(data):
    if len(sys.argv) > 1:
        # Recovery/plan/help never activate graphics or invoke a helper.
        return personal_main(data['metadata'], data['config'])
    metadata = data['metadata']
    output = io.StringIO()
    diagnostics = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(diagnostics):
        status = personal_main(metadata, data['config'])
    result = json.loads(output.getvalue()) if output.getvalue().strip() else {'status': 'PRECHECK_STOPPED'}
    if diagnostics.getvalue():
        result['diagnostic'] = diagnostics.getvalue()
    print(json.dumps(result, indent=2), flush=True)
    commands = []
    if status == 0:
        for argv in [['hyprctl', 'reload'], ['hyprctl', 'configerrors'], ['hyprctl', 'version'], ['hyprctl', '-j', 'instances'], ['hyprctl', '-j', 'binds']]:
            commands.append(bounded_probe(argv))
    reload_ok = len(commands) >= 2 and all(r.get('exit') == 0 and not r.get('timed_out') for r in commands[:2]) and not commands[1].get('stdout', '').strip()
    home = Path.home()
    active = home / '.config/hypr/UserScripts/RainbowBorders.sh'
    disabled = Path(str(active) + '.bak')
    border = {'status': 'NOT_RUN'}
    if status == 0 and reload_ok:
        if active.exists() and disabled.exists():
            border['status'] = 'AMBIGUOUS_STATE_PRESERVED'
        elif not active.exists():
            border['status'] = 'DISABLED_PRESERVED' if disabled.exists() else 'NOT_CONFIGURED'
        else:
            allowed = {digest(base64.b64decode(raw, validate=True)) for raw in metadata['files']['.config/hypr/UserScripts/RainbowBorders.sh']['variants'].values()}
            try:
                current_verified = not active.is_symlink() and digest(read_bounded_config(active)) in allowed and os.access(active, os.X_OK)
            except (OSError, ValueError, RuntimeError) as error:
                current_verified = False
                border['error'] = str(error)
            if not current_verified:
                border['status'] = 'CURRENT_PROVIDER_UNVERIFIED'
            else:
                border['command'] = bounded_probe(['bash', str(active)])
                border['status'] = 'ONE_SHOT_IPC_VERIFIED_VISUAL_PENDING' if border['command'].get('exit') == 0 and not border['command'].get('timed_out') else 'ONE_SHOT_FAILED'
                commands.append(bounded_probe(['hyprctl', 'configerrors']))
                if commands[-1].get('exit') != 0 or commands[-1].get('timed_out') or commands[-1].get('stdout', '').strip():
                    border['status'] = 'POST_PROBE_CONFIG_UNVERIFIED'
    provider = result.get('personal_path_evidence')
    if provider is None:
        try:
            provider = collect_personal_paths(metadata, result, home)
        except (OSError, ValueError) as error:
            result['provider_capture_error'] = str(error)
    report = {'candidate': metadata['candidate'], 'installation': result,
              'session_commands': commands, 'border': border,
              'qt_preferences': qt_preferences(home),
              'session_environment': {key: os.environ[key] for key in ['XDG_CONFIG_HOME', 'QT_QPA_PLATFORMTHEME', 'QT_STYLE_OVERRIDE', 'HYPRCURSOR_THEME', 'XCURSOR_THEME'] if key in os.environ},
              'play_with_mpv_provider': shutil.which('play-with-mpv'),
              'scope': 'No daemon restart, package command, legacy rule migration or retired switcher execution. One known active border effect only after clean reload.',
              'certification': 'NOT_CERTIFIED'}
    state = home / '.local/state/gup-r7'
    state.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='refresh-path-review-', dir=state))
    blobs = {}
    if provider:
        blobs['provider-evidence.tar.gz'] = Path(provider['archive']).read_bytes()
    blobs['report.json'] = (json.dumps(report, indent=2) + '\n').encode()
    blobs['SHA256SUMS'] = ''.join(digest(raw) + '  ' + name + '\n' for name, raw in sorted(blobs.items())).encode()
    archive = out / 'refresh-path-review.tar.gz'
    fd = os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as tar:
        for name, raw in blobs.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(raw)
            entry.mode = 0o600
            tar.addfile(entry, io.BytesIO(raw))
    print(json.dumps({'border': border}, indent=2))
    print('Return archive:', archive)
    print('SHA256:', digest(archive.read_bytes()))
    if status == 0 and (not reload_ok or border['status'] not in {'ONE_SHOT_IPC_VERIFIED_VISUAL_PENDING', 'DISABLED_PRESERVED', 'NOT_CONFIGURED'} or provider is None):
        return 3
    return status
