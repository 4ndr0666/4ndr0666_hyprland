#!/usr/bin/env python3
"""Discover the current user's real mpv IPC sockets and queue a file safely.

Linux /proc plus SO_PEERCRED identify actual mpv endpoints; socket filenames,
shared /tmp placement and unrelated same-user sockets are not identity proof.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import struct
import subprocess
import sys
import time


def is_mpv(pid, proc=Path('/proc')):
    folder = proc / str(pid)
    try:
        executable = Path(os.readlink(folder / 'exe')).name.removesuffix(' (deleted)')
        return folder.stat().st_uid == os.getuid() and executable == 'mpv'
    except OSError:
        return False


def discover(proc=Path('/proc')):
    owners = {}
    for folder in proc.iterdir():
        if not folder.name.isdecimal() or not is_mpv(int(folder.name), proc):
            continue
        try:
            for fd in (folder / 'fd').iterdir():
                try:
                    link = os.readlink(fd)
                except OSError:
                    continue
                if link.startswith('socket:[') and link.endswith(']'):
                    owners.setdefault(link[8:-1], set()).add(int(folder.name))
        except OSError:
            continue
    result = {}
    for row in (proc / 'net/unix').read_text().splitlines()[1:]:
        fields = row.split(maxsplit=7)
        if len(fields) != 8 or fields[6] not in owners or fields[4] != '0001':
            continue
        path = fields[7]
        if not path.startswith('/') or any(ord(c) < 32 or ord(c) == 127 for c in path):
            continue  # Not representable safely in a line-based Wofi menu.
        try:
            st = Path(path).lstat()
            if stat.S_ISSOCK(st.st_mode) and st.st_uid == os.getuid():
                result.setdefault(path, set()).update(owners[fields[6]])
        except OSError:
            continue
    return result


def verified_peer(client, path, owners):
    client.settimeout(2)
    client.connect(path)
    credentials = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i'))
    pid, uid, _gid = struct.unpack('3i', credentials)
    if uid != os.getuid() or pid not in owners or not is_mpv(pid):
        raise ValueError('Connected peer is not the discovered mpv owner')
    return pid


def request(client, command, request_id):
    client.settimeout(2)
    client.sendall((json.dumps({'command': command, 'request_id': request_id}) + '\n').encode())
    pending = b''
    received = 0
    deadline = time.monotonic() + 2
    while received < 65536:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        client.settimeout(remaining)
        data = client.recv(min(4096, 65536 - received))
        if not data:
            break
        pending += data
        received += len(data)
        while b'\n' in pending:
            row, pending = pending.split(b'\n', 1)
            reply = json.loads(row)
            if not isinstance(reply, dict) or reply.get('request_id') != request_id:
                continue
            if reply.get('error') != 'success':
                raise ValueError(f"mpv rejected request: {reply.get('error')}")
            return reply.get('data')
    raise TimeoutError('mpv did not acknowledge the request')


def queue(path, media):
    candidates = discover()
    if path not in candidates:
        raise ValueError('Selected socket is not an accessible mpv endpoint owned by this user')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        verified_peer(client, path, candidates[path])
        try:
            request(client, ['loadfile', media, 'append-play'], 1)
        except TimeoutError as exc:
            raise TimeoutError('mpv did not acknowledge: queue outcome unknown, inspect before retrying') from exc


def set_all_paused(paused):
    candidates = discover()
    attempted = set()
    confirmed = set()
    unverified = {}
    for path, owners in sorted(candidates.items()):
        if owners <= attempted:
            continue
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                pid = verified_peer(client, path, owners)
                if pid in attempted:
                    continue
                attempted.add(pid)
                request(client, ['set_property', 'pause', paused], 1)
                if request(client, ['get_property', 'pause'], 2) is not paused:
                    raise ValueError('mpv returned a different pause state')
                confirmed.add(pid)
        except (OSError, ValueError) as exc:
            unverified[path] = (owners, str(exc))
    failures = {path: error for path, (owners, error) in unverified.items() if not owners <= confirmed}
    return confirmed, failures


def describe_all_players(paused):
    confirmed, failures = set_all_paused(paused)
    if not confirmed and not failures:
        print('No accessible MPV IPC endpoints found.')
        return 0
    verb = 'Paused' if paused else 'Resumed'
    message = f'{verb} {len(confirmed)} MPV player(s).'
    print(message)
    for path, error in failures.items():
        print(f'mpv IPC: {path!r}: unverified: {error}', file=sys.stderr)
    if not paused and confirmed and not failures and shutil.which('notify-send'):
        try:
            subprocess.run(['notify-send', '▶ Play All', message], check=False, timeout=3)
        except (OSError, subprocess.SubprocessError):
            pass  # Notification is optional; the IPC results are authoritative.
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('list')
    sub.add_parser('play-all', help='Resume every accessible MPV player')
    sub.add_parser('pause-all', help='Pause every accessible MPV player')
    p = sub.add_parser('queue'); p.add_argument('socket'); p.add_argument('media')
    args = parser.parse_args()
    try:
        if args.action == 'list':
            for path in sorted(discover()): print(path)
        elif args.action == 'queue':
            queue(args.socket, args.media)
        else:
            return describe_all_players(args.action == 'pause-all')
        return 0
    except (OSError, ValueError) as exc:
        print(f'mpv IPC: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
