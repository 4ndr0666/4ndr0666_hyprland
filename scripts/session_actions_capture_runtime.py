"""Read-only live binding/menu evidence. Never triggers lock/logout or compositor eval."""

FILES=['.config/hypr/hyprland.lua','.config/hypr/configs/Keybinds.lua',
       '.config/hypr/UserConfigs/UserKeybinds.lua','.config/hypr/configs/SystemSettings.lua',
       '.config/hypr/UserConfigs/UserSettings.lua','.config/hypr/configs/ENVariables.lua',
       '.config/hypr/UserConfigs/ENVariables.lua','.config/hypr/configs/Startup_Apps.lua',
       '.config/hypr/UserConfigs/Startup_Apps.lua','.config/hypr/UserScripts/4ndr0init.sh',
       '.config/hypr/scripts/LockScreen.sh','.config/hypr/scripts/Wlogout.sh',
       '.config/hypr/scripts/IdleSession.py','.config/hypr/hypridle.conf',
       '.config/wlogout/layout','.config/wlogout/style.css',
       '.config/waybar/Modules','.config/waybar/ModulesCustom']
READS=[['configerrors'],['version'],['-j','binds'],['-j','devices'],['-j','monitors']]


def compositor_identity(pid):
    if type(pid) is not int or pid<=0:raise ValueError('Invalid compositor PID')
    path=Path('/proc')/str(pid)
    if path.stat().st_uid!=os.getuid() or (path/'comm').read_text().strip()!='Hyprland':raise ValueError('Instance is not an owned Hyprland process')
    fields=(path/'stat').read_text().rsplit(')',1)[1].split()
    if fields[0] in ['Z','X']:raise ValueError('Compositor is no longer live')
    return fields[19]


def select_instance(rows,signature):
    if not isinstance(rows,list) or len(rows)>16:raise ValueError('Invalid/oversized instances array')
    candidates=[]
    for row in rows:
        if not isinstance(row,dict):continue
        name=row.get('instance')
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,240}',name):continue
        try:stamp=compositor_identity(row.get('pid'))
        except (OSError,ValueError,IndexError):continue
        candidates.append(dict(instance=name,pid=row['pid'],start_ticks=stamp,wl_socket=row.get('wl_socket')))
    if signature:candidates=[row for row in candidates if row['instance']==signature]
    if len(candidates)!=1:raise ValueError('No unique owned Hyprland instance; existing sessions preserved')
    return candidates[0]


def ipc_read(instance,args):
    if args not in READS:raise ValueError('Only whitelisted read-only IPC queries are allowed')
    if compositor_identity(instance['pid'])!=instance['start_ticks']:raise ValueError('Compositor identity changed; no query sent')
    return query(['hyprctl','-i',instance['instance'],*args])


def popup_processes():
    result=[];count=0;deadline=time.monotonic()+3
    for path in Path('/proc').iterdir():
        if not path.name.isdecimal():continue
        count+=1
        if count>8192 or time.monotonic()>deadline:return dict(matches=result,scan_complete=False)
        try:
            if path.stat().st_uid!=os.getuid():continue
            name=(path/'comm').read_text().strip()
            if name not in ['wlogout','hyprlock']:continue
            before=(path/'stat').read_text().rsplit(')',1)[1].split()
            if before[0] in ['Z','X']:continue
            with (path/'cmdline').open('rb') as f:raw=f.read(65537)
            if len(raw)>65536:raise ValueError('Popup arguments exceed capture bound')
            with (path/'environ').open('rb') as f:data=f.read(65537)
            if len(data)>65536:raise ValueError('Popup environment exceeds capture bound')
            env=dict(v.split(b'=',1) for v in data.split(b'\0') if b'=' in v)
            after=(path/'stat').read_text().rsplit(')',1)[1].split()
            if before[19]!=after[19]:continue
            result.append(dict(pid=int(path.name),name=name,start_ticks=before[19],argv=[v.decode(errors='replace') for v in raw.split(b'\0') if v],session_environment={k:env.get(k.encode(),b'').decode(errors='replace') for k in ['HYPRLAND_INSTANCE_SIGNATURE','WAYLAND_DISPLAY','XDG_SESSION_ID']}))
        except FileNotFoundError:continue
        except (OSError,ValueError,IndexError) as error:result.append(dict(pid=int(path.name),error=str(error)))
    return dict(matches=result,scan_complete=True)


def collect_actions():
    if os.geteuid()==0:raise ValueError('Run as the normal desktop user, without sudo')
    home=Path.home().resolve(strict=True);blobs={};report=dict(schema_version=1,purpose='hyprland-lock-logout-binding-review',collector_sha256=sha(Path(__file__).read_bytes()),sources={},commands=[],calling_context={k:os.environ.get(k,'') for k in ['HYPRLAND_INSTANCE_SIGNATURE','WAYLAND_DISPLAY','XDG_CURRENT_DESKTOP','XDG_SESSION_ID']},scope='Read files, owned process/session metadata and explicit-instance version/configerrors/binds/devices/monitors. No eval/dispatch, lock/logout, helper execution, reload, service/process control or package actions.',certification='NOT_CERTIFIED')
    for name in FILES:
        try:
            info,raw=owned_source(home/name);report['sources'][name]=info
            if raw is not None:blobs['source/'+name]=raw
        except (OSError,ValueError) as error:report['sources'][name]={'error':str(error)}
    report['idle_processes']=process_context();report['popup_processes']=popup_processes()
    instances=query(['hyprctl','-j','instances']);report['commands'].append(instances)
    try:
        if instances.get('exit')!=0 or instances.get('output_limit_exceeded'):raise ValueError('Instances query unavailable')
        chosen=select_instance(json.loads(instances['stdout']),os.environ.get('HYPRLAND_INSTANCE_SIGNATURE',''));report['selected_instance']=chosen
        for args in READS:
            try:report['commands'].append(ipc_read(chosen,args))
            except (OSError,ValueError,IndexError) as error:report['commands'].append(dict(args=args,error=str(error)))
    except (OSError,ValueError,IndexError) as error:report['instance_selection_error']=str(error)
    props=['Id','LoadState','ActiveState','SubState','MainPID','ControlGroup','UnitFileState','Restart']
    report['commands'].append(query(['systemctl','--user','show','--no-pager',*['--property='+p for p in props],'--','hypridle.service']))
    report['commands'].append(query(['loginctl','show-session','--no-pager','--property=Id','--property=User','--property=Type','--property=Class','--property=Active','--property=Desktop','--property=Leader','--','self']))
    report['providers']={name:bool(__import__('shutil').which(name)) for name in ['hyprctl','hypridle','hyprlock','wlogout','loginctl','systemctl']}
    unavailable=bool(report.get('instance_selection_error')) or any(row.get('exit')!=0 or row.get('timed_out') or row.get('error') or row.get('output_limit_exceeded') for row in report['commands'])
    report['status']='COLLECTED_WITH_UNAVAILABLE_QUERIES' if unavailable else 'COLLECTED'
    report['source_errors']={name:value['error'] for name,value in report['sources'].items() if 'error' in value}
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(sha(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    directory=output_directory(home,prefix='session-actions-review-');archive=directory/(directory.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;tar.addfile(item,io.BytesIO(raw))
    archive.chmod(0o600);print(report['status']);print('Return archive:',archive);print('SHA256:',sha(archive.read_bytes()))
    return 3 if unavailable else 0


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.parse_args()
    try:raise SystemExit(collect_actions())
    except (OSError,ValueError) as error:print('Read-only collection stopped: '+str(error),file=__import__('sys').stderr);raise SystemExit(2)
