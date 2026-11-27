#!/usr/bin/env python3
"""RofiBeats menu and per-session ownership of its MPV child."""

import argparse
from collections import Counter
from contextlib import contextmanager, suppress
import fcntl
import hashlib
import os
from pathlib import Path
import select
import shutil
import socket
import stat
import subprocess
import sys
import tempfile


EXTENSIONS = {'.mp3', '.flac', '.wav', '.ogg', '.mp4'}
STOP_REQUEST = b'rofibeats stop\n'
STOPPED = b'stopped\n'
STATION_LIMIT = 4 * 1024 * 1024


def label(text):
    return ''.join(c if c.isprintable() else f'\\u{ord(c):04x}' for c in text)


def theme_arguments(theme):
    if theme.is_file():
        check = subprocess.run(
            ['rofi', '-no-config', '-dmenu', '-theme', str(theme), '-dump-theme'],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, timeout=5, check=False,
        )
        # Rofi can dump the default theme and return zero after a parse failure.
        if check.returncode == 0 and 'Failed to parse theme:' not in check.stderr:
            return ['-config', str(theme)]
        if check.returncode != 0:
            raise ValueError(f'Rofi theme check exited with status {check.returncode}: {check.stderr.strip()}')
        detail = check.stderr.strip()
    else:
        detail = f'Theme missing: {theme}'
    print(f'RofiBeats: {detail}\nRofiBeats: opening the default menu.', file=sys.stderr)
    return ['-no-config']


def menu(theme, prompt, rows=None):
    argv = [
        'rofi', '-i', '-dmenu', *theme_arguments(theme),
        '-theme-str', f'entry {{ placeholder: "{prompt}"; }}',
    ]
    if rows is not None:
        if not rows:
            return None
        argv += ['-format', 'i', '-no-custom']
        choices = '\n'.join(label(row) for row in rows) + '\n'
    else:
        argv += ['-lines', '0']
        choices = ''
    result = subprocess.run(argv, input=choices, stdout=subprocess.PIPE, text=True)
    if result.returncode == 1:
        return None
    if result.returncode:
        raise ValueError(f'Rofi exited with status {result.returncode}')
    answer = result.stdout.removesuffix('\n')
    if rows is None:
        return answer or None
    if not answer.isascii() or not answer.isdecimal() or len(answer) > 12:
        raise ValueError('Invalid menu selection')
    index = int(answer)
    if index >= len(rows):
        raise ValueError('Menu selection is out of range')
    return index


def notify(home, title, detail=None):
    argv = ['notify-send', '-u', 'normal', '-i', str(home / '.config/swaync/icons/music.png'),
            '--', title]
    if detail is not None:
        argv.append(label(detail))
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(argv, stdin=subprocess.DEVNULL, timeout=2, check=False)


def local_tracks(root):
    def collect(folder, ancestors):
        info = folder.stat()
        identity = (info.st_dev, info.st_ino)
        if identity in ancestors:
            return
        with os.scandir(folder) as files:
            for entry in files:
                path = Path(entry.path)
                if entry.is_dir():
                    yield from collect(path, ancestors | {identity})
                elif path.suffix.lower() in EXTENSIONS and entry.is_file():
                    yield path

    return list(collect(root, set())) if root.is_dir() else []


def track_labels(root, tracks):
    counts = Counter(track.name for track in tracks)
    return [str(track.relative_to(root)) if counts[track.name] > 1 else track.name for track in tracks]


def read_station_file(path, *, writable=False):
    try:
        flags = os.O_RDONLY | os.O_NONBLOCK
        if writable:
            flags |= os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags), 'rb') as stream:
            st = os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode):
                raise ValueError('Station list is not a regular file')
            if writable and (st.st_uid != os.getuid() or st.st_nlink != 1):
                raise ValueError('Station list is foreign or hard-linked')
            raw = stream.read(STATION_LIMIT + 1)
            if len(raw) > STATION_LIMIT:
                raise ValueError('Station list exceeds 4 MiB')
            return raw, stat.S_IMODE(st.st_mode)
    except FileNotFoundError:
        return b'', None


