#!/usr/bin/env python3
"""Transmission entry points and Waybar output for the current desktop user."""
import argparse
from contextlib import contextmanager
import fcntl
import html
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from urllib.parse import unquote_to_bytes, urlsplit
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from jsonc import Jsonc


def run(argv, timeout=5):
    return subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=timeout)


def notify(message):
    if shutil.which('notify-send'):
        try:
            run(['notify-send','--','Transmission',message],3)
        except (OSError,subprocess.SubprocessError):
            pass


def remote(*args):
    authentication=['--authenv'] if os.environ.get('TR_AUTH') else []
    return run(['transmission-remote',*authentication,*args],4)


def ready():
    try:
        return remote('--session-info').returncode==0
    except (OSError, subprocess.TimeoutExpired):
        return False


def processes():
    found=[]
    for path in Path('/proc').iterdir():
        if not path.name.isdecimal():
            continue
        try:
            if Path(os.readlink(path/'exe')).name.removesuffix(' (deleted)')=='transmission-daemon':
                found.append(int(path.name))
        except OSError:
            pass
    return found


def unit(active=False):
    if not shutil.which('systemctl'):
        return None
    for name in ('transmission.service','transmission-daemon.service'):
        p=run(['systemctl','--user','show',name,'--property=LoadState','--property=ActiveState','--no-pager'])
        if p.returncode==0 and 'LoadState=loaded' in p.stdout.splitlines() and (not active or 'ActiveState=active' in p.stdout.splitlines()):
            return name
    return None


