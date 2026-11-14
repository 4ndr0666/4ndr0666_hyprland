"""Guarded personal-path repair selection and read-only receiving audit."""
import contextlib


def select_personal_config(metadata, config, home, inspect, check_parents):
    if os.geteuid()==0:
        raise ValueError('Run as the normal desktop user, without sudo')
    host=socket.gethostname()
    if host.split('.',1)[0] not in metadata['hosts']:
        raise ValueError('personal path update is for the reviewed desktop/Pi only')
    home=home.resolve(strict=True)
    loader=home/'.config/hypr/hyprland.lua';check_parents(home,loader);anchor=inspect(loader)
    if anchor.get('kind')!='file' or anchor.get('sha256') not in metadata['loaders']:
        raise ValueError('unreviewed personal Lua loader; preserved: '+str(loader))
    payload={}
    for name,entry in metadata['files'].items():
        path=home/name;check_parents(home,path);before=inspect(path)
        key=before.get('sha256') if before['kind']=='file' else before['kind']
        if key=='absent' and entry.get('optional'):
            continue
        if before['kind'] not in {'file','absent'} or key not in entry['variants']:
            raise ValueError('unreviewed personal file; preserved: '+str(path))
        encoded=entry['variants'][key];raw=base64.b64decode(encoded,validate=True)
        payload[name]={'data':encoded,'sha256':digest(raw),'before':{'kind':before['kind'],**({'sha256':before['sha256']} if before['kind']=='file' else {})},'mode':before.get('mode',0o755)}
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    return {**config,'host':host,'uid':os.getuid(),'machine':platform.machine(),'aliases':{},
            'anchors':{'.config/hypr/hyprland.lua':{'kind':'file','sha256':anchor['sha256']}},
            'payload':base64.b64encode(raw).decode(),'payload_sha256':digest(raw)}


def collect_personal_paths(metadata, result, home):
    """Inspect files/providers only; never run a user's helper, sudo or a service."""
    root=home/'.config/hypr'
    report={'candidate':metadata['candidate'],'host':socket.gethostname(),'uid':os.getuid(),
            'scope':'Read-only identities of supplied paths and external provider availability; no application launch or native acceptance inferred.',
            'files':{},'commands':{},'external_files':{}}
    names=set(metadata['capture_files'])|{n.removeprefix('.config/hypr/') for n in metadata['files']}
    for name in sorted(names):
        path=root/name
        try:
            value=identity(path)
            if path.exists() and not path.is_symlink():value['executable']=os.access(path,os.X_OK)
        except (OSError,ValueError) as error:value={'error':str(error)}
        report['files'][name]=value
    for command in metadata['external_commands']:
        report['commands'][command]=shutil.which(command)
    for name in metadata['external_files']:
        path=Path(name.replace('$HOME',str(home)))
        report['external_files'][name]={'exists':path.is_file(),'executable':os.access(path,os.X_OK)}
    # List additional actual paths without reading their potentially private data.
    known=set(names);extra=[];truncated=False
    for folder,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=[d for d in dirs if d!='.git' and not (Path(folder)/d).is_symlink()]
        for name in files:
            relative=str((Path(folder)/name).relative_to(root))
            if relative not in known:extra.append(relative)
            if len(extra)>=5000:truncated=True;break
        if truncated:break
    report['additional_paths']=sorted(extra);report['additional_paths_truncated']=truncated
    state=home/'.local/state/gup-r7';state.mkdir(exist_ok=True,parents=True)
    evidence=Path(tempfile.mkdtemp(prefix='personal-path-audit-',dir=state))
    (evidence/'providers.json').write_text(json.dumps(report,indent=2)+'\n')
    (evidence/'installation.json').write_text(json.dumps(result,indent=2)+'\n')
    if result.get('transaction'):
        # Copy only structured evidence; original user backups remain private.
        transaction=Path(result['transaction'])
        for name in ['result.json','journal.json']:
            (evidence/name).write_bytes((transaction/name).read_bytes())
    members=sorted(evidence.iterdir())
    (evidence/'SHA256SUMS').write_text(''.join(digest(p.read_bytes())+'  '+p.name+'\n' for p in members))
    members.append(evidence/'SHA256SUMS');archive=evidence.with_suffix('.tar.gz')
    with tarfile.open(archive,'w:gz') as tar:
        for path in members:
            raw=path.read_bytes();info=tarfile.TarInfo(evidence.name+'/'+path.name);info.size=len(raw);info.mode=0o600;info.mtime=0
            tar.addfile(info,io.BytesIO(raw))
    archive.chmod(0o600)
    return {'archive':str(archive),'sha256':digest(archive.read_bytes()),'scope':'READ_ONLY_PROVIDER_EVIDENCE; not runtime certification'}


def personal_main(metadata, config):
    if len(sys.argv)>1:
        return main(config,lambda c,h:select_personal_config(metadata,c,h,identity,parents))
    output=io.StringIO()
    with contextlib.redirect_stdout(output):
        status=main(config,lambda c,h:select_personal_config(metadata,c,h,identity,parents))
    raw=output.getvalue()
    if status!=0:
        print(raw,end='');return status
    result=json.loads(raw)
    try:
        result['personal_path_evidence']=collect_personal_paths(metadata,result,Path.home())
    except (OSError,ValueError) as error:
        result['audit_error']=str(error)
        result['audit_status']='INCOMPLETE; retain the installation transaction shown'
        status=3
    print(json.dumps(result,indent=2));return status
