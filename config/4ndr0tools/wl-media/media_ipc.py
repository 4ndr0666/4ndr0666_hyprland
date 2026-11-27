#!/usr/bin/env python3
"""Discover the current user's real mpv IPC sockets and queue a file safely.

Linux /proc plus SO_PEERCRED identify actual mpv endpoints; socket filenames,
shared /tmp placement and unrelated same-user sockets are not identity proof.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import stat
import struct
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


def queue(path, media):
    candidates = discover()
    if path not in candidates:
        raise ValueError('Selected socket is not an accessible mpv endpoint owned by this user')
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2)
        client.connect(path)
        pid, uid, _gid = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))
        if uid != os.getuid() or pid not in candidates[path] or not is_mpv(pid):
            raise ValueError('Connected peer is not the discovered mpv owner; nothing queued')
        client.sendall((json.dumps({'command': ['loadfile', media, 'append-play'], 'request_id': 1}) + '\n').encode())
        pending = b''
        received = 0
        deadline = time.monotonic() + 2
        while received < 65536:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('mpv acknowledgement deadline expired; queue outcome unknown')
            client.settimeout(remaining)
            data = client.recv(4096)
            if not data:
                break
            pending += data
            received += len(data)
            while b'\n' in pending:
                row, pending = pending.split(b'\n', 1)
                reply = json.loads(row)
                if reply.get('request_id') == 1:
                    if reply.get('error') != 'success':
                        raise ValueError(f"mpv rejected queue request: {reply.get('error')}")
                    return
        raise ValueError('mpv did not acknowledge the queue request; queue outcome unknown, inspect before retrying')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('list')
    p = sub.add_parser('queue'); p.add_argument('socket'); p.add_argument('media')
    args = parser.parse_args()
    try:
        if args.action == 'list':
            for path in sorted(discover()): print(path)
        else:
            queue(args.socket, args.media)
        return 0
    except (OSError, ValueError) as exc:
        print(f'mpv IPC: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
