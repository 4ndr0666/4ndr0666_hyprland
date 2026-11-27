"""Retirement receiving path; native blur diagnostics never execute an action."""


def native_blur_options(commands):
    if len(commands) != 3:
        raise ValueError('Expected three native blur options')
    values = [json.loads(c['stdout']) for c in commands]
    if any(not isinstance(v, dict) or 'error' in v for v in values):
        raise ValueError('Unexpected native blur option schema')
    enabled = values[0]
    if 'bool' in enabled and 'int' not in enabled and type(enabled['bool']) is bool:
        active = enabled['bool']
    elif 'bool' not in enabled and type(enabled.get('int')) is int and enabled['int'] in (0, 1):
        active = bool(enabled['int'])  # Older provider format remains supported.
    else:
        raise ValueError('Unexpected native blur enabled type')
    if any(type(v.get('int')) is not int or v['int'] < 0 or 'bool' in v for v in values[1:]):
        raise ValueError('Unexpected native blur size/passes type')
    return {'enabled': active, 'size': values[1]['int'], 'passes': values[2]['int']}


def game_retirement_main(data):
    select = lambda config, home: select_personal_config(data['metadata'], config, home, identity, parents)
    if len(sys.argv) > 1:
        return main(data['config'], select)
    home = Path.home()
    before = control_data_identities(home)
    output, errors = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        status = main(data['config'], select)
    report = {'candidate': data['metadata']['candidate'], 'purpose': 'game-mode-retirement-blur-binding-review',
              'installation': json.loads(output.getvalue()) if output.getvalue().strip() else {'status': 'PRECHECK_STOPPED'},
              'diagnostic': errors.getvalue(), 'data_before': before, 'certification': 'NOT_CERTIFIED',
              'scope': data['config']['scope']}
    try:
        if status == 0:
            commands = [bounded_probe(['hyprctl', 'configerrors']), bounded_probe(['hyprctl', '-j', 'binds'])]
            for key in ['decoration.blur.enabled', 'decoration.blur.size', 'decoration.blur.passes']:
                commands.append(bounded_probe(['hyprctl', '-j', 'getoption', key]))
            report['commands'] = commands
            bindings = commands[1]
            if any(c.get('exit') != 0 or c.get('timed_out') for c in commands):
                status = 3
            elif commands[0]['stdout'].strip():
                status = 3
            else:
                observed = json.loads(bindings['stdout'])
                if not isinstance(observed, list) or not all(isinstance(b, dict) for b in observed):
                    raise ValueError('Unexpected native binds schema')
                report['matching_bindings'] = [b for b in observed if str(b.get('key', '')).lower() == 'o' or 'ChangeBlur.sh' in str(b.get('arg', '')) or 'GameMode.sh' in str(b.get('arg', ''))]
                report['blur_options'] = native_blur_options(commands[2:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report['probe_error'] = str(error); status = 3
    # Probe/schema failure must not discard the independent preservation check.
    try:
        report['data_after'] = control_data_identities(home)
        report['profile_data_preserved'] = before == report['data_after']
        if not report['profile_data_preserved']:
            status = 3
    except (OSError, ValueError, RuntimeError) as error:
        report['preservation_error'] = str(error); status = 3
    state = home / '.local/state/gup-r7'; parents(home, state); state.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='game-mode-review-', dir=state))
    if report['installation'].get('transaction'):
        report['file_journal'] = json.loads((Path(report['installation']['transaction']) / 'journal.json').read_text())
    blobs = {'report.json': (json.dumps(report, indent=2) + '\n').encode()}
    blobs['SHA256SUMS'] = ''.join(digest(raw) + '  ' + name + '\n' for name, raw in blobs.items()).encode()
    archive = out / (out.name + '.tar.gz')
    with archive.open('xb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as tar:
        for name, raw in blobs.items():
            item = tarfile.TarInfo(name); item.size = len(raw); item.mode = 0o600; tar.addfile(item, io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({key: report[key] for key in ['installation', 'profile_data_preserved', 'diagnostic'] if key in report}, indent=2))
    print('Return archive:', archive)
    print('SHA256:', digest(archive.read_bytes()))
    return status
