#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Start a current-compositor lock client before optional network work.
set -Eeuo pipefail

case "${1-}" in
    -h|--help)
        printf '%s\n' 'Usage: LockScreen.sh' 'Request the current session lock, then refresh weather within a deadline.' 'A started client does not prove the display is locked. Hypridle policy and ownership remain unchanged.'
        exit 0 ;;
    '') ;;
    *) printf '%s\n' 'Usage: LockScreen.sh' >&2; exit 2 ;;
esac
if (($# > 0)); then printf '%s\n' 'Usage: LockScreen.sh' >&2; exit 2; fi

active_pid=''
stop_active() {
    if [[ -n "$active_pid" ]]; then
        # GNU timeout owns this child group. Never signal a user-owned daemon.
        kill -TERM -- "-$active_pid" 2>/dev/null || kill -TERM "$active_pid" 2>/dev/null || true
        wait "$active_pid" 2>/dev/null || true
        active_pid=''
    fi
}
trap stop_active EXIT
trap 'stop_active; exit 130' INT
trap 'stop_active; exit 143' TERM

run_bounded() {
    local result=0
    timeout --kill-after=2s "$@" &
    active_pid=$!
    wait "$active_pid" || result=$?
    active_pid=''
    return "$result"
}

# This client must outlive wrapper cancellation and optional weather cleanup.
# Use -c: a background timeout is not guaranteed to inherit a heredoc on stdin.
lock_request_code=$(cat <<'PYLOCK'
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time


def process_identity(pid, name):
    root = Path('/proc') / str(pid)
    if type(pid) is not int or pid <= 0 or root.stat().st_uid != os.getuid():
        raise ValueError('Process is not owned by the current user')
    fields = (root / 'stat').read_text().rsplit(')', 1)[1].split()
    if fields[0] in ['Z', 'X'] or (root / 'comm').read_text().strip() != name:
        raise ValueError('Process is not a live ' + name)
    return fields[19]


def current_instance(signature, display):
    result = subprocess.run(['hyprctl', '-j', 'instances'], capture_output=True,
                            text=True, timeout=3, check=True)
    rows = json.loads(result.stdout)
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError('Invalid compositor instances reply')
    selected = [r for r in rows if isinstance(r, dict) and
                r.get('instance') == signature and r.get('wl_socket') == display]
    if len(selected) != 1:
        raise ValueError('No unique current compositor; session preserved')
    pid = selected[0]['pid']
    return pid, process_identity(pid, 'Hyprland')


def existing_client(signature, display):
    deadline = time.monotonic() + 2
    for count, path in enumerate(Path('/proc').iterdir()):
        if count > 8192 or time.monotonic() > deadline:
            raise ValueError('Client scan incomplete; no duplicate started')
        if not path.name.isdecimal():
            continue
        try:
            if path.stat().st_uid != os.getuid() or (path / 'comm').read_text().strip() != 'hyprlock':
                continue
            try:
                stamp = process_identity(int(path.name), 'hyprlock')
            except ValueError:
                continue  # Exited/zombie clients cannot satisfy a lock request.
            with (path / 'environ').open('rb') as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError('Lock client context exceeds bound')
            env = dict(item.split(b'=', 1) for item in raw.split(b'\0') if b'=' in item)
            if env.get(b'HYPRLAND_INSTANCE_SIGNATURE') == signature.encode() and env.get(b'WAYLAND_DISPLAY') == display.encode():
                try:
                    if process_identity(int(path.name), 'hyprlock') == stamp:
                        return int(path.name)
                except ValueError:
                    continue  # Client exited or execed during observation.
        except FileNotFoundError:
            continue
    return None


def request_lock():
    if os.geteuid() == 0:
        raise ValueError('Run as the normal desktop user, without sudo')
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    display = os.environ.get('WAYLAND_DISPLAY', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,240}', signature) or not re.fullmatch(r'wayland-[0-9]+', display):
        raise ValueError('Current Hyprland environment is missing or invalid')
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
    if not runtime.is_absolute() or runtime.is_symlink():
        raise ValueError('Owned private XDG_RUNTIME_DIR required')
    info = runtime.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Owned private XDG_RUNTIME_DIR required')
    pid, stamp = current_instance(signature, display)
    key = hashlib.sha256((signature + '/' + display).encode()).hexdigest()[:24]
    fd = os.open(runtime / ('gup-manual-lock-' + key + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise ValueError('Untrusted request lock preserved')
        fcntl.flock(fd, fcntl.LOCK_EX)
        if process_identity(pid, 'Hyprland') != stamp:
            raise ValueError('Compositor changed; no lock client started')
        already = existing_client(signature, display)
        if already:
            print(json.dumps(dict(status='LOCK_CLIENT_ALREADY_RUNNING_PENDING_ACCEPTANCE', pid=already)))
            return 0
        logfd, logname = tempfile.mkstemp(prefix='gup-manual-lock-', suffix='.log', dir=runtime)
        with os.fdopen(logfd, 'wb') as log:
            client = subprocess.Popen(['hyprlock'], stdin=subprocess.DEVNULL, stdout=log,
                                      stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
        # Detect immediate provider/config failures without waiting for unlock.
        time.sleep(0.2)
        code = client.poll()
        if code is not None:
            print('Lock client exited before startup observation; inspect ' + logname, file=sys.stderr)
            return code if code is not None and 0 < code < 126 else 1
        print(json.dumps(dict(status='LOCK_CLIENT_STARTED_PENDING_ACCEPTANCE', pid=client.pid, log=logname)))
        return 0
    finally:
        os.close(fd)


if __name__ == '__main__':
    try:
        raise SystemExit(request_lock())
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as error:
        print('Lock request refused: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
PYLOCK
)
if run_bounded 10s python3 -c "$lock_request_code"; then
    : # Client observed running; physical lock remains unobserved.
else
    result=$?
    printf 'Lock request failed or timed out (exit %d); screen state unconfirmed. Weather skipped.\n' "$result" >&2
    exit "$result"
fi

weather="$HOME/.config/hypr/UserScripts/WeatherWrap.sh"
if [[ -f "$weather" ]]; then
    if run_bounded 15s bash "$weather" >/dev/null 2>&1; then
        :
    else
        result=$?
        printf 'Lock requested; optional weather refresh did not complete (exit %d).\n' "$result" >&2
    fi
fi
exit 0
