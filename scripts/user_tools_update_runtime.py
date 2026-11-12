"""Embedded user-local Hyprland utility update; packages are a separate operation."""
import argparse
import ast
import base64
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identity(path):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return {'kind': 'absent'}
    if stat.S_ISLNK(st.st_mode):
        return {'kind': 'symlink', 'target': os.readlink(path)}
    if stat.S_ISREG(st.st_mode):
        if st.st_size > 8*1024*1024:
            raise ValueError(f'oversized destination preserved: {path}')
        return {'kind': 'file', 'sha256': digest(path.read_bytes()), 'mode': stat.S_IMODE(st.st_mode)}
    raise ValueError(f'non-regular destination preserved: {path}')


def matches(actual, expected):
    return all(actual.get(key) == value for key, value in expected.items())


def save(path, data):
    encoded = (json.dumps(data, indent=2, sort_keys=True)+'\n').encode()
    fd, temporary = tempfile.mkstemp(prefix='.journal-', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(encoded);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        Path(temporary).unlink(missing_ok=True)


def parents(home, target):
    if not target.is_relative_to(home):
        raise ValueError('destination escapes home')
    current=home
    for part in target.parent.relative_to(home).parts:
        current=current/part
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            raise ValueError(f'non-directory/symlink parent preserved: {current}')


def atomic_file(path, data, mode, exclusive=False):
    fd,name=tempfile.mkstemp(prefix='.hypr-tool-',dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        temporary.chmod(mode)
        if exclusive:
            os.link(temporary,path)
        else:
            os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


def missing_dependencies(config=None):
    config={} if config is None else config
    commands=config.get('required_commands',['bash','kitty','lf','mpv','wofi','notify-send'])
    missing=[name for name in commands if not shutil.which(name)]
    import importlib.util
    if config.get('require_prompt_toolkit',True) and importlib.util.find_spec('prompt_toolkit') is None:
        missing.append('python-prompt_toolkit')
    return missing


def dependency_argv(missing):
    mapping={'notify-send':'libnotify'}
    packages=sorted({mapping.get(name,name) for name in missing})
    return ['sudo','pacman','-Syu','--needed',*packages]


def prepare(config, home):
    if os.geteuid()==0:
        raise ValueError('Run as the normal desktop user, without sudo')
    if os.getuid()!=config['uid'] or socket.gethostname()!=config['host'] or platform.machine()!=config['machine']:
        raise ValueError('target host/architecture/user differs from the captured baseline')
    data=base64.b64decode(config['payload'],validate=True)
    if digest(data)!=config['payload_sha256']:
        raise ValueError('embedded payload integrity failure')
    decoded=json.loads(data)
    plan=[]
    for name, pinned in config['anchors'].items():
        path=home/name;parents(home,path)
        if not matches(identity(path),pinned):
            raise ValueError(f'unchanged runtime anchor differs; preserved: {path}')
    for name,row in decoded.items():
        if Path(name).is_absolute() or any(part in {'', '.', '..'} for part in name.split('/')):
            raise ValueError('noncanonical payload destination')
        path=home/name;parents(home,path)
        current=identity(path)
        if current['kind']!='absent' and path.lstat().st_uid!=os.getuid():
            raise ValueError(f'non-user-owned destination preserved: {path}')
        if current['kind']=='file' and path.lstat().st_nlink!=1:
            raise ValueError(f'hardlinked destination needs explicit review; preserved: {path}')
        payload=base64.b64decode(row['data'],validate=True)
        if digest(payload)!=row['sha256']:
            raise ValueError('payload file SHA256 mismatch')
        mode=current.get('mode',row['mode']) if row['before']['kind']=='file' else row['mode']
        after={'kind':'file','sha256':row['sha256'],'mode':mode}
        if not matches(current,after) and not matches(current,row['before']):
            raise ValueError(f'destination changed; preserved: {path}')
        if name.endswith('.py') or name.endswith('/4ndr0pac'):
            ast.parse(payload,filename=name)
        if name.endswith('.sh') or name.endswith('/wl-media'):
            p=subprocess.run(['bash','-n'],input=payload,capture_output=True,timeout=15)
            if p.returncode:raise ValueError(f'Bash payload syntax failure: {name}')
        plan.append({'path':str(path),'before':current,'after':after,'data':row['data'],'state':'prepared'})
    for alias,relative in config['aliases'].items():
        path=home/'.local/bin'/alias;parents(home,path)
        current=identity(path);after={'kind':'symlink','target':str(home/relative)}
        if current['kind']!='absent' and current!=after:
            raise ValueError(f'existing user command differs; preserved: {path}')
        plan.append({'path':str(path),'before':current,'after':after,'state':'prepared'})
    return plan


def restore(journal_path):
    journal=json.loads(journal_path.read_text())
    home=Path(journal['home']).resolve()
    if os.getuid()!=journal['uid']:
        raise ValueError('recovery belongs to a different user')
    rows=journal['rows']
    # Validate the whole recovery before making changes. Pending intents can be
    # either before or after; never blindly restore over a later user edit.
    for row in rows:
        path=Path(row['path']);parents(home,path)
        actual=identity(path)
        if actual!=row['before'] and actual!=row['after']:
            raise ValueError(f'rollback destination changed; preserved: {path}')
        if row['before']['kind']=='file':
            if Path(row['backup']).name!=row['backup'] or not row['backup'].startswith('before-'):
                raise ValueError('invalid backup reference')
            backup=journal_path.parent/row['backup']
            if identity(backup)!=row['before']:
                raise ValueError(f'rollback backup differs; preserved: {backup}')
    for row in reversed(rows):
        path=Path(row['path'])
        if identity(path)==row['before']:
            continue
        if identity(path)!=row['after']:
            raise ValueError(f'rollback destination raced; preserved: {path}')
        if row['before']['kind']=='absent':
            path.unlink()
        elif row['before']['kind']=='file':
            backup=journal_path.parent/row['backup']
            atomic_file(path,backup.read_bytes(),row['before']['mode'])
            shutil.copystat(backup,path,follow_symlinks=False)
        else:
            raise ValueError('unsupported original state')
    for entry in reversed(journal['created_dirs']):
        path=Path(entry['path'])
        try:
            current=path.lstat()
            if stat.S_ISDIR(current.st_mode) and (current.st_dev,current.st_ino)==(entry['dev'],entry['ino']):path.rmdir()
        except OSError:pass  # Never remove a directory populated by another actor.
    journal['phase']='RESTORED';save(journal_path,journal)
    return journal


def ensure_parents(path,home,journal,journal_path):
    current=home
    for part in path.parent.relative_to(home).parts:
        current=current/part
        if not current.exists():
            current.mkdir(mode=0o700)
            st=current.lstat();journal['created_dirs'].append({'path':str(current),'dev':st.st_dev,'ino':st.st_ino});save(journal_path,journal)
        elif current.is_symlink() or not current.is_dir():
            raise ValueError(f'destination parent changed; preserved: {current}')


def install(config,home,state_root,script_path,plan_only=False):
    home=home.resolve(strict=True)
    rows=prepare(config,home)
    missing=missing_dependencies(config)
    if missing:
        return {'status':'DEPENDENCIES_REQUIRED','missing':missing,'application':'UNCHANGED',
                'package_command':shlex.join(dependency_argv(missing)),
                'package_scope':'Full Arch upgrade, with the package manager transaction prompt. Config rollback does not undo packages.'},3
    if plan_only:
        return {'status':'PLAN_READY','candidate':config['candidate'],'changed_paths':[r['path'] for r in rows if r['before']!=r['after']], 'application':'UNCHANGED'},0
    if all(row['before']==row['after'] for row in rows):
        return {'status':config.get('unchanged_status','ALREADY_INSTALLED_ACCEPTANCE_PENDING'),'candidate':config['candidate'],'application':'UNCHANGED','next_session_command':config.get('next_session_command','start-hyprland'),'certification':'NOT_CERTIFIED'},0
    transaction=Path(tempfile.mkdtemp(prefix='user-tools-',dir=state_root))
    journal_path=transaction/'journal.json'
    journal={'schema_version':1,'candidate':config['candidate'],'uid':os.getuid(),'home':str(home),
             'phase':'PREPARING','rows':rows,'created_dirs':[],'scope':'Config and invocation links only; no package rollback.'}
    for index,row in enumerate(rows):
        row.pop('data',None)  # Read-only decoded payload remains in config.
        if row['before']['kind']=='file':
            backup=transaction/f'before-{index}'
            shutil.copy2(row['path'],backup)
            row['backup']=backup.name
    shutil.copy2(script_path,transaction/'update.py')
    if config.get('collector'):
        (transaction/'collector.py').write_bytes(base64.b64decode(config['collector'],validate=True))
    journal['phase']='PREPARED';save(journal_path,journal)
    try:
        decoded=json.loads(base64.b64decode(config['payload']))
        for row in rows:
            path=Path(row['path'])
            if identity(path)!=row['before']:
                raise ValueError(f'destination changed before apply; preserved: {path}')
            if row['before']==row['after']:
                continue
            ensure_parents(path,home,journal,journal_path)
            row['state']='intent';journal['phase']='APPLYING';save(journal_path,journal)
            if row['after']['kind']=='symlink':
                os.symlink(row['after']['target'],path)
            else:
                rel=path.relative_to(home).as_posix()
                payload=base64.b64decode(decoded[rel]['data'])
                atomic_file(path,payload,row['after']['mode'],exclusive=row['before']['kind']=='absent')
            row['state']='applied';save(journal_path,journal)
        for row in rows:
            if identity(Path(row['path']))!=row['after']:
                raise ValueError(f'post-apply identity differs: {row["path"]}')
        journal['phase']='INSTALLED_ACCEPTANCE_PENDING';save(journal_path,journal)
    except BaseException as primary:
        recovery_error=None
        try:restore(journal_path)
        except BaseException as exc:
            recovery_error=str(exc);journal['phase']='RECOVERY_REQUIRED';journal['recovery_error']=recovery_error
            try:save(journal_path,journal)
            except OSError:pass
        message=f'{primary}; recovery={recovery_error or "RESTORED"}; journal={journal_path}'
        error=RuntimeError(message)
        result={'status':'RECOVERY_REQUIRED' if recovery_error else 'RESTORED','error':str(primary),
                'recovery_error':recovery_error,'transaction':str(transaction),'journal':str(journal_path),
                'package_rollback':False,'certification':'NOT_CERTIFIED'}
        try:result=evidence_result(transaction,result)
        except OSError as capture_error:result['evidence_error']=str(capture_error)
        error.result=result
        raise error from primary
    result={'status':journal['phase'],'candidate':config['candidate'],'transaction':str(transaction),
            'rollback_command':shlex.join([sys.executable,str(transaction/'update.py'),'--rollback',str(journal_path)]),
            'next_session_command':config.get('next_session_command','start-hyprland'),
            'certification':'NOT_CERTIFIED','scope':config.get('scope','Installed config/tool identities only; native GUI and privileged package directives remain unverified.')}
    if config.get('collector'):
        result['inside_hyprland_check_command']=shlex.join([sys.executable,str(transaction/'collector.py')])
    return evidence_result(transaction,result),0


def evidence_result(transaction,result):
    (transaction/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    (transaction/'SHA256SUMS').write_text(''.join(f'{digest((transaction/name).read_bytes())}  {name}\n' for name in ['result.json','journal.json']))
    archive=transaction.with_suffix('.tar.gz')
    with tarfile.open(archive,'w:gz') as tar:
        # Backups and executable payload are retained privately, not put into evidence.
        for name in ['result.json','journal.json','SHA256SUMS']:
            raw=(transaction/name).read_bytes();info=tarfile.TarInfo(transaction.name+'/'+name);info.size=len(raw);info.mode=0o600;info.mtime=0
            tar.addfile(info,io.BytesIO(raw))
    archive.chmod(0o600)
    result['archive']=str(archive);result['archive_sha256']=digest(archive.read_bytes())
    return result


def install_dependencies(config,home,state):
    prepare(config,home.resolve(strict=True))  # Target/source guards precede sudo.
    missing=missing_dependencies(config)
    if not missing:return
    if not sys.stdin.isatty():
        raise ValueError('Dependency installation needs an interactive terminal for pacman transaction review')
    argv=dependency_argv(missing)
    record_path=state/('dependency-'+os.urandom(6).hex()+'.json')
    record={'phase':'PACKAGE_COMMAND_RUNNING','argv':argv,'exit':None,
            'scope':'Full Arch upgrade; package effects are not rolled back by the config updater.'}
    save(record_path,record)
    try:
        result=subprocess.run(argv,check=False)  # Interactive transaction: no arbitrary kill timeout.
        record['exit']=result.returncode;record['phase']='PACKAGE_COMMAND_EXITED';save(record_path,record)
    except BaseException:
        record['phase']='PACKAGE_OUTCOME_UNKNOWN'
        try:save(record_path,record)
        except OSError:pass
        raise
    if result.returncode:
        raise RuntimeError('Package command failed/declined; no config payload applied by this updater. Inspect package effects: '+str(record_path))


def main(config,configure=None):
    parser=argparse.ArgumentParser(description=config.get('description','Guarded user-local Hyprland utility update for the captured Pi. Optional explicit dependency stage runs interactive pacman; no compositor command is invoked.'),formatter_class=argparse.RawDescriptionHelpFormatter,epilog=config.get('help_epilog','Common commands:\n  python3 update.py --install-dependencies   # normal guarded update; review pacman transaction\n  python3 update.py --plan                   # check only; no package/config writes\n  python3 update.py --rollback JOURNAL       # use the exact recovery command printed after install'))
    parser.set_defaults(install_dependencies=False)
    if config.get('allow_package_install',True):
        parser.add_argument('--install-dependencies',action='store_true',help='after target guards, invoke a full pacman upgrade for missing providers; pacman asks before committing')
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--plan',action='store_true',help='check applicability/dependencies without changing configuration')
    action.add_argument('--rollback',type=Path,help='restore a journal only if every destination and backup still matches')
    args=parser.parse_args()
    if args.install_dependencies and (args.plan or args.rollback):parser.error('dependency installation cannot be combined with plan/rollback')
    home=Path.home()
    state=Path(os.environ.get('XDG_STATE_HOME',str(home/'.local/state')))/'gup-r7/user-tool-update'
    try:
        state.mkdir(parents=True,exist_ok=True,mode=0o700)
        if state.is_symlink() or state.stat().st_uid!=os.getuid():
            raise ValueError('untrusted update-state directory')
        lock_fd=os.open(state/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
            os.close(lock_fd);raise ValueError('state lock is not a regular file')
        with os.fdopen(lock_fd,'a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('another update/recovery owns the state lock')
            if args.rollback:
                path=args.rollback.resolve(strict=True)
                if not path.is_relative_to(state.resolve()):raise ValueError('journal is outside managed update state')
                data=restore(path);result={'status':data['phase'],'journal':str(path),'package_rollback':False};rc=0
            else:
                # A retained interrupted intent needs inspection/recovery first.
                for existing in state.glob('user-tools-*/journal.json'):
                    data=json.loads(existing.read_text())
                    if data['phase'] in {'APPLYING','PREPARED','PREPARING','RECOVERY_REQUIRED'}:
                        raise ValueError(f'unfinished transaction preserved; inspect or roll back: {existing}')
                if configure is not None:config=configure(config,home)
                if args.install_dependencies:install_dependencies(config,home,state)
                result,rc=install(config,home,state,Path(__file__),args.plan)
            print(json.dumps(result,indent=2));return rc
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        if hasattr(exc,'result'):print(json.dumps(exc.result,indent=2))
        print(f'User-tool update stopped: {exc}',file=sys.stderr);return 1
