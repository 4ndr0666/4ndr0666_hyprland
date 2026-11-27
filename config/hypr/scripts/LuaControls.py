#!/usr/bin/env python3
"""Blur and Lua profile controls. Existing entry scripts remain the public UI."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).absolute().parent.parent
PROFILES = {'animations': ('animations', 'UserConfigs/UserAnimations.lua', 'config-Animations.rasi'),
            'monitors': ('Monitor_Profiles', 'monitors.lua', 'config-Monitors.rasi')}


class ControlError(RuntimeError):
    pass


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run(argv, *, text=None, timeout=15):
    child = subprocess.Popen(argv, stdin=subprocess.PIPE if text is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        stdout, stderr = child.communicate(text, timeout=timeout)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.communicate()
        raise
    return {'argv': argv, 'exit': child.returncode, 'stdout': stdout, 'stderr': stderr}


def ipc(*args):
    result = run(['hyprctl', *args])
    if result['exit'] or result['stdout'].strip() != 'ok':
        raise ControlError('Hyprland rejected command: ' + json.dumps(result))
    return result


def lua_string(value):
    # Decimal escapes are valid in both Lua5.1 and Lua5.4; JSON \u is not.
    return '"' + ''.join(chr(b) if 32 <= b < 127 and b not in (34, 92) else '\\%03d' % b for b in str(value).encode()) + '"'


def notify(message, error=False, icon=None):
    if shutil.which('notify-send'):
        try:
            argv = ['notify-send', '-u', 'normal' if error else 'low']
            image = ROOT.parent / 'swaync/images' / (icon or ('error.png' if error else 'ja.png'))
            if image.is_file():
                argv.extend(['-i', str(image)])
            run([*argv, 'Hyprland controls', message[:400]], timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass  # Optional notification cannot mask the primary outcome.


def read_file(path):
    actual = path.resolve(strict=True)
    fd = os.open(actual, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > 262144:
            raise ControlError('Profile is not a regular file under 256KiB: ' + str(path))
        raw = stream.read(262145)
        after = os.fstat(stream.fileno())
    if len(raw) > 262144 or (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ControlError('Profile changed while being read: ' + str(path))
    return raw


def identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {'kind': 'absent'}
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
        raise ControlError('Non-regular, linked or non-owned destination preserved: ' + str(path))
    return {'kind': 'file', 'sha256': sha(read_file(path)), 'mode': stat.S_IMODE(info.st_mode)}


def atomic(path, raw, mode, *, exclusive=False):
    fd, temporary = tempfile.mkstemp(prefix='.lua-control-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw)
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
        if exclusive:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save(path, data):
    atomic(path, (json.dumps(data, indent=2) + '\n').encode(), 0o600)


def state_directory():
    base = Path(os.environ.get('XDG_STATE_HOME', str(Path.home() / '.local/state')))
    directory = base / 'hypr-lua-controls' / sha(str(ROOT.resolve()).encode())[:16]
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ControlError('Untrusted controls state directory')
    return directory


def validate_profile(path):
    # loadfile compiles in the compositor's actual Lua version, without invoking
    # the resulting function or changing any configuration.
    return ipc('eval', 'local f,e=loadfile(' + lua_string(path) + '); assert(f,e)')


def config_errors():
    result = run(['hyprctl', 'configerrors'])
    if result['exit']:
        raise ControlError('Cannot inspect configuration errors: ' + json.dumps(result))
    return result


def restore_profile(folder, journal):
    kind = journal['kind']
    if kind not in PROFILES or journal['root'] != str(ROOT) or journal['uid'] != os.getuid():
        raise ControlError('Recovery journal belongs to another configuration')
    target = ROOT / PROFILES[kind][1]
    current = identity(target)
    if current not in (journal['before'], journal['after']):
        raise ControlError('Later profile edit preserved; recovery journal: ' + str(folder / 'journal.json'))
    if current != journal['before']:
        if journal['before']['kind'] == 'file':
            raw = read_file(folder / 'before.lua')
            if sha(raw) != journal['before']['sha256']:
                raise ControlError('Recovery backup differs; active file preserved')
            if identity(target) != current:
                raise ControlError('Destination raced recovery; preserved')
            atomic(target, raw, journal['before']['mode'])
        else:
            if identity(target) != current:
                raise ControlError('Destination raced recovery; preserved')
            target.unlink()  # Only this transaction's unedited newly-created file.
    journal['phase'] = 'FILE_RESTORED_RUNTIME_PENDING'
    save(folder / 'journal.json', journal)
    ipc('reload')
    journal['recovery_configerrors'] = config_errors()
    if journal['recovery_configerrors']['stdout'].strip():
        journal['phase'] = 'FILE_RESTORED_CONFIG_ERRORS'
        save(folder / 'journal.json', journal)
        raise ControlError('Original profile file restored, but configuration errors remain')
    journal['phase'] = 'RESTORED'
    save(folder / 'journal.json', journal)


def recover_interrupted(state):
    for path in sorted(state.glob('profile-*/journal.json')):
        journal = json.loads(read_file(path))
        if journal['phase'] == 'PREPARED':
            journal['phase'] = 'ABANDONED_PREPARED'
            save(path, journal)
        elif journal['phase'] not in {'ACCEPTED', 'RESTORED', 'ABANDONED_PREPARED', 'UNCHANGED_CONFLICT'}:
            restore_profile(path.parent, journal)


def menu(items, theme, message, *, timeout=None):
    argv = ['rofi', '-i', '-dmenu']
    if theme.is_file():
        argv.extend(['-config', str(theme)])
    argv.extend(['-mesg', message])
    result = run(argv, text='\n'.join(items) + '\n', timeout=timeout)
    if result['exit'] == 1 and not result['stdout'].strip() and not result['stderr'].strip():
        return None
    if result['exit']:
        raise ControlError('Profile menu failed: ' + json.dumps(result))
    selected = result['stdout'].rstrip('\r\n')
    if not selected:
        return None
    if selected not in items:
        raise ControlError('Unlisted profile selection; files preserved')
    return selected


def sort_key(value):
    return [(0, int(p)) if p.isdigit() else (1, p.casefold()) for p in re.split(r'(\d+)', value)]


def profile(kind, state):
    directory, relative, theme_name = PROFILES[kind]
    target = ROOT / relative
    theme = ROOT.parent / 'rofi' / theme_name
    entries = {p.stem: p for p in (ROOT / directory).glob('*.lua') if p.is_file() and not any(c in p.stem for c in '\n\r\x00')}
    if kind == 'monitors':
        entries.pop('README', None)  # Preserve the original selector's ignore rule.
    if not entries or len(entries) > 2048:
        raise ControlError('No profiles available, or profile directory exceeds 2048 entries')
    choice = menu(sorted(entries, key=sort_key), theme, 'Choose a ' + kind + ' profile; Esc leaves the current configuration unchanged.')
    if choice is None:
        return {'status': 'CANCELLED', 'kind': kind}
    raw = read_file(entries[choice])
    before = identity(target)
    if not target.parent.is_dir() or target.parent.is_symlink():
        raise ControlError('Profile destination directory is unavailable or linked; preserved')
    folder = Path(tempfile.mkdtemp(prefix='profile-', dir=state))
    candidate = folder / 'candidate.lua'
    atomic(candidate, raw, 0o600)
    validate_profile(candidate)
    # Compilation is the only pre-apply evaluation; profiles are not executed
    # until the user's chosen file is installed and the config is reloaded.
    if before['kind'] == 'file':
        original = read_file(target)
        if sha(original) != before['sha256']:
            raise ControlError('Current profile changed; preserved')
        atomic(folder / 'before.lua', original, 0o600)
    after = {'kind': 'file', 'sha256': sha(raw), 'mode': before.get('mode', 0o644)}
    journal = {'schema_version': 1, 'kind': kind, 'root': str(ROOT), 'uid': os.getuid(),
               'selected': choice, 'before': before, 'after': after, 'phase': 'PREPARED'}
    save(folder / 'journal.json', journal)
    if identity(target) != before:
        journal['phase'] = 'UNCHANGED_CONFLICT'
        save(folder / 'journal.json', journal)
        raise ControlError('Current profile changed before apply; preserved')
    try:
        journal['phase'] = 'APPLYING'
        save(folder / 'journal.json', journal)
        if before != after:
            atomic(target, raw, after['mode'], exclusive=before['kind'] == 'absent')
        journal['phase'] = 'RELOADING'
        save(folder / 'journal.json', journal)
        ipc('reload')
        journal['configerrors'] = config_errors()
        if journal['configerrors']['stdout'].strip():
            raise ControlError('Selected profile did not produce a clean configuration')
        if kind == 'monitors':
            journal['phase'] = 'WAITING_CONFIRMATION'
            save(folder / 'journal.json', journal)
            try:
                keep = menu(['Keep', 'Revert'], theme, 'Keep this monitor layout? Esc or 15 seconds restores the previous configuration.', timeout=15)
            except subprocess.TimeoutExpired:
                keep = None
            if keep != 'Keep':
                restore_profile(folder, journal)
                notify('Previous monitor profile restored')
                return {'status': 'RESTORED', 'kind': kind, 'journal': str(folder / 'journal.json')}
        if identity(target) != after:
            raise ControlError('Profile changed during activation; later edit preserved')
        journal['phase'] = 'ACCEPTED'
        save(folder / 'journal.json', journal)
    except BaseException as primary:
        try:
            restore_profile(folder, journal)
        except BaseException as recovery:
            journal.update(phase='RECOVERY_REQUIRED', error=str(primary), recovery_error=str(recovery))
            with contextlib.suppress(OSError):
                save(folder / 'journal.json', journal)
            raise ControlError(str(primary) + '; recovery incomplete: ' + str(recovery)) from primary
        raise
    notify(('Animations' if kind == 'animations' else 'Monitor profile') + ' loaded: ' + choice)
    return {'status': 'APPLIED', 'kind': kind, 'profile': choice, 'journal': str(folder / 'journal.json')}


def read_blur():
    attempts = []
    for key in ['decoration.blur.passes', 'decoration:blur:passes']:
        result = run(['hyprctl', '-j', 'getoption', key])
        attempts.append(result)
        try:
            passes = json.loads(result['stdout'])['int']
            if result['exit'] or type(passes) is not int or passes < 0:
                continue
            break
        except (KeyError, TypeError, ValueError):
            continue
    else:
        raise ControlError('Cannot read blur passes; no change: ' + json.dumps(attempts))
    return passes, attempts


def blur():
    passes, _ = read_blur()
    size, new_passes = (2, 1) if passes == 2 else (5, 2)
    ipc('eval', f'hl.config({{ decoration = {{ blur = {{ size = {size}, passes = {new_passes} }} }} }})')
    notify('Less blur' if new_passes == 1 else 'Normal blur', icon='note.png' if new_passes == 1 else 'ja.png')
    return {'status': 'APPLIED', 'kind': 'blur', 'size': size, 'passes': new_passes}


def doctor(state):
    # The native eval API resets diagnostic storage. Preserve any existing
    # config errors and skip eval in that case rather than hiding them.
    errors = config_errors()
    if errors['stdout'].strip():
        raise ControlError('Existing config errors; compile-only probe skipped: ' + json.dumps(errors))
    # Compile-only sentinel proves this does not execute profile bodies.
    folder = Path(tempfile.mkdtemp(prefix='doctor-', dir=state))
    sentinel = folder / 'compile-only-probe.lua'
    atomic(sentinel, b'error("COMPILE_ONLY_BODY_MUST_NOT_EXECUTE")\n', 0o600)
    result = {'scope': 'Read-only options, config errors and compile-only Lua; no selector, file-profile activation, effect change or reload.',
              'compile_only': validate_profile(sentinel), 'configerrors_before_probe': errors, 'configerrors_after_probe': config_errors(), 'profile_targets': {}}
    for kind, (_, relative, _) in PROFILES.items():
        result['profile_targets'][kind] = identity(ROOT / relative)
    result['blur_passes'], result['blur_option_commands'] = read_blur()
    return result


def interrupted(*_):
    raise ControlError('Control interrupted')


def main():
    cli = argparse.ArgumentParser(description=__doc__, epilog='Common commands: ChangeBlur.sh; Animations.sh; MonitorProfiles.sh. These entry scripts find this backend automatically. doctor only inspects the session.')
    cli.add_argument('action', choices=['blur', 'animations', 'monitors', 'doctor'])
    args = cli.parse_args()
    signal.signal(signal.SIGTERM, interrupted)
    try:
        state = state_directory()
        fd = os.open(state / 'controls.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'a') as lock:
            info = os.fstat(lock.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise ControlError('Untrusted controls lock')
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ControlError('Another Hyprland control is already open')
            if args.action == 'doctor':
                result = doctor(state)  # Never recover/activate during inspection.
            else:
                recover_interrupted(state)
                result = blur() if args.action == 'blur' else profile(args.action, state)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        message = 'Hyprland control stopped: ' + str(error)
        print(message, file=sys.stderr)
        if args.action != 'doctor':
            notify(message, error=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
