"""Shared exact-input file-only update receipt; never executes graphical helpers."""
import contextlib


def repair_source(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_nlink!=1 or before.st_size>262144:raise ValueError('Untrusted repair source preserved: '+str(path))
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Repair source changed during capture')
    return raw


def file_repair_select(data,config,home):
    selected=select_idle_startup(data['metadata'],config,home)
    for name in data['metadata']['files']:
        if data['metadata'].get('executable') or name in data['metadata'].get('executable_paths',[]):
            observed=identity(home/name)
            mode=data['metadata'].get('creation_modes',{}).get(name,0) if observed['kind']=='absent' else observed.get('mode',0)
            if not mode&0o100:raise ValueError('Non-executable user script preserved: '+name)
    for name in data['metadata']['protected']:
        parents(home,home/name);selected['anchors'][name]=identity(home/name)
    data['_selected']=selected
    return selected


def file_repair_main(data, prepare=None):
    def select(config,home):
        if prepare is not None:
            prepare(data, home)
        return file_repair_select(data,config,home)
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);blobs={}
    private = set(data['metadata'].get('receipt_hash_only', ()))
    for name in data['metadata']['files']:
        if name in private:
            continue
        try:parents(home,home/name);blobs['before/'+name]=repair_source(home/name)
        except (OSError,ValueError):pass  # Selector still refuses unknown/unsafe input before writes.
    output,errors=io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):code=main(data['config'],select)
    report=dict(candidate=data['metadata']['candidate'],installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue(),scope=data['config']['scope'],certification='NOT_CERTIFIED')
    if code==0:
        try:
            payload=json.loads(base64.b64decode(data['_selected']['payload']));report['installed']={}
            for name,row in payload.items():
                raw=repair_source(home/name)
                if digest(raw)!=row['sha256']:raise ValueError('Installed repair source changed: '+name)
                if name not in private:
                    blobs['installed/'+name]=raw
                report['installed'][name]=identity(home/name)
            report['protected_before']=data['_selected']['anchors'];report['protected_after']={name:identity(home/name) for name in report['protected_before']}
            report['protected_preserved']=report['protected_before']==report['protected_after']
            if not report['protected_preserved']:code=3
            transaction=report['installation'].get('transaction')
            if transaction:report['file_journal']=json.loads((Path(transaction)/'journal.json').read_text())
            report['providers']={name:bool(shutil.which(name)) for name in data['metadata'].get('providers',[])}
            report['runtime']='NOT_EXECUTED;GRAPHICAL_ACCEPTANCE_PENDING'
        except (OSError,ValueError) as error:report['postcheck_error']=str(error);code=3
    state=home/'.local/state/gup-r7';parents(home,state/'receipt');state.mkdir(parents=True,exist_ok=True)
    directory=Path(tempfile.mkdtemp(prefix=data['metadata']['receipt_prefix'],dir=state));archive=directory/(directory.name+'.tar.gz')
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps(report['installation'],indent=2));print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()))
    return code
