"""Receiving weather transaction and bounded real preview; never manage daemons."""
import time


def weather_place(value):
    if not isinstance(value,str) or len(value)>200 or any(ord(c)<32 or ord(c)==127 for c in value) or not value.strip():
        raise ValueError('Enter a city/region/country of1–200characters without control characters')
    return value.strip()


def configure_weather(data,config,home):
    selected=select_personal_config(data['metadata'],config,home,identity,parents)
    path=home/'.config/hypr/UserConfigs/Weather.json';parents(home,path);before=identity(path);existing=None
    if before['kind']=='file':
        raw,checked=read_keyboard_helper(path)
        if len(raw)>4096 or checked!=before:raise ValueError('Weather preferences changed or are oversized')
        value=json.loads(raw)
        if not isinstance(value,dict) or set(value)!={'place'}:raise ValueError('Unreviewed weather preferences preserved')
        existing=weather_place(value['place'])
    elif before['kind']!='absent':raise ValueError('Linked weather preferences preserved')
    requested=os.environ.get('GUP_WEATHER_PLACE')
    if requested is None:requested=existing
    if requested is None:
        if not sys.stdin.isatty():raise ValueError('Fixed city is required; run normally in a terminal to enter it once')
        print('Fixed weather place (city, region, country): ',end='',file=sys.__stdout__,flush=True)
        try:requested=input()
        except EOFError:raise ValueError('No fixed place entered; active files preserved')
    place=weather_place(requested)
    raw=(json.dumps({'place':place},ensure_ascii=False,indent=2)+'\n').encode()
    payload=json.loads(base64.b64decode(selected['payload'],validate=True))
    payload['.config/hypr/UserConfigs/Weather.json']={'data':base64.b64encode(raw).decode(),'sha256':digest(raw),
        'before':before,'mode':before.get('mode',0o600)}
    encoded=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    return {**selected,'payload':base64.b64encode(encoded).decode(),'payload_sha256':digest(encoded)}


def weather_cache_identities(home):
    paths=[home/'.cache/open_meteo_cache.json',home/'.cache/.weather_cache']
    paths+=sorted((home/'.cache/rbn').glob('Weather.sh-*'))[:128]
    return {str(p.relative_to(home)):identity(p) for p in paths}


def owned_hypridle_context(proc=Path('/proc')):
    matches=[];count=0;deadline=time.monotonic()+5
    for path in proc.iterdir():
        if not path.name.isdecimal():continue
        count+=1
        if count>8192 or time.monotonic()>deadline:return {'matches':matches,'scan_complete':False}
        try:
            if path.stat().st_uid!=os.getuid() or (path/'comm').read_text().strip()!='hypridle':continue
            before=(path/'stat').read_text().rsplit(')',1)[1].split()
            with (path/'environ').open('rb') as stream:raw=stream.read(65536)
            allowed={'HYPRLAND_INSTANCE_SIGNATURE','XDG_SESSION_ID','WAYLAND_DISPLAY'};environment={}
            for field in raw.split(b'\0'):
                key,sep,value=field.partition(b'=');key=key.decode(errors='replace')
                if sep and key in allowed:environment[key]=value.decode(errors='replace')
            with (path/'cmdline').open('rb') as stream:arguments=stream.read(32768).split(b'\0')
            config_arguments=[]
            for i,arg in enumerate(arguments):
                if arg in [b'-c',b'--config'] and i+1<len(arguments):config_arguments.append(arguments[i+1].decode(errors='replace'))
                elif arg.startswith(b'--config='):config_arguments.append(arg.partition(b'=')[2].decode(errors='replace'))
            parent=proc/before[1]
            try:parent_comm=(parent/'comm').read_text().strip() if parent.stat().st_uid==os.getuid() else None
            except OSError:parent_comm=None
            after=(path/'stat').read_text().rsplit(')',1)[1].split()
            if before[19]!=after[19]:continue
            matches.append({'pid':int(path.name),'parent_pid':int(before[1]),'process_group':int(before[2]),
                            'session_id':int(before[3]),'start_ticks':int(before[19]),'session_environment':environment,
                            'parent_comm':parent_comm,'config_arguments':config_arguments})
        except (OSError,ValueError,IndexError):continue
    return {'matches':matches,'scan_complete':True,'policy':'Exact owned hypridle processes; three session fields only. No process is started or stopped.'}


