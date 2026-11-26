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
import tempfile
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
                    if command[0] == 'get_property' and reply.get('error') == 'property unavailable':
                        return None
                    raise ValueError(f'{command}: {reply.get("error")}')
                return reply.get('data')
        raise ValueError(f'MPV did not acknowledge {command}')


def wait_for(label, read, matches, timeout=4):
    deadline = time.monotonic() + timeout
    actual = None
    while time.monotonic() < deadline:
        try:
            actual = read()
            if matches(actual):
                return actual
        except (FileNotFoundError, ConnectionRefusedError):
            pass
        except (OSError, ValueError) as error:
            raise ValueError(f'{label}: {error}') from error
        time.sleep(0.05)
    raise ValueError(f'{label}: last observed {actual!r}')


def window_state_matches(state, required):
    if any(state[key] != value for key, value in required.items()):
        return False
    should_pin = not state['pause'] and (state['fullscreen'] or state['window-maximized'])
    return state['ontop'] == should_pin


def playback_ready(state):
    position = state['time-pos']
    return (bool(state['current-vo']) and state['width'] == 320 and state['height'] == 180
            and isinstance(position, (int, float)) and position > 0.25)


def check_player(runtime, endpoint, output):
    automatic = endpoint is None
    ipc = [] if automatic else [f'--input-ipc-server={endpoint}']
    argv = [
        'mpv', '--ontop=no', '--fullscreen=no', '--window-maximized=no', '--pause=no',
        '--terminal=yes', '--msg-color=no', *ipc,
        '--save-watch-history=no', '--save-position-on-quit=no', '--',
        'av://lavfi:testsrc2=size=320x180:rate=24:duration=120',
    ]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT) as player:
        if automatic:
            endpoint = runtime / f'mpv-{player.pid}.sock'

        def send(*command):
            result = player.poll()
            if result is not None:
                raise ValueError(f'test player exited with status {result}')
            return request(endpoint, player.pid, *command)

        def window_state():
            return {key: send('get_property', key)
                    for key in ('pause', 'fullscreen', 'window-maximized', 'ontop')}

        def playback_state():
            return {key: send('get_property', key) for key in (
                'current-vo', 'width', 'height', 'time-pos', 'pause', 'idle-active', 'vo-configured',
            )}

        def check(label, **required):
            state = wait_for(label, window_state, lambda current: window_state_matches(current, required))
            print(f'{label}: {json.dumps(state)}', flush=True)
            return state

        try:
            label = 'Automatic IPC' if automatic else 'Private IPC'
            version = wait_for(f'{label} connection', lambda: send('get_property', 'mpv-version'), bool, timeout=10)
            print(f'{label} connected: {version}', flush=True)
            if automatic:
                return
            log = wait_for(
                'per-player log creation', lambda: Path(send('get_property', 'options/log-file') or ''),
                lambda path: path.parent == runtime and path.is_file()
                and re.fullmatch(rf'mpv-{player.pid}-[0-9]+\.log', path.name),
            )
            print(f'Runtime log: {log}', flush=True)
            playback = wait_for('synthetic video playback', playback_state, playback_ready, timeout=10)
            print(f'Video playback: {json.dumps(playback)}', flush=True)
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
            print('Window policy and per-player log verified', flush=True)
        except (OSError, ValueError):
            print(f'Test player status: {player.poll()!r}, socket exists: {endpoint.exists()}',
                  file=sys.stderr, flush=True)
            size = os.fstat(output.fileno()).st_size
            tail = os.pread(output.fileno(), 4096, max(0, size - 4096)).decode(errors='replace').strip()
            if tail:
                print('Test player output:', tail, sep='\n', file=sys.stderr, flush=True)
            raise
        finally:
            if player.poll() is None:
                player.terminate()
                try:
                    player.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    player.kill()
                    player.wait(timeout=3)


def main():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        raise ValueError('Run from the desktop session with XDG_RUNTIME_DIR set')
    failures = []
    with tempfile.TemporaryDirectory(prefix='mpv-policy-check-', dir='/tmp') as temp:
        path = Path(temp)
        for name, endpoint in (('window policy', path/'ipc.sock'), ('automatic IPC', None)):
            with (path/f'{name}.log').open('w+b') as output:
                try:
                    check_player(Path(runtime), endpoint, output)
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    failures.append(f'{name}: {error}')
    if failures:
        raise ValueError('; '.join(failures))
    print('PASS: MPV logging, on-top transitions, and automatic IPC', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'MPV policy check: {error}', file=sys.stderr)
        raise SystemExit(1)
