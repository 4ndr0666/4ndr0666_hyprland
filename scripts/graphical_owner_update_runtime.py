"""Receiving update: file-only transaction followed only by --check observation."""
import contextlib


def graphical_owner_source(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_nlink!=1 or before.st_size>262144:raise ValueError('Untrusted initializer source preserved')
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Initializer source changed during capture')
    return raw


def graphical_owner_select(data,config,home):
    selected=select_idle_startup(data['metadata'],config,home)
    names=['.config/hypr/configs/Startup_Apps.lua','.config/hypr/UserConfigs/Startup_Apps.lua','.config/hypr/initial-boot.sh','.config/hypr/UserConfigs/UserKeybinds.lua','.config/hypr/scripts/IdleSession.py','.config/hypr/hypridle.conf','.config/hypr/monitors.lua','.config/hypr/workspaces.lua','.config/waybar/Modules','.config/waybar/ModulesCustom','.config/hypr/UserScripts/NetworkBackend.py']
    for name in names:
        parents(home,home/name);selected['anchors'][name]=identity(home/name)
    data['_selected']=selected
    return selected


def graphical_owner_main(data):
    def select(config,home):return graphical_owner_select(data,config,home)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);blobs={};name='.config/hypr/UserScripts/4ndr0init.sh'
    try:
        parents(home,home/name);blobs['before/4ndr0init.sh']=graphical_owner_source(home/name)
    except (OSError,ValueError):pass  # Shared selector still refuses before any write.
    output,errors=io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):code=main(data['config'],select)
    report=dict(candidate=data['metadata']['candidate'],installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue(),scope=data['config']['scope'],certification='NOT_CERTIFIED')
    if code==0:
        try:
            raw=graphical_owner_source(home/name);payload=json.loads(base64.b64decode(data['_selected']['payload']))
            if digest(raw)!=payload[name]['sha256']:raise ValueError('Installed initializer changed; preserve and inspect')
            blobs['installed/4ndr0init.sh']=raw;report['installed']=identity(home/name)
            report['protected_before']=data['_selected']['anchors'];report['protected_after']={key:identity(home/key) for key in report['protected_before']}
            report['protected_preserved']=report['protected_before']==report['protected_after']
            if not report['protected_preserved']:code=3
            transaction=report['installation'].get('transaction')
            if transaction:report['file_journal']=json.loads((Path(transaction)/'journal.json').read_text())
            argv=['bash',str(home/name),'--check']
            try:
                p=subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=35)
                report['ownership_check']={'argv':argv,'exit':p.returncode,'stdout':p.stdout[:65536],'stderr':p.stderr[:65536]}
                if len(p.stdout)>65536 or len(p.stderr)>65536:report['ownership_check']['truncated']=True;code=3
                elif p.returncode==0:report['ownership_check']['observed']=json.loads(p.stdout)
            except (OSError,ValueError,subprocess.TimeoutExpired) as error:report['ownership_check']={'argv':argv,'error':str(error)}
            report['runtime']='DEFAULT_STARTUP_NOT_EXECUTED;NEXT_SESSION_ACCEPTANCE_PENDING'
        except (OSError,ValueError) as error:report['postcheck_error']=str(error);code=3
    state=home/'.local/state/gup-r7';parents(home,state/'receipt');state.mkdir(parents=True,exist_ok=True)
    directory=Path(tempfile.mkdtemp(prefix='startup-owner-review-',dir=state));archive=directory/(directory.name+'.tar.gz')
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(digest(raw)+'  '+key+'\n' for key,raw in blobs.items()).encode()
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for key,raw in blobs.items():
            item=tarfile.TarInfo(key);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps(report['installation'],indent=2));print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()))
    return code
