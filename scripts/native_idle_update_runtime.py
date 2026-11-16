"""Bounded receiver graph edits; existing shared installer supplies file recovery."""
import contextlib
import glob


def idle_source(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_nlink!=1 or before.st_size>262144:raise ValueError('Untrusted or oversized idle migration source: '+str(path))
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Idle source changed during read: '+str(path))
    return raw,dict(kind='file',sha256=digest(raw),mode=stat.S_IMODE(before.st_mode))


def select_native_idle(data,config,home):
    selected=select_idle_startup(data['metadata'],config,home);payload=json.loads(base64.b64decode(selected['payload']));home=home.resolve(strict=True)
    root=home/'.config/waybar';parents(home,root/'Modules')
    anchors=selected['anchors'];seen={};capture={};changes={};edges={};errors=[];total=0;native=0
    data['_capture']=capture;data['_changes']=changes;data['_anchors']=anchors
    data['_preflight_errors']=errors
    def visit(candidate,stack=()):
        nonlocal total,native
        if len(seen)>=256:raise ValueError('Waybar graph exceeds256 files')
        if not candidate.is_relative_to(root):raise ValueError('External Waybar include preserved; review required')
        if candidate.is_symlink():
            if candidate.lstat().st_uid!=os.getuid():raise ValueError('Foreign Waybar link preserved')
            anchors[str(candidate.relative_to(home))]=identity(candidate)
        path=candidate.resolve(strict=True)
        if not path.is_relative_to(root):raise ValueError('External Waybar link preserved; review required')
        parents(home,path)
        if path in stack:raise ValueError('Cyclic Waybar include graph preserved')
        if path in seen:return
        raw,before=idle_source(path);total+=len(raw)
        if total>4*1024*1024:raise ValueError('Waybar graph exceeds4MiB')
        name=str(path.relative_to(home))
        capture[name]=raw
        parsed=Jsonc(raw.decode(),allow_duplicate_unrelated=True,allow_terminal_root_comma=True);seen[path]=parsed;edges[path]=[]
        after,kinds=migrate_waybar(raw,data['metadata']['legacy_idle'])
        seen[path]=Jsonc(after.decode(),allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
        if after!=raw:
            payload[name]=dict(data=base64.b64encode(after).decode(),sha256=digest(after),before=before,mode=before['mode']);changes[name]=kinds
        else:anchors[name]=before
        for node in parsed.nodes:
            top=len(node['path'])==1 or len(node['path'])==2 and isinstance(node['path'][0],int)
            if top and isinstance(node['path'][-1],str) and node['path'][-1].split('#',1)[0]=='idle_inhibitor' and isinstance(node['value'],dict):native+=1
            if not top or node['path'][-1]!='include':continue
            includes=node['value'] if isinstance(node['value'],list) else [node['value']]
            for pattern in includes:
                if not isinstance(pattern,str):raise ValueError('Invalid Waybar include')
                pattern=pattern.replace('$HOME',str(home))
                if pattern.startswith('~/'):pattern=str(home/pattern[2:])
                if '$' in pattern:raise ValueError('Unsupported include environment variable preserved')
                include=Path(pattern)
                if not include.is_absolute():include=path.parent/include
                targets=sorted(glob.glob(str(include)))
                if not targets:raise ValueError('Missing Waybar include: '+str(include))
                for item in targets:
                    target=Path(item);visit(target,stack+(path,));edges[path].append(target.resolve(strict=True))
    if not (root/'Modules').exists():raise ValueError('Native Waybar Modules file missing; preserved')
    for name in data['metadata']['waybar_candidates']:
        target=root/name
        if target.exists() or target.is_symlink():
            try:visit(target)
            except (OSError,ValueError,UnicodeError) as error:errors.append({'path':str(target),'error':str(error)})
    if errors:raise ValueError('Waybar preflight issues: '+json.dumps(errors))
    if not native:raise ValueError('No native idle module found; no files applied')
    active=next((root/name for name in ['config','config.jsonc'] if (root/name).exists()),None)
    if active is None:raise ValueError('Default Waybar configuration is absent; preserved for review')
    closure=set()
    def collect(path):
        if path in closure:return
        closure.add(path)
        for child in edges.get(path,[]):collect(child)
    collect(active.resolve(strict=True))
    definitions=set();references=[]
    for path in closure:
        for node in seen[path].nodes:
            p=node['path'];value=node['value'];top=len(p)==1 or len(p)==2 and isinstance(p[0],int)
            if top and isinstance(p[-1],str) and p[-1].split('#',1)[0]=='idle_inhibitor' and isinstance(value,dict):definitions.add(p[-1])
            if isinstance(value,str) and len(p)>1 and p[-2] in ['modules','modules-left','modules-center','modules-right'] and value.split('#',1)[0]=='idle_inhibitor':references.append(value)
    if not references or any(name not in definitions and 'idle_inhibitor' not in definitions for name in references):raise ValueError('Active layout cannot resolve the configured native idle button; preserved')
    for name in ['hypridle.conf','UserConfigs/Startup_Apps.lua','UserScripts/4ndr0init.sh','scripts/LockScreen.sh','scripts/KeyboardLayout.sh']:
        target=home/'.config/hypr'/name;parents(home,target);anchors[str(target.relative_to(home))]=identity(target)
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    data['_active_graph']={'config':str(active),'files':[str(p) for p in sorted(closure)],'native_definitions':sorted(definitions),'native_references':references,
                           'unrelated_original_duplicate_fields':{str(path):parsed.duplicates for path,parsed in seen.items() if parsed.duplicates},
                           'unchanged_compatibility_syntax':{str(path):parsed.compatibility for path,parsed in seen.items() if parsed.compatibility}}
    return {**selected,'anchors':anchors,'payload':base64.b64encode(raw).decode(),'payload_sha256':digest(raw)}


def native_idle_main(data):
    def select(c,h):
        result=select_native_idle(data,c,h);data['_selected']=result;return result
    if len(sys.argv)>1:return main(data['config'],select)
    home=Path.home().resolve(strict=True);blobs={}
    for name in data['metadata']['files']:
        path=home/name
        try:
            parents(home,path)
            if path.exists() and not path.is_symlink():raw,_=idle_source(path);blobs['before/'+name]=raw
        except (OSError,ValueError):pass  # The selector must still reject unsafe inputs before any write.
    output,errors=io.StringIO(),io.StringIO()
    with contextlib.redirect_stdout(output),contextlib.redirect_stderr(errors):code=main(data['config'],select)
    report=dict(candidate=data['metadata']['candidate'],installation=json.loads(output.getvalue()) if output.getvalue().strip() else {'status':'PRECHECK_STOPPED'},diagnostic=errors.getvalue(),scope=data['config']['scope'],waybar_changes=data.get('_changes',{}),active_graph=data.get('_active_graph'),preflight_errors=data.get('_preflight_errors',[]),certification='NOT_CERTIFIED')
    for name,raw in data.get('_capture',{}).items():
        if code!=0 or name in report['waybar_changes']:blobs['before/'+name]=raw
    if code==0:
        try:
            expected=json.loads(base64.b64decode(data['_selected']['payload']));report['installed']={}
            for name,row in expected.items():
                raw,info=idle_source(home/name)
                if info['sha256']!=row['sha256']:raise ValueError('Installed idle file changed; preserve and inspect: '+name)
                report['installed'][name]=info;blobs['installed/'+name]=raw
            report['protected_preserved']=all(identity(home/name)==value for name,value in data['_anchors'].items())
            if not report['protected_preserved']:code=3
            transaction=report['installation'].get('transaction')
            if transaction:report['file_journal']=json.loads((Path(transaction)/'journal.json').read_text())
            report['runtime']='ACCEPTANCE_PENDING;existing daemons and bar process unchanged'
        except (OSError,ValueError) as error:
            report['postcheck_error']=str(error);code=3
    state=home/'.local/state/gup-r7';parents(home,state/'receipt');state.mkdir(parents=True,exist_ok=True)
    directory=Path(tempfile.mkdtemp(prefix='native-idle-review-',dir=state));archive=directory/(directory.name+'.tar.gz')
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(digest(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600)
    print(json.dumps(report['installation'],indent=2));print('Return archive:',archive);print('SHA256:',digest(archive.read_bytes()))
    return code
