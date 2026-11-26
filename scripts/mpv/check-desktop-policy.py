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


def wait_value(read, expected):
    deadline = time.monotonic() + 4
    actual = None
    while time.monotonic() < deadline:
        try:
            actual = read()
            if actual == expected:
                return
        except (FileNotFoundError, ConnectionRefusedError):
            pass
        time.sleep(0.05)
    raise ValueError(f'Expected {expected!r}, observed {actual!r}')


def main():
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    if not runtime:
        raise ValueError('Run from the desktop session with XDG_RUNTIME_DIR set')
    runtime = Path(runtime)
    argv = [
        'mpv', '--ontop=no', '--fullscreen=no', '--pause=no',
        '--save-watch-history=no', '--save-position-on-quit=no', '--',
        'av://lavfi:testsrc2=size=320x180:rate=24:duration=120',
    ]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL) as player:
        endpoint = runtime / f'mpv-{player.pid}.sock'

        def send(*command):
            return request(endpoint, player.pid, *command)

        try:
            wait_value(lambda: send('get_property', 'ontop'), False)
            log = Path(send('get_property', 'options/log-file'))
            if (log.parent != runtime or not re.fullmatch(rf'mpv-{player.pid}-[0-9]+\.log', log.name)
                    or not log.is_file()):
                raise ValueError('The test player has no independent runtime log')
            for key, value, expected in (
                ('fullscreen', True, True), ('pause', True, False),
                ('pause', False, True), ('fullscreen', False, False),
            ):
                send('set_property', key, value)
                wait_value(lambda: send('get_property', 'ontop'), expected)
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