def weather_preview(argv):
    record={'argv':argv,'timeout_seconds':110}
    child=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True,
                           env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
    try:
        out,err=child.communicate(timeout=110)
    except BaseException as error:
        try:os.killpg(child.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:out,err=child.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            try:os.killpg(child.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            out,err=child.communicate()
        if not isinstance(error,subprocess.TimeoutExpired):raise
        record['timed_out']=True
    record.update(exit=child.returncode,stdout=out,stderr=err);return record


def weather_update_main(data):
    configure=lambda c,h:configure_weather(data,c,h)
    if len(sys.argv)>1:return main(data['config'],configure)
    home=Path.home().resolve(strict=True);root=home/'.config/hypr';blobs={}
    protected=keyboard_protected(home)
    for name in ['scripts/KeyboardLayout.sh','scripts/LockScreen.sh','hypridle.conf']:protected[name]=identity(root/name)
    report={'candidate':data['metadata']['candidate'],'purpose':'weather-cache-and-fixed-place-repair',
            'scope':data['config']['scope'],'protected_before':protected,'helper_before':{},'certification':'NOT_CERTIFIED'}
    try:
        cache_before=weather_cache_identities(home);report['cache_before_install']=cache_before
        for relative in data['metadata']['files']:
            path=home/relative;parents(home,path);raw,info=read_keyboard_helper(path)
            report['helper_before'][relative]=info;blobs['helper-before/'+path.name]=raw
        output,errors=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):status=main(data['config'],configure)
        report.update(installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue())
        report['cache_after_install']=weather_cache_identities(home)
        report['cache_preserved_during_install']=cache_before==report['cache_after_install']
        if status==0:
            path=root/'UserConfigs/Weather.json';raw,info=read_keyboard_helper(path)
            report['place_preferences']={'identity':info,'place':json.loads(raw)['place']}
            environment_place=os.environ.get('WEATHER_PLACE') or os.environ.get('WEATHER_CITY')
            report['fixed_place_overridden']=('WEATHER_LAT' in os.environ or 'WEATHER_LON' in os.environ
                or bool(environment_place and environment_place.strip()!=report['place_preferences']['place']))
            report['installed_helpers']={}
            with tempfile.TemporaryDirectory(prefix='weather-preview-') as temporary:
                stage=Path(temporary)
                for relative,item in data['metadata']['files'].items():
                    path=home/relative;parents(home,path);raw,info=read_keyboard_helper(path)
                    allowed={digest(base64.b64decode(v,validate=True)) for v in item['variants'].values()}
                    if info['sha256'] not in allowed:raise ValueError('Weather helper changed; not invoked')
                    target=stage/path.name;target.write_bytes(raw);target.chmod(0o600);report['installed_helpers'][relative]=info
                print('Weather scripts installed. Looking up the saved place with your existing providers/cache…',flush=True)
                report['preview']=weather_preview(['bash',str(stage/'WeatherWrap.sh')])
            try:
                value=json.loads(report['preview']['stdout'])
                if report['preview']['exit']!=0 or not isinstance(value,dict) or not all(isinstance(value.get(k),str) for k in ['text','alt','tooltip']) or value.get('class')=='unavailable':raise ValueError('Weather preview unavailable')
                report['weather_output']=value
            except (ValueError,TypeError):status=3
            report['cache_after_preview']=weather_cache_identities(home)
            report['hypridle_context']=owned_hypridle_context()
            report['configerrors']=bounded_probe(['hyprctl','configerrors'])
            if report['configerrors'].get('exit')!=0 or report['configerrors'].get('stdout','').strip():status=3
            if not report['cache_preserved_during_install']:status=3
            if report['fixed_place_overridden']:status=3
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        report.setdefault('installation',{'status':'PRECHECK_STOPPED'});report['probe_error']=str(error);status=1
    after=keyboard_protected(home)
    for name in ['scripts/KeyboardLayout.sh','scripts/LockScreen.sh','hypridle.conf']:after[name]=identity(root/name)
    report['protected_after']=after;report['protected_preserved']=protected==after
    if not report['protected_preserved']:status=3
    transaction=report['installation'].get('transaction')
    if transaction:report['file_journal']=json.loads((Path(transaction)/'journal.json').read_text())
    if 'installed_helpers' in report:
        expected=dict(report['installed_helpers'])
        for row in report.get('file_journal',{}).get('rows',[]):
            relative=str(Path(row['path']).relative_to(home))
            if relative in expected:expected[relative]=row['before']
        report['helper_capture_consistent']=expected==report['helper_before']
        if not report['helper_capture_consistent']:status=3
    state=home/'.local/state/gup-r7';parents(home,state);state.mkdir(parents=True,exist_ok=True)
    out=Path(tempfile.mkdtemp(prefix='weather-review-',dir=state))
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    archive=out/(out.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps({k:report[k] for k in ['installation','diagnostic','probe_error','place_preferences','weather_output','cache_preserved_during_install','protected_preserved'] if k in report},indent=2))
    print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()));return status