def station_rows(raw):
    rows = []
    for index, line in enumerate(raw.splitlines(keepends=True)):
        title, _, url = line.rstrip(b'\r\n').partition(b'|')
        if title:
            rows.append((index, os.fsdecode(title), os.fsdecode(url)))
    return rows


def station_labels(rows):
    counts = Counter(title for _, title, _ in rows)
    return [f'{title} [row {index + 1}]' if counts[title] > 1 else title
            for index, title, _ in rows]


@contextmanager
def lock(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'r+b') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o077):
            raise ValueError(f'Unsafe lock file: {path}')
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another RofiBeats action is in progress') from None
        yield


def write_station_file(path, before, after):
    if len(after) > STATION_LIMIT:
        raise ValueError('Station list would exceed 4 MiB')
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock(path.with_name(path.name + '.lock')):
        if read_station_file(path, writable=True) != before:
            raise ValueError('Station list changed while the menu was open')
        fd, name = tempfile.mkstemp(prefix='.rofibeats-', dir=path.parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                os.fchmod(stream.fileno(), before[1] if before[1] is not None else 0o600)
                stream.write(after)
                stream.flush()
                os.fsync(stream.fileno())
            if read_station_file(path, writable=True) != before:
                raise ValueError('Station list changed before saving')
            os.replace(name, path)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(name)


def manage(home, theme, stations):
    choice = menu(theme, '🛠️ Manage Music List', ['Add Music', 'Remove Music', 'View List'])
    if choice is None:
        return
    before = read_station_file(stations, writable=choice != 2)
    raw, _ = before
    if choice == 0:
        title = menu(theme, '🎼 Enter Music Title')
        if not title:
            return
        url = menu(theme, '🔗 Enter Music URL')
        if not url:
            return
        if '|' in title or any(ord(c) < 32 or ord(c) == 127 for c in title + url):
            raise ValueError('Station fields must be single lines and titles cannot contain |')
        separator = b'\n' if raw and not raw.endswith(b'\n') else b''
        write_station_file(stations, before, raw + separator + os.fsencode(f'{title}|{url}\n'))
        notify(home, 'Added', title)
        return
    rows = station_rows(raw)
    prompt = '🗑️ Select Music to Remove' if choice == 1 else '📜 Online Music List'
    selected = menu(theme, prompt, station_labels(rows))
    if choice == 1 and selected is not None:
        index, title, _ = rows[selected]
        lines = raw.splitlines(keepends=True)
        del lines[index]
        write_station_file(stations, before, b''.join(lines))
        notify(home, 'Removed', title)


def player_directory():
    runtime = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}')
    session = tuple(os.environ.get(k, '') for k in ('HYPRLAND_INSTANCE_SIGNATURE', 'WAYLAND_DISPLAY', 'DISPLAY'))
    if not runtime.is_absolute() or not any(session):
        raise ValueError('Start RofiBeats inside your graphical session')
    info = runtime.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError('RofiBeats needs a user-owned runtime directory')
    fingerprint = hashlib.sha256(os.fsencode('\0'.join(session))).hexdigest()[:20]
    directory = runtime / ('rofibeats-' + fingerprint)
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('RofiBeats control directory must be private')
    return directory


def remove_socket(path, identity):
    with suppress(FileNotFoundError):
        if os.path.samestat(path.lstat(), identity):
            path.unlink()


def stop_owned(path):
    try:
        identity = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISSOCK(identity.st_mode) or identity.st_uid != os.getuid():
        raise ValueError('Unexpected RofiBeats control socket entry')
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(9)
        try:
            client.connect(str(path))
        except (ConnectionRefusedError, FileNotFoundError):
            remove_socket(path, identity)
            return False
        client.sendall(STOP_REQUEST)
        with client.makefile('rb') as response:
            if response.readline(32) != STOPPED:
                if not path.exists():
                    return False
                raise ValueError('RofiBeats player did not confirm stop')
    return True


