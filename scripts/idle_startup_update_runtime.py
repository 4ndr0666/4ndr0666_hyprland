"""Guarded selection only. Shared installer owns backup/apply/rollback evidence."""


def select_idle_startup(metadata,config,home):
    if os.geteuid()==0:raise ValueError('Use the normal desktop user without sudo')
    if socket.gethostname().split('.',1)[0] not in metadata['hosts']:raise ValueError('Only the reviewed theworkpc target is supported by this personal update')
    home=home.resolve(strict=True)
    anchors={};payload={}
    if 'loaders' in metadata:
        name='.config/hypr/hyprland.lua'
        loader=home/name;parents(home,loader);seen=identity(loader)
        if seen.get('kind')!='file' or seen.get('sha256') not in metadata['loaders']:raise ValueError('Unreviewed Lua loader preserved')
        anchors[name]=seen
    for name,variants in metadata['files'].items():
        path=home/name;parents(home,path);before=identity(path)
        if before['kind']=='file':
            info=path.lstat()
            if info.st_uid!=os.getuid() or info.st_nlink!=1:raise ValueError('Foreign or linked destination preserved: '+str(path))
        key=before.get('sha256',before['kind'])
        if before['kind'] not in ['absent','file'] or key not in variants:raise ValueError('Unreviewed personal destination preserved: '+str(path))
        raw=base64.b64decode(variants[key],validate=True)
        creation_mode=metadata.get('creation_modes',{}).get(name,0o644)
        payload[name]=dict(data=variants[key],sha256=digest(raw),before=before,mode=before.get('mode',creation_mode))
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    return {**config,'aliases':{},'anchors':anchors,'host':socket.gethostname(),'uid':os.getuid(),'machine':platform.machine(),'payload':base64.b64encode(raw).decode(),'payload_sha256':digest(raw)}
