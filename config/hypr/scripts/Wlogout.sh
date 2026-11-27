#!/usr/bin/env bash
# Toggle the power menu within the current Hyprland session.
exec python3 - "$@" <<'PY'
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time

SESSION_KEYS = ('HYPRLAND_INSTANCE_SIGNATURE', 'WAYLAND_DISPLAY')
OWNER_KEY = 'HYPR_WLOGOUT_LAUNCHER'


def session():
    context = {name: os.environ.get(name) for name in SESSION_KEYS}
    if any(not value for value in context.values()):
        raise ValueError('Run inside the intended Hyprland session.')
    token = hashlib.sha256(b'\0'.join(os.fsencode(v) for v in context.values())).hexdigest()[:24]
    return context, token


def popup_state(path, context, token):
    if path.stat().st_uid != os.getuid() or (path/'comm').read_text().strip() != 'wlogout':
        return None
    if (path/'stat').read_text().rsplit(') ', 1)[1].split()[0] in ('Z', 'X'):
        return None
    with (path/'environ').open('rb') as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError('Process environment exceeds the inspection limit.')
    expected = {os.fsencode(k): os.fsencode(v) for k, v in context.items()}
    marker = os.fsencode(OWNER_KEY)
    values = {}
    for entry in raw.split(b'\0'):
        key, separator, value = entry.partition(b'=')
        if separator and (key in expected or key == marker):
            if key in values:
                raise ValueError('Ambiguous popup session metadata.')
            values[key] = value
    if any(values.get(key) != value for key, value in expected.items()):
        return None
    executable = Path(os.readlink(path/'exe')).name.removesuffix(' (deleted)')
    if executable != 'wlogout':
        return None
    return 'managed' if values.get(marker) == token.encode() else 'unmanaged'


def menu_processes(context, token):
    matches = {'managed': [], 'unmanaged': []}
    deadline = time.monotonic() + 2
    for path in Path('/proc').iterdir():
        if time.monotonic() > deadline:
            raise ValueError('Popup process scan exceeded its deadline.')
        if not path.name.isdecimal():
            continue
        try:
            kind = popup_state(path, context, token)
            if kind:
                matches[kind].append(int(path.name))
        except (FileNotFoundError, ProcessLookupError):
            continue
    return matches


@contextmanager
def toggle_lock(token):
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
    if not runtime.is_absolute():
        raise ValueError('XDG_RUNTIME_DIR is required for session-local menu control.')
    info = runtime.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('XDG_RUNTIME_DIR is not a private user directory.')
    fd = os.open(runtime/f'wlogout-{token}.lock',
                 os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError('Untrusted menu lock.')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def monitor_args(instance):
    try:
        result = subprocess.run(['hyprctl', '-i', instance, '-j', 'monitors'],
                                capture_output=True, text=True, timeout=2, check=True)
        monitors = json.loads(result.stdout)
        if not isinstance(monitors, list):
            return []
        focused = [row for row in monitors if isinstance(row, dict) and row.get('focused') is True]
        if len(focused) != 1:
            return []
        height, scale = focused[0]['height'], focused[0]['scale']
        if (type(height) not in (int, float) or type(scale) not in (int, float)
                or not math.isfinite(height) or not math.isfinite(scale) or height <= 0 or scale <= 0):
            return []
        resolution = int(height / scale)
    except (OSError, ValueError, KeyError, OverflowError, subprocess.SubprocessError):
        return []
    for threshold, spacing, columns in ((2160, 600, 6), (1600, 400, 6), (1440, 400, 6),
                                        (1080, 200, 6), (720, 50, 3)):
        if resolution >= threshold:
            margin = str(round((spacing * threshold / resolution) * scale))
            return ['--protocol', 'layer-shell', '-b', str(columns), '-T', margin, '-B', margin]
    return []


def stop_menu(pid, context, token):
    if not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise ValueError('Python/kernel PIDfd support is required to close the menu.')
    try:
        fd = os.pidfd_open(pid)
        try:
            if popup_state(Path('/proc')/str(pid), context, token) == 'managed':
                signal.pidfd_send_signal(fd, signal.SIGTERM)
        finally:
            os.close(fd)
    except (FileNotFoundError, ProcessLookupError):
        return


def main():
    parser = argparse.ArgumentParser(description='Toggle the current Hyprland session power menu.')
    parser.add_argument('--check', action='store_true', help='Report current launcher state and monitor arguments')
    args = parser.parse_args()
    context, token = session()
    if args.check:
        print(json.dumps({'processes': menu_processes(context, token),
                          'argv': ['wlogout', *monitor_args(context[SESSION_KEYS[0]])]}))
        return
    with toggle_lock(token):
        by_owner = menu_processes(context, token)
        managed = by_owner['managed']
        if len(managed) > 1:
            raise ValueError('Multiple managed menus in this session; close them with Esc.')
        if managed:
            stop_menu(managed[0], context, token)
        elif by_owner['unmanaged']:
            raise ValueError('A separately launched menu is open in this session; close it with Esc.')
        else:
            subprocess.Popen(['wlogout', *monitor_args(context[SESSION_KEYS[0]])],
                             stdin=subprocess.DEVNULL, env={**os.environ, OWNER_KEY: token},
                             start_new_session=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        print(f'Wlogout: {error}', file=sys.stderr)
        raise SystemExit(1)
PY
