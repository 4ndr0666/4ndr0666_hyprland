#!/usr/bin/env bash
# Terminate the process that owns the active Hyprland window.
exec python3 - "$@" <<'PY'
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys


def active_window():
    result = subprocess.run(['hyprctl', '-j', 'activewindow'], timeout=4,
                            capture_output=True, text=True, check=True)
    window = json.loads(result.stdout)
    if not isinstance(window, dict):
        raise ValueError('Invalid active window reply')
    pid, address = window.get('pid'), window.get('address')
    if type(pid) is not int or pid <= 1 or not isinstance(address, str) or not re.fullmatch(r'0x[0-9a-fA-F]+', address):
        raise ValueError('No valid active window process')
    return pid, address


def terminate_active():
    pid, address = active_window()
    descriptor = os.pidfd_open(pid)
    try:
        uid_line = next((line for line in Path(f'/proc/{pid}/status').read_text().splitlines()
                         if line.startswith('Uid:')), '')
        uid = str(os.getuid())
        if uid_line.split()[1:3] != [uid, uid]:
            raise ValueError('The active window process is not owned by this user')
        if active_window() != (pid, address):
            raise ValueError('The active window changed before termination')
        signal.pidfd_send_signal(descriptor, signal.SIGTERM)
    finally:
        os.close(descriptor)


def main():
    argparse.ArgumentParser(description='Send SIGTERM to the focused Hyprland window process.').parse_args()
    try:
        terminate_active()
    except (AttributeError, ValueError, OSError, subprocess.SubprocessError) as error:
        message = str(error)
        print(f'Terminate active process: {message}', file=sys.stderr)
        try:
            subprocess.run(['notify-send', '-u', 'low', '-i', 'dialog-error',
                            'Terminate active process', message],
                           timeout=3, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
        return 1
    return 0


raise SystemExit(main())
PY
