"""One-file global keyboard repair with a non-activating native receipt."""


def read_keyboard_helper(path):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_size>262144:
            raise ValueError('Keyboard helper is not a bounded regular owner file')
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (info.st_ino,info.st_size,info.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('Keyboard helper changed during read')
    return raw,{'kind':'file','sha256':digest(raw),'mode':stat.S_IMODE(info.st_mode)}


def keyboard_protected(home):
    values=control_data_identities(home)
    for name in ['configs/Keybinds.lua','configs/SystemSettings.lua','configs/Startup_Apps.lua',
                 'UserConfigs/Startup_Apps.lua','UserConfigs/UserSettings.lua','UserConfigs/UserKeybinds.lua',
                 'UserScripts/4ndr0init.sh','scripts/Tak0-Per-Window-Switch.sh','scripts/KeybindsLayoutInit.sh','scripts/TouchPad.sh']:
        values[name]=identity(home/'.config/hypr'/name)
    values['$HOME/.cache/kb_layout_per_window']=identity(home/'.cache/kb_layout_per_window')
    return values


def keyboard_global_main(data):
    select=lambda c,h:select_personal_config(data['metadata'],c,h,identity,parents)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);path=home/'.config/hypr/scripts/KeyboardLayout.sh'
    before=keyboard_protected(home);blobs={};report={'candidate':data['metadata']['candidate'],
        'purpose':'global-keyboard-helper-repair','scope':data['config']['scope'],
        'protected_before':before,'certification':'NOT_CERTIFIED'}
    try:
        parents(home,path);raw,info=read_keyboard_helper(path)
        report['helper_before']=info;blobs['helper-before/KeyboardLayout.sh']=raw
        output,errors=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):status=main(data['config'],select)
        report.update(installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue())
        if status==0:
            parents(home,path);raw,info=read_keyboard_helper(path)
            allowed={digest(base64.b64decode(v,validate=True)) for v in data['metadata']['files']['.config/hypr/scripts/KeyboardLayout.sh']['variants'].values()}
            if info['sha256'] not in allowed:raise ValueError('Installed keyboard helper changed; not invoked')
            report['installed_helper']=info
            with tempfile.TemporaryDirectory(prefix='keyboard-global-status-') as stage:
                helper=Path(stage)/'KeyboardLayout.sh';helper.write_bytes(raw);helper.chmod(0o600)
                report['global_status']=bounded_probe(['bash',str(helper),'status'],timeout=10)
            report['configerrors']=bounded_probe(['hyprctl','configerrors'])
            if report['global_status'].get('exit')!=0 or not report['global_status'].get('stdout','').strip() or report['configerrors'].get('exit')!=0 or report['configerrors'].get('stdout','').strip():status=3
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report.setdefault('installation',{'status':'PRECHECK_STOPPED'});report['probe_error']=str(error);status=1
    report['protected_after']=keyboard_protected(home);report['protected_preserved']=before==report['protected_after']
    if not report['protected_preserved']:status=3
    transaction=report['installation'].get('transaction')
    if transaction:report['file_journal']=json.loads((Path(transaction)/'journal.json').read_text())
    if 'installed_helper' in report:
        expected=report['installed_helper']
        for row in report.get('file_journal',{}).get('rows',[]):
            if row['path']==str(path):expected=row['before']
        report['helper_capture_consistent']=report['helper_before']==expected
        if not report['helper_capture_consistent']:status=3
    state=home/'.local/state/gup-r7';parents(home,state);state.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix='keyboard-global-review-',dir=state))
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode()
    blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({k:report[k] for k in ['installation','diagnostic','probe_error','protected_preserved','global_status'] if k in report},indent=2))
    print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()));return status
