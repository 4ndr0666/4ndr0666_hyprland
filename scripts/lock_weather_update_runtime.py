"""Lock helper receipt: syntax/providers/source only, never invoke lock or weather."""


def lock_weather_main(data):
    select=lambda c,h:select_personal_config(data['metadata'],c,h,identity,parents)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);root=home/'.config/hypr';path=root/'scripts/LockScreen.sh'
    before=keyboard_protected(home);before['scripts/KeyboardLayout.sh']=identity(root/'scripts/KeyboardLayout.sh')
    names=['hypridle.conf','UserScripts/WeatherWrap.sh','UserScripts/Weather.py','UserScripts/Weather.sh']
    blobs={};report={'candidate':data['metadata']['candidate'],'purpose':'manual-lock-weather-order-repair',
        'scope':data['config']['scope'],'protected_before':before,'certification':'NOT_CERTIFIED','sources':{}}
    try:
        parents(home,path);raw,info=read_keyboard_helper(path);report['helper_before']=info;blobs['helper-before/LockScreen.sh']=raw
        for name in names:
            target=root/name;parents(home,target)
            if identity(target)['kind']=='absent':report['sources'][name]={'kind':'absent'};before[name]={'kind':'absent'};continue
            raw,info=read_keyboard_helper(target);report['sources'][name]=info;blobs['source/'+name]=raw;before[name]=info
        output,errors=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):status=main(data['config'],select)
        report.update(installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue())
        if status==0:
            parents(home,path);raw,info=read_keyboard_helper(path)
            allowed={digest(base64.b64decode(v,validate=True)) for v in data['metadata']['files']['.config/hypr/scripts/LockScreen.sh']['variants'].values()}
            if info['sha256'] not in allowed:raise ValueError('Installed lock helper changed; not checked')
            report['installed_helper']=info
            with tempfile.TemporaryDirectory(prefix='lock-weather-syntax-') as stage:
                helper=Path(stage)/'LockScreen.sh';helper.write_bytes(raw);helper.chmod(0o600)
                report['shell_syntax']=bounded_probe(['bash','-n',str(helper)])
            report['providers']={name:shutil.which(name) for name in ['bash','timeout','loginctl','hypridle','hyprlock','python3','curl','ping']}
            report['configerrors']=bounded_probe(['hyprctl','configerrors']) if shutil.which('hyprctl') else {'status':'PROVIDER_UNAVAILABLE'}
            report['lock_processes']={name:bounded_probe(['pgrep','-u',str(os.getuid()),'-x',name]) for name in ['hypridle','hyprlock']} if shutil.which('pgrep') else {'status':'PROVIDER_UNAVAILABLE'}
            if report['shell_syntax'].get('exit')!=0:status=3
            if report['configerrors'].get('exit')!=0 or report['configerrors'].get('stdout','').strip():status=3
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report.setdefault('installation',{'status':'PRECHECK_STOPPED'});report['probe_error']=str(error);status=1
    after=keyboard_protected(home);after['scripts/KeyboardLayout.sh']=identity(root/'scripts/KeyboardLayout.sh')
    for name in names:
        if name in before:after[name]=identity(root/name)
    report['protected_after']=after;report['protected_preserved']=before==after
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
    out=Path(tempfile.mkdtemp(prefix='lock-weather-review-',dir=state))
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode()
    blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({k:report[k] for k in ['installation','diagnostic','probe_error','protected_preserved','providers','lock_processes'] if k in report},indent=2))
    print('No lock or weather action was executed. Test Ctrl+Alt+L normally, then unlock; command acceptance alone is not graphical acceptance.')
    print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()));return status
