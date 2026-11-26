#!/usr/bin/env python3
"""Exercise the installed MPV window policy on a synthetic video."""
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import time


def request(path, expected_pid, *command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(1)
        client.connect(str(path))
        peer_pid, uid, _ = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if (peer_pid, uid) != (expected_pid, os.getuid()):
            raise ValueError('IPC peer does not match the test player')
        client.sendall((json.dumps({'command': command, 'request_id': 1})+'\n').encode())
        for line in client.makefile('rb'):
            reply = json.loads(line)
            if reply.get('request_id') == 1:
                if reply.get('error') != 'success':
                    raise ValueError(f'{command}: {reply.get("error")}')
                return reply.get('data')
        raise ValueError(f'MPV did not acknowledge {command}')


def wait_for(label, read, matches):
    deadline = time.monotonic() + 4
    actual = None
    while time.monotonic() < deadline:
        try:
            actual = read()
            if matches(actual):
                return actual
        except (FileNotFoundError, ConnectionRefusedError):
            pass
        time.sleep(0.05)
    raise ValueError(f'{label}: last observed {actual!r}')


def window_state_matches(state, required):
    if any(state[key] != value for key, value in required.items()):
        return False
    should_pin = not state['pause'] and (state['fullscreen'] or state['window-maximized'])
    return state['ontop'] == should_pin


def main():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        raise ValueError('Run from the desktop session with XDG_RUNTIME_DIR set')
    runtime = Path(runtime)
    argv = [
        'mpv', '--ontop=no', '--fullscreen=no', '--window-maximized=no', '--pause=no',
        '--save-watch-history=no', '--save-position-on-quit=no', '--',
        'av://lavfi:testsrc2=size=320x180:rate=24:duration=120',
    ]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL) as player:
        endpoint = runtime / f'mpv-{player.pid}.sock'

        def send(*command):
            return request(endpoint, player.pid, *command)

        def window_state():
            return {key: send('get_property', key)
                    for key in ('pause', 'fullscreen', 'window-maximized', 'ontop')}

        def check(label, **required):
            state = wait_for(label, window_state, lambda current: window_state_matches(current, required))
            print(f'{label}: {json.dumps(state)}', flush=True)
            return state

        try:
            wait_for('video output configured', lambda: send('get_property', 'vo-configured'), bool)
            log = wait_for(
                'per-player log creation', lambda: Path(send('get_property', 'options/log-file')),
                lambda path: path.parent == runtime and path.is_file()
                and re.fullmatch(rf'mpv-{player.pid}-[0-9]+\.log', path.name),
            )
            print(f'Runtime log: {log}', flush=True)
            check('windowed startup', pause=False, fullscreen=False)
            for label, key, value, paused, fullscreen in (
                ('entered fullscreen', 'fullscreen', True, False, True),
                ('paused fullscreen', 'pause', True, True, True),
                ('resumed fullscreen', 'pause', False, False, True),
                ('left fullscreen', 'fullscreen', False, False, False),
            ):
                send('set_property', key, value)
                state = check(label, pause=paused, fullscreen=fullscreen)
            if state['window-maximized']:
                send('set_property', 'window-maximized', False)
            check('restored windowed baseline', pause=False, fullscreen=False, **{'window-maximized': False})
            print(f'PASS: MPV log {log} and fullscreen/pause on-top transitions', flush=True)
        finally:
            if player.poll() is None:
                player.terminate()
                try:
                    player.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    player.kill()
                    player.wait(timeout=3)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'MPV policy check: {error}', file=sys.stderr)
        raise SystemExit(1)
