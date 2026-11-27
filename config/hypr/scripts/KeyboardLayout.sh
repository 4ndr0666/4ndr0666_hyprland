#!/usr/bin/env bash
# Global keyboard status/switch. Live compositor keymaps are authoritative.
# Configure layouts in UserConfigs/UserSettings.lua; no Lua text is evaluated here.
set -Eeuo pipefail
exec python3 - "$@" <<'PY'
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import stat
import subprocess
import sys
import tempfile

USAGE = 'Usage: KeyboardLayout.sh {status|switch}\n  status  Show the main keyboard layout.\n  switch  Select its next layout on keyboards that provide the same layout/variant.'
IGNORE = ('--(avrcp)', 'Bluetooth Speaker', 'Other Device\n  Name', 'Other Device \n  Name')


def query(argv):
    # Hyprctl is a bounded request, not a background process or retryable action.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=errors, timeout=5,
                           preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576)))
        if os.fstat(output.fileno()).st_size + os.fstat(errors.fileno()).st_size >= 1048576:
            raise ValueError('IPC output limit reached')
        output.seek(0); errors.seek(0)
        raw = output.read().decode('utf-8'); diagnostic = errors.read().decode('utf-8', errors='replace')
        if p.returncode != 0: raise ValueError('IPC failed (exit %d): %s' % (p.returncode, diagnostic.strip()))
        return raw.strip()


def devices():
    value = json.loads(query(['hyprctl', 'devices', '-j']))
    if not isinstance(value, dict) or not isinstance(value.get('keyboards'), list):
        raise ValueError('IPC did not return a keyboard array')
    result = []; names = set()
    for kb in value['keyboards']:
        if not isinstance(kb, dict) or not isinstance(kb.get('name'), str) or not kb['name']:
            raise ValueError('Keyboard name is unavailable')
        name = kb['name']
        if any(pattern in name for pattern in IGNORE): continue
        if name in names: raise ValueError('Ambiguous duplicate keyboard name')
        names.add(name)
        if not isinstance(kb.get('layout'), str) or not isinstance(kb.get('variant', ''), str):
            raise ValueError('Keyboard keymap is unavailable: ' + repr(name))
        layouts = [v.strip() for v in kb['layout'].split(',')]
        variants = [v.strip() for v in kb.get('variant', '').split(',')]
        if not all(layouts) or len(variants) > len(layouts): raise ValueError('Invalid keyboard mapping: ' + repr(name))
        variants += [''] * (len(layouts) - len(variants))
        index = kb.get('active_layout_index')
        if type(index) is not int or not 0 <= index < len(layouts):
            raise ValueError('Invalid active keyboard layout index: ' + repr(name))
        result.append(dict(name=name, pairs=list(zip(layouts, variants)), index=index, main=kb.get('main') is True))
    if not result: raise ValueError('No usable keyboard was found')
    if sum(k['main'] for k in result) > 1: raise ValueError('Multiple main keyboards reported')
    return result


def label(pair):
    return pair[0] + ('(' + pair[1] + ')' if pair[1] else '')


def acquire_lock():
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    if not runtime.is_absolute() or not re.fullmatch(r'[A-Za-z0-9_.-]+', signature):
        raise ValueError('Run switch inside the Hyprland session')
    info = runtime.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError('Runtime directory is not owner controlled')
    fd = os.open(runtime / ('gup-keyboard-global-' + signature + '.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_size or info.st_mode & 0o022:
            raise ValueError('Unsafe keyboard operation lock')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd); raise


def notify(text):
    try:
        subprocess.run(['notify-send', '-u', 'low', '-i', 'input-keyboard', 'kb_layout: ' + text],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.TimeoutExpired): pass  # Optional presentation, never the mutation oracle.


def main():
    if sys.argv[1:] in [['-h'], ['--help']]: print(USAGE); return 0
    if len(sys.argv) != 2 or sys.argv[1] not in ['status', 'switch']:
        print(USAGE, file=sys.stderr); return 2
    lock = None; started = False
    try:
        if sys.argv[1] == 'switch': lock = acquire_lock()
        keyboards = devices(); primary = next((k for k in keyboards if k['main']), keyboards[0])
        if sys.argv[1] == 'status': print(label(primary['pairs'][primary['index']])); return 0
        target_index = (primary['index'] + 1) % len(primary['pairs']); target = primary['pairs'][target_index]
        plan = []
        for kb in keyboards:
            if target not in kb['pairs']:
                print('Skipping %s: target %s is not configured' % (repr(kb['name']), label(target))); continue
            index = target_index if kb is primary else kb['pairs'].index(target)
            if index != kb['index']: plan.append((kb, index))
        print('Current layout: ' + label(primary['pairs'][primary['index']]))
        print('Number of layouts: ' + str(len(primary['pairs'])))
        print('Next layout: ' + label(target))
        if not plan: print('NO_CHANGE: keyboards already use ' + label(target)); return 0
        for kb, index in plan:
            started = True
            reply = query(['hyprctl', 'switchxkblayout', kb['name'], str(index)])
            if reply != 'ok': raise ValueError('Compositor rejected %s: %s' % (repr(kb['name']), repr(reply)))
        observed = {k['name']: k for k in devices()}
        for kb, index in plan:
            actual = observed.get(kb['name'])
            if actual is None or actual['pairs'] != kb['pairs'] or actual['index'] != index:
                raise ValueError('Keyboard readback did not confirm target: ' + repr(kb['name']))
        print('APPLIED: ' + label(target)); notify(label(target)); return 0
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as error:
        prefix = 'PARTIAL_OR_UNKNOWN: ' if started else 'Keyboard layout failed: '
        print(prefix + str(error), file=sys.stderr); return 1
    finally:
        if lock is not None: os.close(lock)


raise SystemExit(main())
PY
