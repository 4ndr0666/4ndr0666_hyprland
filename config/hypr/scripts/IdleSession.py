#!/usr/bin/env python3
"""Observe or ensure one idle owner; never stop daemons or administer services."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import time


def session():
    values={key:os.environ.get(key,'') for key in ['HYPRLAND_INSTANCE_SIGNATURE','WAYLAND_DISPLAY']}
    if any(not value or len(value)>256 or any(ord(c)<32 for c in value) for value in values.values()):
        raise ValueError('Run inside the intended Hyprland session; no session was selected.')
    return values


def processes(context):
    found=[];deadline=time.monotonic()+2;count=0
    for path in Path('/proc').iterdir():
        if not path.name.isdecimal():continue
        count+=1
        if count>8192 or time.monotonic()>deadline:raise ValueError('Process inventory incomplete.')
        try:
            if path.stat().st_uid!=os.getuid() or (path/'comm').read_text().strip()!='hypridle':continue
            fields=(path/'stat').read_text().rsplit(')',1)[1].split()
            if fields[0] in ['Z','X']:continue
            before=fields[19]
            with (path/'environ').open('rb') as stream:raw=stream.read(65537)
            if len(raw)>65536:raise ValueError('Idle environment exceeds capture limit.')
            env=dict(part.split(b'=',1) for part in raw.split(b'\0') if b'=' in part)
            if not all(env.get(k.encode())==v.encode() for k,v in context.items()):continue
            with (path/'cgroup').open('rb') as stream:raw_group=stream.read(16385)
            if len(raw_group)>16384:raise ValueError('Idle cgroup exceeds capture limit.')
            after=(path/'stat').read_text().rsplit(')',1)[1].split()[19]
            if before==after:found.append(dict(pid=int(path.name),start_ticks=int(before),cgroup=raw_group.decode()))
        except FileNotFoundError:continue
        except (PermissionError,IndexError) as error:raise ValueError('Idle process identity unreadable.') from error
    return found


def unit():
    # show is deliberately the only systemctl operation in this helper.
    argv=['systemctl','--user','show','--no-pager','--property=Id','--property=LoadState',
          '--property=ActiveState','--property=SubState','--property=MainPID',
          '--property=UnitFileState','--property=ControlGroup','--','hypridle.service']
    if not shutil.which('systemctl'):raise ValueError('systemctl unavailable; ownership is unknown, no daemon launched.')
    with tempfile.TemporaryFile() as output:
        try:p=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.DEVNULL,timeout=3)
        except subprocess.TimeoutExpired as error:raise ValueError('User-manager query timed out; no daemon launched.') from error
        if output.tell()>65536:raise ValueError('User-manager reply oversized; no daemon launched.')
        output.seek(0);text=output.read().decode('utf-8')
    properties={}
    for line in text.splitlines():
        key,sep,value=line.partition('=')
        if sep:
            if key in properties:raise ValueError('Duplicate unit property; no daemon launched.')
            properties[key]=value
    if properties.get('LoadState')=='not-found':return properties
    if p.returncode!=0 or properties.get('Id')!='hypridle.service' or properties.get('LoadState')!='loaded':
        raise ValueError('User-manager ownership unavailable or unit masked; no daemon launched.')
    if properties.get('ActiveState') not in ['active','inactive','activating','deactivating','failed','reloading']:
        raise ValueError('Unrecognized unit state; no daemon launched.')
    if not properties.get('MainPID','').isascii() or not properties.get('MainPID','').isdecimal():
        raise ValueError('Unit MainPID unavailable; no daemon launched.')
    return properties


def inventory(context):
    owner=unit();matches=processes(context)
    if len(matches)>1:return dict(state='DUPLICATE',pids=[v['pid'] for v in matches],owner=owner,reason='Multiple idle daemons in this compositor; no process or service was changed.')
    active=owner.get('ActiveState') in ['active','activating','reloading','deactivating']
    delegated=owner.get('UnitFileState') in ['enabled','enabled-runtime','linked','linked-runtime','static','indirect','alias','generated','transient']
    if active:
        if len(matches)==1 and owner.get('MainPID')==str(matches[0]['pid']) and any(line.split(':',2)[-1]==owner.get('ControlGroup') for line in matches[0]['cgroup'].splitlines()):
            return dict(state='RUNNING',ownership='user-service',pids=[matches[0]['pid']],owner=owner)
        return dict(state='MANAGED_UNCONFIRMED',owner=owner,reason='Existing unit is transitioning or belongs to another compositor; no duplicate was launched.')
    if delegated:return dict(state='MANAGED_PENDING',owner=owner,reason='Startup is delegated to the configured user unit; no direct daemon was launched.')
    if owner.get('LoadState')!='not-found' and owner.get('UnitFileState')!='disabled':
        raise ValueError('Unsupported service policy; no daemon launched.')
    if matches:return dict(state='RUNNING',ownership='direct-session',pids=[matches[0]['pid']],owner=owner)
    return dict(state='NOT_RUNNING',owner=owner)


def ensure(context):
    directory=Path(os.environ.get('XDG_RUNTIME_DIR',''))
    if not directory.is_absolute():raise ValueError('Private XDG_RUNTIME_DIR required for startup serialization.')
    info=directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError('Unsafe runtime directory; no daemon launched.')
    token=hashlib.sha256(json.dumps(context,sort_keys=True).encode()).hexdigest()[:24]
    fd=os.open(directory/('hypr-idle-start-'+token+'.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    with os.fdopen(fd,'rb') as lock:
        info=os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:
            raise ValueError('Unsafe startup lock; no daemon launched.')
        deadline=time.monotonic()+3
        while True:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>deadline:raise ValueError('Another startup check is in progress; no daemon launched.')
                time.sleep(.05)
        result=inventory(context)
        if result['state']!='NOT_RUNNING':return result
        config=Path(__file__).resolve().parent.parent/'hypridle.conf'
        info=config.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid():raise ValueError('Idle policy is not an owned regular file; no daemon launched.')
        executable=shutil.which('hypridle')
        if not executable:raise ValueError('hypridle is unavailable; no daemon launched.')
        child=subprocess.Popen([executable,'-c',str(config)],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True)
        # Confirm the actual session process appears; do not claim Wayland readiness.
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            if child.poll() is not None:raise ValueError('Direct idle daemon exited during startup (exit '+str(child.returncode)+').')
            try:matches=processes(context)
            except (OSError,ValueError) as error:
                return dict(state='START_UNCONFIRMED',pids=[child.pid],reason='Child was launched and retained; post-start inventory unavailable: '+str(error))
            if any(v['pid']==child.pid for v in matches):
                return dict(state='STARTED_PENDING',ownership='direct-session',pids=[child.pid],reason='Direct process observed; Wayland/lock behavior requires native acceptance.')
            time.sleep(.05)
        return dict(state='START_UNCONFIRMED',pids=[child.pid],reason='Started child not yet identifiable; retained without signaling it. Inspect before retrying.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['status','start'],help='status: read-only owner check; start: reuse unit/session owner or start only when no configured owner exists')
    args=parser.parse_args()
    try:
        context=session();result=ensure(context) if args.action=='start' else inventory(context)
        print(json.dumps(result));return 0 if result['state'] in ['RUNNING','NOT_RUNNING','STARTED_PENDING'] else 3
    except (OSError,ValueError,UnicodeError) as error:
        print(json.dumps(dict(state='UNAVAILABLE',reason=str(error))));return 3


if __name__=='__main__':raise SystemExit(main())
