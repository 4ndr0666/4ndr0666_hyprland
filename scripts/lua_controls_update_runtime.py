"""Receiving controls repair; selectors, effects, reloads and services are never invoked."""


def control_data_identities(home):
    root = home / '.config/hypr'
    values = {}
    for name in ['UserConfigs/UserAnimations.lua','monitors.lua','workspaces.lua','hyprland.lua']:
        values[name] = identity(root / name)
    for directory in ['animations','Monitor_Profiles']:
        for path in sorted((root / directory).glob('*')):
            if path.is_file() and not path.is_symlink():
                values[str(path.relative_to(root))] = identity(path)
    return values


def controls_update_main(data):
    select = lambda config, home: select_personal_config(data['metadata'], config, home, identity, parents)
    if len(sys.argv)>1:
        return main(data['config'], select)
    home = Path.home()
    before = control_data_identities(home)
    output, errors = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        status = main(data['config'], select)
    report = {'candidate':data['metadata']['candidate'], 'purpose':'lua-controls-helper-repair',
              'installation':json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},
              'diagnostic':errors.getvalue(), 'data_before':before, 'certification':'NOT_CERTIFIED',
              'scope':'Three helper shims and one backend only. Non-activating doctor compiles a sentinel without executing it. No menu/effect/layout selection, recovery, profile data replacement, reload, packages or daemon restart.'}
    try:
        if status==0:
            path=home/'.config/hypr/scripts/LuaControls.py'
            if path.is_symlink():raise ValueError('Backend path became a link; not invoked')
            raw=read_bounded_config(path)
            if digest(raw)!=data['metadata']['backend_sha256']:raise ValueError('Backend bytes changed; not invoked')
            # Execute the exact verified bytes. __file__ retains the installed
            # location for ROOT; the interpreter does not reopen a raced file.
            code='import sys,base64;__file__=sys.argv[1];raw=base64.b64decode(sys.argv[2],validate=True);sys.argv=[__file__,"doctor"];exec(compile(raw,__file__,"exec"))'
            report['doctor']=bounded_probe([sys.executable,'-c',code,str(path),base64.b64encode(raw).decode()],timeout=45)
            if report['doctor'].get('exit')==0 and not report['doctor'].get('timed_out'):
                report['doctor_observation']=json.loads(report['doctor']['stdout'])
            else:status=3
        report['data_after']=control_data_identities(home)
        report['profile_data_preserved']=before==report['data_after']
        if not report['profile_data_preserved']:status=3
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report['probe_error']=str(error);status=3
    state=home/'.local/state/gup-r7';parents(home,state);state.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix='lua-controls-review-',dir=state))
    if report['installation'].get('transaction'):
        report['file_journal']=json.loads((Path(report['installation']['transaction'])/'journal.json').read_text())
    blobs={'report.json':(json.dumps(report,indent=2)+'\n').encode()}
    blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    # Unique names prevent the stale same-name attachment problem observed in
    # the Qt followup. The digest and final archive path are printed together.
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({key:report[key] for key in ['installation','profile_data_preserved','diagnostic'] if key in report},indent=2))
    print('Return archive:',archive)
    print('SHA256:',digest(archive.read_bytes()))
    return status