@contextmanager
def lifecycle():
    path=Path(os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state')/'4ndr0-transmission'
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise ValueError('Transmission state directory must be private and owned by you')
    fd=os.open(path/'lifecycle.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+b') as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Invalid Transmission lock')
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield


def ensure():
    if ready():
        return
    if processes():
        raise ValueError('Transmission is running but local RPC is unavailable. Check its RPC/authentication settings.')
    service=unit()
    if service:
        p=run(['systemctl','--user','start',service],20)
    else:
        p=run(['transmission-daemon'],20)
    if p.returncode:
        raise ValueError('Transmission startup failed. Inspect its service or daemon log.')
    until=time.monotonic()+15
    while time.monotonic()<until:
        if ready():
            return
        time.sleep(.2)
    raise ValueError('Transmission started but its local RPC did not become ready.')


def menu(question):
    if shutil.which('dmenu'):
        argv=['dmenu','-i','-p',question]
    elif shutil.which('wofi'):
        argv=['wofi','--dmenu','--prompt',question]
    else:
        argv=['rofi','-dmenu','-p',question]
    p=subprocess.run(argv,input='No\nYes\n',text=True,capture_output=True)
    if p.returncode==1:
        return False
    if p.returncode:
        raise ValueError('The confirmation menu failed')
    return p.stdout.strip()=='Yes'


def toggle():
    with lifecycle():
        active=ready()
        if not menu('Stop Transmission?' if active else 'Start Transmission?'):
            return 0
        if not active:
            ensure()
            notify('Transmission is ready.')
        else:
            service=unit(active=True)
            p=run(['systemctl','--user','stop',service],20) if service else remote('--exit')
            if p.returncode:
                raise ValueError('Transmission refused the stop request.')
            until=time.monotonic()+10
            while time.monotonic()<until and ready():
                time.sleep(.2)
            if ready():
                raise ValueError('Transmission RPC is still available after the stop request.')
            notify('Transmission stopped.')
    refresh()
    return 0


def torrent(value):
    parts=urlsplit(value)
    if parts.scheme in ('magnet','http','https'):
        if any(ord(c)<32 or ord(c)==127 for c in value) or not value:
            raise ValueError('Invalid torrent URI')
        if parts.scheme!='magnet' and not parts.hostname:
            raise ValueError('Torrent URL is missing its host')
        return value
    if parts.scheme=='file':
        if parts.netloc not in ('','localhost') or parts.query or parts.fragment:
            raise ValueError('Expected a local torrent file URI')
        value=os.fsdecode(unquote_to_bytes(parts.path))
    elif parts.scheme:
        raise ValueError('Unsupported torrent URI scheme')
    path=Path(value).resolve(strict=True)
    if not path.is_file():
        raise ValueError('Torrent input must be a regular file')
    return str(path)


def add(values):
    inputs=[torrent(value) for value in values]
    with lifecycle():
        ensure()
        accepted=0
        for value in inputs:
            try:
                p=remote('--add',value)
            except subprocess.TimeoutExpired:
                raise ValueError(f'Torrent submission outcome is unknown. Check Transmission before retrying. {accepted} earlier input(s) accepted.')
            if p.returncode:
                raise ValueError(f'Transmission rejected input {accepted+1}. {accepted} earlier input(s) accepted.')
            accepted+=1
    notify(f'{accepted} torrent input(s) accepted.')
    refresh()
    return 0


def terminal():
    configured=os.environ.get('TERMINAL')
    if configured:
        prefix=shlex.split(configured)
        if not prefix or not shutil.which(prefix[0]):
            raise ValueError('The configured terminal is unavailable')
    else:
        prefix=next(([name] for name in ('kitty','foot','alacritty','wezterm','gnome-terminal','xterm') if shutil.which(name)),[])
        if not prefix:
            raise ValueError('A terminal application is required')
    sep=['--'] if Path(prefix[0]).name=='gnome-terminal' else ['-e']
    if Path(prefix[0]).name=='wezterm':
        sep=['start','--']
    return prefix+sep


def ui():
    if not shutil.which('stig'):
        raise ValueError('stig is unavailable')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        argv=terminal()+[sys.executable,str(ROOT/'manager.py'),'ui']
        os.execvp(argv[0],argv)
    with lifecycle():
        ensure()
    os.execvp('stig',['stig'])


def graph_has_module(config):
    pending=[config]
    seen=set()
    definition=False
    reference=False
    while pending:
        path=pending.pop().expanduser().resolve()
        if path in seen:
            continue
        seen.add(path)
        if len(seen)>64:
            return False
        raw=path.read_bytes()
        parsed=Jsonc(raw.decode(),allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
        for node in parsed.nodes:
            field=node['path']
            top=len(field)==1 or len(field)==2 and isinstance(field[0],int)
            if top and field[-1]=='custom/transmission':
                if not isinstance(node['value'],dict) or node['value'].get('signal')!=7:
                    return False
                definition=True
            if len(field)>1 and field[-2] in ('modules','modules-left','modules-center','modules-right') and node['value']=='custom/transmission':
                reference=True
            if top and field[-1]=='include':
                values=node['value'] if isinstance(node['value'],list) else [node['value']]
                for value in values:
                    if not isinstance(value,str):
                        return False
                    value=value.replace('$HOME',str(Path.home()))
                    expanded=Path(value).expanduser()
                    if not expanded.is_absolute():
                        expanded=path.parent/expanded
                    import glob
                    pending.extend(Path(p) for p in glob.glob(str(expanded)))
    return definition and reference


def refresh():
    # Signal only current-user Waybar instances whose loaded config owns this module.
    for path in Path('/proc').iterdir():
        fd=None
        try:
            if not path.name.isdecimal() or path.stat().st_uid!=os.getuid():
                continue
            fd=os.pidfd_open(int(path.name))
            if Path(os.readlink(path/'exe')).name.removesuffix(' (deleted)')!='waybar':
                continue
            args=[os.fsdecode(v) for v in (path/'cmdline').read_bytes().split(b'\0') if v]
            config=Path(os.environ.get('XDG_CONFIG_HOME') or Path.home()/'.config')/'waybar/config'
            if not config.exists():
                config=config.with_name('config.jsonc')
            for i,arg in enumerate(args):
                if arg in ('-c','--config') and i+1<len(args):
                    config=Path(args[i+1])
                elif arg.startswith('--config='):
                    config=Path(arg.partition('=')[2])
                elif arg.startswith('-c') and not arg.startswith('--') and len(arg)>2:
                    config=Path(arg[2:])
            if not config.is_absolute():
                config=(path/'cwd').resolve()/config
            if graph_has_module(config):
                signal.pidfd_send_signal(fd,signal.SIGRTMIN+7)
        except (OSError,ValueError,UnicodeError):
            continue
        finally:
            if fd is not None:
                os.close(fd)


def waybar():
    state='offline'
    tooltip='Transmission is unavailable'
    text='󰋌'
    try:
        if ready():
            p=remote('--list')
            if p.returncode==0:
                rows=[line for line in p.stdout.splitlines() if line.strip().split() and line.strip().split()[0].rstrip('*').isdigit()]
                state='active'
                text=f'󰋌 {len(rows)}'
                tooltip='Transmission\n'+p.stdout.strip()
    except (OSError,subprocess.SubprocessError):
        pass
    print(json.dumps(dict(text=text,tooltip=html.escape(tooltip),**{'class':state})))
    return 0


def peertube(url,quality):
    parts=urlsplit(url)
    if parts.scheme not in ('http','https') or not parts.hostname:
        raise ValueError('Expected a PeerTube HTTP(S) URL')
    identifier=parts.path.rstrip('/').rsplit('/',1)[-1]
    if not identifier or any(c not in '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_' for c in identifier):
        raise ValueError('Invalid PeerTube video identifier')
    origin=f'{parts.scheme}://{parts.netloc}'
    with urlopen(origin+'/api/v1/videos/'+identifier,timeout=15) as response:
        raw=response.read(4*1024*1024+1)
    if len(raw)>4*1024*1024:
        raise ValueError('PeerTube response exceeds 4 MiB')
    video=json.loads(raw)
    variants=list(video.get('files',[]))
    for playlist in video.get('streamingPlaylists',[]):
        variants.extend(playlist.get('files',[]))
    candidates=[file for file in variants if str(file.get('resolution',{}).get('id'))==quality and file.get('torrentUrl')]
    if not candidates:
        raise ValueError('No torrent variant matches that resolution')
    return add([candidates[0]['torrentUrl']])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('add')
    p.add_argument('inputs',nargs='+')
    sub.add_parser('ui')
    sub.add_parser('toggle')
    sub.add_parser('waybar')
    sub.add_parser('check')
    p=sub.add_parser('peertube')
    p.add_argument('url')
    p.add_argument('quality',choices=('360','480','720','1080'),default='1080',nargs='?')
    args=parser.parse_args()
    try:
        if args.action=='check':
            print(json.dumps(dict(rpc_ready=ready(),providers={name:bool(shutil.which(name)) for name in ('transmission-remote','transmission-daemon','stig','waybar')},daemon_pids=processes()),indent=2))
            return 0
        if args.action=='add':
            return add(args.inputs)
        if args.action=='ui':
            return ui()
        if args.action=='toggle':
            return toggle()
        if args.action=='waybar':
            return waybar()
        return peertube(args.url,args.quality)
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        message=str(error)
        print('Transmission: '+message,file=sys.stderr)
        notify(message)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
