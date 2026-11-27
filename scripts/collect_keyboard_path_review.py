#!/usr/bin/env python3
"""Capture keyboard migration evidence without executing helpers or changing input."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import resource
import shlex
import signal
import socket
import stat
import subprocess
import tempfile
import time
import tarfile

FILES = ['hyprland.lua', 'configs/Keybinds.lua', 'configs/SystemSettings.lua',
         'configs/Startup_Apps.lua', 'UserConfigs/Startup_Apps.lua',
         'UserConfigs/UserSettings.lua', 'UserConfigs/UserKeybinds.lua',
         'UserConfigs/Laptops.lua', 'UserScripts/4ndr0init.sh',
         'scripts/KeyboardLayout.sh', 'scripts/Tak0-Per-Window-Switch.sh',
         'scripts/KeybindsLayoutInit.sh', 'scripts/TouchPad.sh']
COMMANDS = [['hyprctl', 'version'], ['hyprctl', 'configerrors'],
            ['hyprctl', '-j', 'devices'], ['hyprctl', '-j', 'binds'],
            ['hyprctl', '-j', 'instances']]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def capture_file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {'kind': 'absent'}, None
    if stat.S_ISLNK(info.st_mode):
        return {'kind': 'symlink', 'target': os.readlink(path)}, None
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_size > 262144:
            raise ValueError('Not a bounded regular owner file: ' + str(path))
        raw = stream.read(262145); after = os.fstat(stream.fileno())
    if len(raw) > 262144 or (info.st_ino, info.st_size, info.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError('File changed during capture: ' + str(path))
    return {'kind': 'file', 'mode': stat.S_IMODE(info.st_mode), 'sha256': sha(raw)}, raw


def stop_owned(child):
    if child.returncode is not None: return
    try: os.killpg(child.pid, signal.SIGTERM)
    except ProcessLookupError: pass
    try: child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try: os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        child.wait(timeout=2)


def query(argv):
    result = {'argv': argv, 'timeout_seconds': 15, 'output_limit_bytes': 1048576}
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=errors, start_new_session=True,
                                     preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576)))
        except OSError as error:
            result['error'] = str(error); return result
        deadline = time.monotonic() + 15
        try:
            while child.poll() is None:
                if os.fstat(output.fileno()).st_size + os.fstat(errors.fileno()).st_size > 1048576:
                    result['output_limit_exceeded'] = True; stop_owned(child); break
                if time.monotonic() >= deadline:
                    result['timed_out'] = True; stop_owned(child); break
                try: child.wait(timeout=0.05)
                except subprocess.TimeoutExpired: pass
        except BaseException:
            stop_owned(child); raise
        if os.fstat(output.fileno()).st_size + os.fstat(errors.fileno()).st_size > 1048576:
            result['output_limit_exceeded'] = True
        output.seek(0); errors.seek(0)
        stdout = output.read(1048576); stderr = errors.read(1048576-len(stdout))
        if child.returncode == -signal.SIGXFSZ: result['output_limit_exceeded'] = True
        result.update(exit=child.returncode, stdout=stdout.decode('utf-8', errors='replace'),
                      stderr=stderr.decode('utf-8', errors='replace'), stdout_sha256=sha(stdout), stderr_sha256=sha(stderr))
    return result


def owned_listeners(home):
    try: target = (home / '.config/hypr/scripts/Tak0-Per-Window-Switch.sh').resolve()
    except (OSError, RuntimeError) as error:
        return {'matches': [], 'scan_complete': False, 'error': str(error)}
    found = []; examined = 0; deadline = time.monotonic() + 5
    for entry in Path('/proc').iterdir():
        if not entry.name.isdecimal(): continue
        examined += 1
        if examined > 8192 or time.monotonic() > deadline:
            return {'matches': found, 'scan_complete': False, 'policy': 'Exact owned script argv plus --listener only'}
        try:
            if entry.stat().st_uid != os.getuid(): continue
            if (entry / 'comm').read_text().strip() not in ['bash', 'sh', 'Tak0-Per-Window']: continue
            with (entry / 'cmdline').open('rb') as stream: raw = stream.read(32769)
            if len(raw) > 32768: continue
            args = [v.decode(errors='replace') for v in raw.split(b'\0') if v]
            if len(args) > 2 and args[1] == '-c': args = shlex.split(args[2])
            if '--listener' not in args: continue
            cwd = Path(os.readlink(entry / 'cwd'))
            for arg in args:
                if Path(arg).name != target.name: continue
                path = Path(arg); path = path if path.is_absolute() else cwd / path
                if path.resolve() != target: continue
                fields = (entry / 'stat').read_text().rsplit(')', 1)[1].split()
                found.append({'pid': int(entry.name), 'parent_pid': int(fields[1]),
                              'start_ticks': int(fields[19]), 'script': str(target), 'mode': '--listener'})
                break
        except (OSError, ValueError, IndexError):
            continue  # A process may exit while this read-only snapshot is taken.
    return {'matches': sorted(found, key=lambda v: v['pid']), 'scan_complete': True,
            'policy': 'Exact owned script argv plus --listener only; no process is started or stopped'}


def private_output(home):
    current = home
    for part in ['.local', 'state', 'gup-r7']:
        current = current / part
        try: current.mkdir(mode=0o700)
        except FileExistsError: pass
        info = current.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError('Untrusted evidence directory: ' + str(current))
    return Path(tempfile.mkdtemp(prefix='keyboard-path-review-', dir=current))


def collect():
    home = Path.home().resolve(strict=True); root = home / '.config/hypr'; blobs = {}
    report = {'purpose': 'read-only-keyboard-path-inventory', 'host': socket.gethostname(),
              'uid': os.getuid(), 'home': str(home), 'collector_sha256': sha(Path(__file__).read_bytes()),
              'scope': 'Read-only Hyprland queries, owned source/cache bytes and exact listener metadata. No helper execution, layout change, existing-listener control, reload, installation or package/service action.',
              'files': {}, 'commands': [], 'certification': 'NOT_CERTIFIED'}
    for relative in FILES:
        try:
            identity, raw = capture_file(root / relative); report['files'][relative] = identity
            if raw is not None: blobs['files/' + relative] = raw
        except (OSError, ValueError) as error: report['files'][relative] = {'error': str(error)}
    try:
        identity, raw = capture_file(home / '.cache/kb_layout_per_window')
        report['legacy_map'] = identity
        if raw is not None: blobs['legacy-cache/kb_layout_per_window'] = raw
    except (OSError, ValueError) as error: report['legacy_map'] = {'error': str(error)}
    complete = True
    for argv in COMMANDS:
        result = query(argv)
        if result.get('exit') != 0 or result.get('timed_out') or result.get('output_limit_exceeded'): complete = False
        if argv[1:2] == ['-j'] and result.get('exit') == 0 and not result.get('output_limit_exceeded'):
            try:
                parsed = json.loads(result['stdout'])
                if argv[-1] == 'devices' and (not isinstance(parsed, dict) or not isinstance(parsed.get('keyboards'), list)):
                    raise ValueError('devices lacks a keyboards array')
                if argv[-1] in ['binds', 'instances'] and not isinstance(parsed, list): raise ValueError('Expected a JSON array')
            except (ValueError, TypeError) as error:
                result['schema_error'] = str(error); complete = False
        if argv[-1] == 'configerrors' and result.get('stdout', '').strip(): complete = False
        report['commands'].append(result)
    report['owned_legacy_listeners'] = owned_listeners(home)
    report['instance_signature'] = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    runtime = os.environ.get('XDG_RUNTIME_DIR', '')
    signature = report['instance_signature']
    if runtime and Path(runtime).is_absolute() and re.fullmatch(r'[A-Za-z0-9_.-]+', signature):
        path = Path(runtime) / 'hypr' / signature / '.socket2.sock'
        try:
            info = path.lstat(); report['event_socket'] = {'path': str(path), 'is_socket': stat.S_ISSOCK(info.st_mode), 'owner_uid': info.st_uid}
        except FileNotFoundError: report['event_socket'] = {'path': str(path), 'kind': 'absent'}
    else: report['event_socket'] = {'status': 'SESSION_ENVIRONMENT_UNAVAILABLE'}
    report['status'] = 'COLLECTED' if complete else 'COLLECTED_WITH_COMMAND_ERRORS'
    blobs['report.json'] = (json.dumps(report, indent=2) + '\n').encode()
    blobs['SHA256SUMS'] = ''.join(sha(raw) + '  ' + name + '\n' for name, raw in blobs.items()).encode()
    directory = private_output(home); archive = directory / (directory.name + '.tar.gz')
    with archive.open('xb') as stream, tarfile.open(fileobj=stream, mode='w:gz') as tar:
        for name, raw in blobs.items():
            info = tarfile.TarInfo(name); info.size = len(raw); info.mode = 0o600; tar.addfile(info, io.BytesIO(raw))
    archive.chmod(0o600)
    print(report['status']); print('Return archive:', archive); print('SHA256:', sha(archive.read_bytes()))
    return 0 if complete else 3


def interrupted(*_):
    raise KeyboardInterrupt('Collection interrupted')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, epilog='Run with no options inside the desktop Hyprland session. The archive and digest are printed automatically.')
    parser.parse_args()
    signal.signal(signal.SIGTERM, interrupted)
    try: raise SystemExit(collect())
    except KeyboardInterrupt:
        print('Keyboard inventory cancelled; partial evidence, if any, is retained.', file=__import__('sys').stderr); raise SystemExit(130)
    except (OSError, ValueError) as error:
        print('Keyboard inventory stopped: ' + str(error), file=__import__('sys').stderr); raise SystemExit(2)