def finish_child(child, ipc):
    # MPV's inherited IPC client exits when we close its peer. Any escalation
    # uses our direct, unreaped child handle, never a process lookup or stored PID.
    ipc.close()
    try:
        return child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.terminate()
    try:
        return child.wait(timeout=2)
    except subprocess.TimeoutExpired:
        child.kill()
        return child.wait(timeout=1)


def serve_player(listener, ipc, child, path, identity):
    # Drain MPV's asynchronous IPC events until the player exits.
    while child.poll() is None:
        ready, _, _ = select.select([listener, ipc], [], [], 0.25)
        if ipc in ready and not ipc.recv(16384):
            break
        if listener not in ready:
            continue
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(0.5)
            try:
                with peer.makefile('rb') as request:
                    message = request.readline(32)
            except (TimeoutError, ConnectionResetError):
                continue
            if message != STOP_REQUEST:
                continue
            finish_child(child, ipc)
            remove_socket(path, identity)
            with suppress(BrokenPipeError, ConnectionResetError):
                peer.sendall(STOPPED)
            return 0
    return finish_child(child, ipc)


def play(home, text, options, media):
    player = shutil.which('mpv')
    if player is None:
        raise ValueError('MPV is required for playback')
    directory = player_directory()
    path = directory / 'control'
    ipc, inherited = socket.socketpair()
    with socket.socket(socket.AF_UNIX) as listener, ipc, inherited:
        identity = None
        child = None
        try:
            with lock(directory / 'lock'):
                stop_owned(path)
                listener.bind(str(path))
                identity = path.lstat()
                listener.listen()
                child = subprocess.Popen(
                    [player, '--no-video', f'--input-ipc-client=fd://{inherited.fileno()}',
                     *options, '--', *media],
                    pass_fds=(inherited.fileno(),), stdin=subprocess.DEVNULL,
                )
                inherited.close()
            notify(home, 'Starting playback', text)
            return serve_player(listener, ipc, child, path, identity)
        finally:
            try:
                if child is not None and child.poll() is None:
                    finish_child(child, ipc)
            finally:
                if identity is not None:
                    remove_socket(path, identity)


def main():
    parser = argparse.ArgumentParser(description='Play local tracks or online stations with RofiBeats.')
    parser.parse_args()
    home = Path.home()
    music = home / 'Music'
    rofi = home / '.config/rofi'
    theme = rofi / 'config-rofi-Beats.rasi'
    menu_theme = rofi / 'config-rofi-Beats-menu.rasi'
    stations = rofi / 'online_music.list'
    choice = menu(menu_theme, '🎧 RofiBeats Menu', [
        'Play from Online Stations', 'Play from Music directory',
        'Shuffle Play from Music directory', 'Stop RofiBeats', 'Manage Music List',
    ])
    if choice == 0:
        rows = sorted(station_rows(read_station_file(stations)[0]), key=lambda row: row[1])
        if not rows:
            notify(home, 'No online music found', 'Add some with Manage Music')
        index = menu(theme, '🌐 Choose Online Station', station_labels(rows))
        if index is not None:
            _, title, url = rows[index]
            if not url or '\0' in url:
                raise ValueError(f'URL not found or invalid for {label(title)}')
            return play(home, title, ['--shuffle'], [url])
    elif choice == 1:
        tracks = local_tracks(music)
        names = track_labels(music, tracks)
        if not names:
            notify(home, 'No local music found', str(music))
        index = menu(theme, '🎵 Choose Local Music', names)
        if index is not None:
            return play(home, names[index], [f'--playlist-start={index}', '--loop-playlist'], tracks)
    elif choice == 2:
        if not music.is_dir():
            raise ValueError(f'Music directory not found: {music}')
        return play(home, 'Shuffle Play local music', ['--shuffle', '--loop-playlist'], [music])
    elif choice == 3:
        directory = player_directory()
        with lock(directory / 'lock'):
            stopped = stop_owned(directory / 'control')
        notify(home, 'Music stopped' if stopped else 'No RofiBeats playback is running')
    elif choice == 4:
        manage(home, menu_theme, stations)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f'RofiBeats: {error}', file=sys.stderr)
        notify(Path.home(), 'RofiBeats', str(error))
        raise SystemExit(1)
