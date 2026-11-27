#!/usr/bin/env python3
"""Read-only idle launch/unit ownership and caller-path capture; no service controls."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import resource
import signal
import socket
import stat
import subprocess
import tarfile
import tempfile
import time

FILES=['.config/hypr/hyprland.lua','.config/hypr/hypridle.conf',
       '.config/hypr/scripts/Hypridle.sh','.config/hypr/configs/Startup_Apps.lua',
       '.config/hypr/UserConfigs/Startup_Apps.lua','.config/hypr/UserScripts/4ndr0init.sh',
       '.config/waybar/ModulesCustom']
PROPERTIES=['Id','LoadState','ActiveState','SubState','MainPID','Leader','ControlGroup',
            'FragmentPath','SourcePath','UnitFileState','Restart','RestartUSec','KillMode','Type']


def sha(raw):return hashlib.sha256(raw).hexdigest()


def owned_source(path):
    try:info=path.lstat()
    except FileNotFoundError:return {'kind':'absent'},None
    if stat.S_ISLNK(info.st_mode):return {'kind':'symlink','target':os.readlink(path)},None
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_size>262144:raise ValueError('Source is not a bounded regular owner file')
        raw=stream.read(262145);after=os.fstat(stream.fileno())
    if len(raw)>262144 or (info.st_ino,info.st_size,info.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):raise ValueError('Source changed during capture')
    return {'kind':'file','mode':stat.S_IMODE(info.st_mode),'sha256':sha(raw)},raw


def infer_unit(cgroup):
    targets=set()
    for line in cgroup.splitlines():
        parts=line.split(':',2)
        if len(parts)!=3:continue
        components=parts[2].split('/')
        manager='user' if ('user@'+str(os.getuid())+'.service') in components else 'system'
        for unit in reversed(components):
            if re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_@.:\\-]{0,239}\.(service|scope)',unit) and not unit.startswith(('user@','user-')):
                targets.add((manager,unit));break
    return sorted(targets)


def process_context():
    matches=[];count=0;deadline=time.monotonic()+5
    for path in Path('/proc').iterdir():
        if not path.name.isdecimal():continue
        count+=1
        if count>8192 or time.monotonic()>deadline:return {'matches':matches,'scan_complete':False}
        try:
            if path.stat().st_uid!=os.getuid() or (path/'comm').read_text().strip()!='hypridle':continue
            fields=(path/'stat').read_text().rsplit(')',1)[1].split()
            with (path/'cgroup').open('rb') as stream:cgroup=stream.read(8192).decode(errors='replace')
            with (path/'environ').open('rb') as stream:raw=stream.read(65536)
            environment={}
            for field in raw.split(b'\0'):
                key,sep,value=field.partition(b'=');key=key.decode(errors='replace')
                if sep and key in ['HYPRLAND_INSTANCE_SIGNATURE','WAYLAND_DISPLAY','XDG_SESSION_ID']:environment[key]=value.decode(errors='replace')
            after=(path/'stat').read_text().rsplit(')',1)[1].split()
            if fields[19]!=after[19]:continue
            matches.append({'pid':int(path.name),'parent_pid':int(fields[1]),'process_group':int(fields[2]),
                            'session_id':int(fields[3]),'start_ticks':int(fields[19]),'cgroup':cgroup,
                            'session_environment':environment,'unit_candidates':infer_unit(cgroup)})
        except (OSError,ValueError,IndexError):continue
    return {'matches':sorted(matches,key=lambda p:p['pid']),'scan_complete':True,
            'policy':'Exact owned hypridle only; no signal or control action. Unit candidates do not prove launch authority until MainPID/Leader/ControlGroup are reconciled.'}


def stop_owned(child):
    if child.returncode is not None:return
    try:os.killpg(child.pid,signal.SIGTERM)
    except ProcessLookupError:pass
    try:child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        child.wait(timeout=2)


def query(argv):
    record={'argv':argv,'timeout_seconds':5,'output_limit_bytes':1048576}
    with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
        try:child=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=output,stderr=errors,start_new_session=True,preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(1048576,1048576)))
        except OSError as error:record['error']=str(error);return record
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:record['timed_out']=True;stop_owned(child)
        except BaseException:stop_owned(child);raise
        total=os.fstat(output.fileno()).st_size+os.fstat(errors.fileno()).st_size
        if total>1048576 or child.returncode==-signal.SIGXFSZ:record['output_limit_exceeded']=True
        output.seek(0);errors.seek(0);out=output.read(1048576);err=errors.read(1048576-len(out))
        record.update(exit=child.returncode,stdout=out.decode(errors='replace'),stderr=err.decode(errors='replace'),stdout_sha256=sha(out),stderr_sha256=sha(err))
    return record


def output_directory(home,prefix='idle-origin-review-'):
    path=home
    for part in ['.local','state','gup-r7']:
        path=path/part
        try:path.mkdir(mode=0o700)
        except FileExistsError:pass
        info=path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o022:raise ValueError('Untrusted evidence directory')
    return Path(tempfile.mkdtemp(prefix=prefix,dir=path))


def collect():
    home=Path.home().resolve(strict=True);blobs={};report={'schema_version':1,'purpose':'read-only-idle-origin-review',
        'host':socket.gethostname(),'uid':os.getuid(),'collector_sha256':sha(Path(__file__).read_bytes()),
        'scope':'Read source files, exact owned process/session/cgroup metadata and whitelisted systemctl show properties. No install, daemon signal/control, locking, reload or package action.',
        'sources':{},'commands':[],'certification':'NOT_CERTIFIED'}
    for relative in FILES:
        try:
            info,raw=owned_source(home/relative);report['sources'][relative]=info
            if raw is not None:blobs['source/'+relative]=raw
        except (OSError,ValueError) as error:report['sources'][relative]={'error':str(error)}
    report['processes']=process_context();targets={('user','hypridle.service')}
    for item in report['processes']['matches']:targets.update(tuple(v) for v in item['unit_candidates'])
    report['unit_candidates_truncated']=len(targets)>8;report['units']=[]
    for manager,unit in sorted(targets)[:8]:
        argv=['systemctl']+(['--user'] if manager=='user' else [])+['show','--no-pager']+['--property='+p for p in PROPERTIES]+['--',unit]
        record=query(argv);properties={}
        for line in record.get('stdout','').splitlines():
            key,sep,value=line.partition('=')
            if sep and key in PROPERTIES:properties[key]=value
        if record.get('exit')==0 and not all(properties.get(key) for key in ['Id','LoadState']):record['schema_error']='Unit identity/load state missing from successful show'
        for key in ['MainPID','Leader']:
            if properties.get(key) and not (properties[key].isascii() and properties[key].isdecimal()):record['schema_error']='Invalid PID property'
        observation='NOT_FOUND' if properties.get('LoadState')=='not-found' else 'READABLE' if record.get('exit')==0 and not record.get('schema_error') else 'QUERY_UNAVAILABLE'
        report['units'].append({'manager':manager,'unit':unit,'properties':properties,'query':record,'observation':observation})
    for argv in [['hyprctl','version'],['hyprctl','-j','instances'],['hyprctl','configerrors']]:report['commands'].append(query(argv))
    for c in report['commands']:
        if c['argv'][-1]=='instances' and c.get('exit')==0:
            try:
                if not isinstance(json.loads(c.get('stdout','')),list):raise ValueError('Expected instances array')
            except ValueError as error:c['schema_error']=str(error)
        if c['argv'][-1]=='configerrors' and c.get('stdout','').strip():c['schema_error']='Configuration errors present'
    unavailable=(any(c.get('timed_out') or c.get('error') or c.get('schema_error') or c.get('output_limit_exceeded') for c in report['commands']+[u['query'] for u in report['units']])
                 or any(c.get('exit')!=0 for c in report['commands']) or any(u['observation']=='QUERY_UNAVAILABLE' for u in report['units'])
                 or report['unit_candidates_truncated'] or not report['processes']['scan_complete'])
    # Nonzero show can be a truthful not-found/manager-unavailable observation.
    report['status']='COLLECTED_WITH_UNAVAILABLE_QUERIES' if unavailable else 'COLLECTED'
    blobs['report.json']=(json.dumps(report,indent=2)+'\n').encode();blobs['SHA256SUMS']=''.join(sha(raw)+'  '+name+'\n' for name,raw in blobs.items()).encode()
    directory=output_directory(home);archive=directory/(directory.name+'.tar.gz')
    with archive.open('xb') as stream,tarfile.open(fileobj=stream,mode='w:gz') as tar:
        for name,raw in blobs.items():
            info=tarfile.TarInfo(name);info.size=len(raw);info.mode=0o600;tar.addfile(info,io.BytesIO(raw))
    archive.chmod(0o600)
    print(report['status']);print('Return archive:',archive);print('SHA256:',sha(archive.read_bytes()))
    return 3 if unavailable else 0


def interrupted(*_):raise KeyboardInterrupt('Idle origin collection interrupted')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.parse_args();signal.signal(signal.SIGTERM,interrupted)
    try:raise SystemExit(collect())
    except KeyboardInterrupt:print('Collection cancelled; existing processes and configuration were not controlled.',file=__import__('sys').stderr);raise SystemExit(130)
    except (OSError,ValueError) as error:print('Collection stopped: '+str(error),file=__import__('sys').stderr);raise SystemExit(2)
