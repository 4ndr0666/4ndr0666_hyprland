"""Native receipt for helper code; observation is separate from activation."""


def backlight_sysfs():
    values={}
    for kind,path in [('screen',Path('/sys/class/backlight')),('keyboard',Path('/sys/class/leds'))]:
        try:
            values[kind]=sorted(p.name for p in path.iterdir() if kind=='screen' or p.name.endswith('::kbd_backlight'))
        except FileNotFoundError:
            values[kind]=[]
    return values


def media_backlight_main(data):
    select=lambda config,home:select_personal_config(data['metadata'],config,home,identity,parents)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home();before=control_data_identities(home);output,errors=io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):status=main(data['config'],select)
    report={'candidate':data['metadata']['candidate'],'purpose':'media-backlight-helper-repair',
            'installation':json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},
            'diagnostic':errors.getvalue(),'data_before':before,'scope':data['config']['scope'],'certification':'NOT_CERTIFIED'}
    try:
        if status==0:
            providers={name:shutil.which(name) for name in ['brightnessctl','playerctl','timeout']}
            report['providers']=providers;report['sysfs_devices']=backlight_sysfs()
            report['configerrors']=bounded_probe(['hyprctl','configerrors'])
            if report['configerrors'].get('exit')!=0 or report['configerrors'].get('stdout','').strip():status=3
            # Stage exact verified installed bytes together. Wrapper-relative
            # backend resolution then works without reopening a raced live file.
            with tempfile.TemporaryDirectory(prefix='media-backlight-probe-') as temporary:
                stage=Path(temporary);report['installed_helpers']={}
                for relative,item in data['metadata']['files'].items():
                    path=home/relative
                    if path.is_symlink():raise ValueError('Helper became a link; not invoked: '+relative)
                    raw=read_bounded_config(path)
                    allowed={digest(base64.b64decode(v,validate=True)) for v in item['variants'].values()}
                    if digest(raw) not in allowed:raise ValueError('Helper bytes changed; not invoked: '+relative)
                    target=stage/path.name
                    with target.open('xb') as stream:stream.write(raw)
                    target.chmod(0o600);report['installed_helpers'][relative]=identity(path)
                observations={}
                for kind,name in [('screen','Brightness.sh'),('keyboard','BrightnessKbd.sh')]:
                    if not providers['brightnessctl'] or not providers['timeout']:
                        observations[kind]={'status':'PROVIDER_UNAVAILABLE'};continue
                    command=bounded_probe(['bash',str(stage/name),'--get'],timeout=25)
                    if command.get('exit')==0 and not command.get('timed_out'):
                        value=command.get('stdout','').strip();numeric=value[:-1] if kind=='keyboard' and value.endswith('%') else value
                        if (kind=='keyboard' and not value.endswith('%')) or not numeric.isascii() or not numeric.isdecimal() or not 0<=int(numeric)<=100:
                            raise ValueError('Unexpected read-only brightness output')
                        state='READABLE'
                    elif command.get('timed_out'):state='READ_TIMED_OUT';status=3
                    elif not report['sysfs_devices'][kind]:state='NO_SUPPORTED_DEVICE'
                    else:state='READ_FAILED';status=3
                    observations[kind]={'status':state,'command':command}
                if providers['playerctl']:
                    command=bounded_probe(['playerctl','status'])
                    observations['media']={'status':'READABLE' if command.get('exit')==0 else 'NO_ACTIVE_PLAYER_OR_STATUS_UNAVAILABLE','command':command}
                else:observations['media']={'status':'PROVIDER_UNAVAILABLE'}
                report['observations']=observations
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report['probe_error']=str(error);status=3
    try:
        report['data_after']=control_data_identities(home);report['profile_data_preserved']=before==report['data_after']
        if not report['profile_data_preserved']:status=3
    except (OSError,ValueError,RuntimeError) as error:
        report['preservation_error']=str(error);status=3
    state=home/'.local/state/gup-r7';parents(home,state);state.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix='media-backlight-review-',dir=state))
    if report['installation'].get('transaction'):report['file_journal']=json.loads((Path(report['installation']['transaction'])/'journal.json').read_text())
    blobs={'report.json':(json.dumps(report,indent=2)+'\n').encode()}
    blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({k:report[k] for k in ['installation','profile_data_preserved','diagnostic','observations'] if k in report},indent=2))
    print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()));return status
