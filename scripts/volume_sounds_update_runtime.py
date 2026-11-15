"""Native audio receipt with safe literal before bodies and no audio activation."""


def read_audio_helper(path):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_size>262144:
            raise ValueError('Audio helper is not a bounded regular owner file: '+str(path))
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (info.st_ino,info.st_size,info.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('Audio helper changed during capture: '+str(path))
    return raw,{'kind':'file','sha256':digest(raw),'mode':stat.S_IMODE(info.st_mode)}


def volume_sounds_main(data):
    select=lambda config,home:select_personal_config(data['metadata'],config,home,identity,parents)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);before=control_data_identities(home);blobs={};originals={}
    report={'candidate':data['metadata']['candidate'],'purpose':'volume-sounds-helper-repair',
            'data_before':before,'scope':data['config']['scope'],'certification':'NOT_CERTIFIED'}
    try:
        for relative in data['metadata']['files']:
            path=home/relative;raw,info=read_audio_helper(path);originals[relative]=info
            blobs['helper-before/'+path.name]=raw
        report['helper_before']=originals
        output,errors=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):status=main(data['config'],select)
        report.update(installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue())
    except (OSError,ValueError,RuntimeError) as error:
        report.update(installation={'status':'PRECHECK_STOPPED'},diagnostic=str(error));status=1
    try:
        if status==0:
            providers={n:shutil.which(n) for n in ['pamixer','timeout','flock','find','notify-send','pw-play','paplay','aplay']}
            report['providers']=providers
            report['configerrors']=bounded_probe(['hyprctl','configerrors'])
            if report['configerrors'].get('exit')!=0 or report['configerrors'].get('stdout','').strip():status=3
            report['installed_helpers']={};observations={}
            with tempfile.TemporaryDirectory(prefix='volume-sounds-probe-') as temporary:
                stage=Path(temporary)
                for relative,item in data['metadata']['files'].items():
                    path=home/relative;raw,info=read_audio_helper(path)
                    allowed={digest(base64.b64decode(v,validate=True)) for v in item['variants'].values()}
                    if info['sha256'] not in allowed:raise ValueError('Installed helper changed; not invoked: '+relative)
                    target=stage/path.name
                    with target.open('xb') as stream:stream.write(raw)
                    target.chmod(0o600);report['installed_helpers'][relative]=info
                for name,flag in [('speaker','--get'),('microphone','--get-mic'),('speaker_icon','--get-icon'),('microphone_icon','--get-mic-icon')]:
                    if not providers['pamixer'] or not providers['timeout']:
                        observations[name]={'status':'PROVIDER_UNAVAILABLE'};continue
                    command=bounded_probe(['bash',str(stage/'Volume.sh'),flag],timeout=25)
                    if command.get('exit')==0 and not command.get('timed_out'):
                        value=command.get('stdout','').strip()
                        if not value or (name in ['speaker','microphone'] and value!='Muted' and not (value.endswith(' %') and value[:-2].isascii() and value[:-2].isdecimal())):
                            raise ValueError('Unexpected audio getter output')
                        state='READABLE'
                    else:state='READ_FAILED';status=3
                    observations[name]={'status':state,'command':command}
                if providers['find'] and providers['timeout']:
                    command=bounded_probe(['bash',str(stage/'Sounds.sh'),'--resolve','--volume'],timeout=35)
                    value=command.get('stdout','').strip()
                    state='RESOLVED' if command.get('exit')==0 and value else 'MUTED' if command.get('exit')==0 else 'ASSET_NOT_RESOLVED'
                    if command.get('timed_out'):state='LOOKUP_TIMED_OUT';status=3
                    observations['volume_feedback_file']={'status':state,'command':command}
                else:observations['volume_feedback_file']={'status':'LOOKUP_PROVIDER_UNAVAILABLE'}
                report['observations']=observations
                report['mutating_dependencies_present']=all(providers[n] for n in ['pamixer','timeout','flock'])
                report['sound_player_present']=any(providers[n] for n in ['pw-play','paplay','aplay'])
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report['probe_error']=str(error);status=3
    try:
        report['data_after']=control_data_identities(home);report['profile_data_preserved']=before==report['data_after']
        if not report['profile_data_preserved']:status=3
    except (OSError,ValueError,RuntimeError) as error:
        report['preservation_error']=str(error);status=3
    state=home/'.local/state/gup-r7';parents(home,state);state.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix='volume-sounds-review-',dir=state))
    if report['installation'].get('transaction'):report['file_journal']=json.loads((Path(report['installation']['transaction'])/'journal.json').read_text())
    if len(report.get('installed_helpers',{}))==len(data['metadata']['files']):
        expected_before=dict(report['installed_helpers'])
        for row in report.get('file_journal',{}).get('rows',[]):
            expected_before[str(Path(row['path']).relative_to(home))]=row['before']
        report['helper_capture_consistent']=originals==expected_before
        if not report['helper_capture_consistent']:status=3
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode()
    blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({k:report[k] for k in ['installation','profile_data_preserved','diagnostic','observations'] if k in report},indent=2))
    print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()));return status
