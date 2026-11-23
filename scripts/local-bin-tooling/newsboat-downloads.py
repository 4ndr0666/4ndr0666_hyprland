#!/usr/bin/env python3
"""User-local task-spooler downloads and durable Newsboat handoff."""

import argparse
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


MAX_QUEUE_BYTES = 16 * 1024 * 1024
SCRIPT = Path(__file__).resolve()
CURL = ['curl', '-q', '--fail', '--location', '--silent', '--show-error',
        '--globoff', '--proto', '=http,https', '--proto-redir', '=http,https']


def warn(message):
    print(message, file=sys.stderr, flush=True)


def notify(title, message):
    if not shutil.which('notify-send'):
        return
    try:
        subprocess.run(['notify-send', '--', title, message], timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def xdg(variable, default):
    path = Path(os.environ.get(variable) or Path.home() / default)
    if not path.is_absolute():
        raise ValueError(f'{variable} must be an absolute directory')
    return path


def state_path():
    return xdg('XDG_STATE_HOME', '.local/state') / '4ndr0-newsboat'


def queue_path():
    return xdg('XDG_DATA_HOME', '.local/share') / 'newsboat/queue'


def state_directory():
    root = state_path()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Download state must be a private directory owned by the current user')
    return root


@contextmanager
def state_lock(root, name, nonblocking=False):
    fd = os.open(root / name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'r+b') as lock:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Download lock must be a regular file')
        fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0))
        yield


@contextmanager
def journal(root):
    path = root / 'queue.sqlite3'
    if path.is_symlink() or path.exists() and not path.is_file():
        raise ValueError('Download journal must be a regular file')
    database = sqlite3.connect(path, timeout=10)
    database.row_factory = sqlite3.Row
    try:
        with database:
            database.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY,
                    source BLOB NOT NULL,
                    url BLOB NOT NULL,
                    destination BLOB NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    temporary BLOB,
                    device TEXT,
                    inode TEXT,
                    error TEXT,
                    UNIQUE(source, url, destination)
                )
            """)
        yield database
    finally:
        database.close()


def enclosure_url(url):
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError('Invalid whitespace or control character in URL')
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError('Expected an HTTP(S) download URL')
    return parts


def destination_path(name, base):
    path = Path(name)
    if not name or path.name in ('', '.', '..') or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError('Invalid download destination')
    path = base / path
    # Resolve the parent, leaving the final entry untouched for exclusive publication.
    return path.parent.resolve() / path.name


def download_name(url):
    name = enclosure_url(url).path.rsplit('/', 1)[-1].replace('%20', ' ')
    if not name or name in ('.', '..'):
        raise ValueError('URL does not specify a download filename')
    return name


def read_queue(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except FileNotFoundError:
        return [], [], False
    with os.fdopen(fd, 'rb') as source:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError('Newsboat queue must be a regular file')
        raw = source.read(MAX_QUEUE_BYTES + 1)
    if len(raw) > MAX_QUEUE_BYTES:
        raise ValueError('Newsboat queue exceeds 16 MiB')
    lines = raw.split(b'\n')
    incomplete = bool(lines.pop())
    rows, rejected = [], []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            # Newsboat writes one literal URL followed by a quoted destination.
            # The URL can contain a literal apostrophe, so only parse quotes in the path.
            fields = os.fsdecode(line).split(maxsplit=1)
            url = fields[0]
            enclosure_url(url)
            if len(fields) == 1:
                filename = download_name(url)
            else:
                names = shlex.split(fields[1])
                if len(names) != 1:
                    raise ValueError('Expected one quoted destination')
                filename = names[0]
            target = destination_path(filename, Path.home())
            rows.append((os.fsencode(url), os.fsencode(target)))
        except (OSError, ValueError):
            rejected.append(number)
    return rows, rejected, incomplete


def submit(*arguments):
    spooler = shutil.which('tsp')
    if not spooler and (alternate := shutil.which('ts')):
        # Moreutils also installs ts. Its timestamp filter is not a job queue.
        try:
            version = subprocess.run([alternate, '-V'], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     timeout=3, check=False)
            if version.returncode == 0 and b'task spooler' in version.stdout.lower():
                spooler = alternate
        except subprocess.TimeoutExpired:
            pass
    if not spooler:
        raise ValueError('Task spooler is unavailable (tsp or ts)')
    job = subprocess.run([spooler, sys.executable, str(SCRIPT), *arguments],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, check=False)
    identifier = job.stdout.strip()
    if job.returncode or not re.fullmatch(r'[0-9]+', identifier, re.ASCII):
        raise ValueError('Task spooler did not confirm a job ID')
    return identifier


def import_queue(retry=False, check=False):
    source = queue_path()
    rows, rejected, incomplete = read_queue(source)
    if rejected:
        warn('Newsboat rows retained for review: ' + ', '.join(map(str, rejected)))
    if incomplete:
        warn('Waiting for a newline at the end of the Newsboat queue.')
    if check:
        print(f'{len(rows)} readable row(s), {len(rejected)} malformed row(s).')
        return int(bool(rejected))
    if not rows and not state_path().exists():
        return int(bool(rejected))

    with journal(state_directory()) as database:
        with database:
            database.executemany('INSERT OR IGNORE INTO jobs (source, url, destination) VALUES (?, ?, ?)',
                                 ((os.fsencode(source), url, destination) for url, destination in rows))
            if retry:
                database.execute("UPDATE jobs SET status='pending', error=NULL WHERE status='failed'")
        active = database.execute("SELECT 1 FROM jobs WHERE status IN ('pending', 'downloading', 'ready') LIMIT 1").fetchone()
    if active:
        identifier = submit('drain')
        print(f'Task spooler job {identifier}', flush=True)
    return int(bool(rejected))


def file_identity(info):
    return str(info.st_dev), str(info.st_ino)


def owns(path, identity):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISREG(info.st_mode) and file_identity(info)==identity


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def change(database, identifier, status, temporary=None, identity=(None, None), error=None):
    with database:
        database.execute('UPDATE jobs SET status=?, temporary=?, device=?, inode=?, error=? WHERE id=?',
                         (status, os.fsencode(temporary) if temporary else None, *identity, error, identifier))


@contextmanager
def staging(target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(target):
        raise FileExistsError('Destination already exists')
    fd, path = tempfile.mkstemp(prefix='.4ndr0-download-', dir=target.parent)
    with os.fdopen(fd, 'wb') as stream:
        yield Path(path), stream


def fetch(url, stream):
    result = subprocess.run([*CURL, '--', url], stdout=stream, check=False)
    if result.returncode:
        raise OSError(f'curl exited with status {result.returncode}')
    stream.flush()
    os.fsync(stream.fileno())


def publish(temp, target, identity):
    if owns(target, identity):
        sync_directory(target.parent)
        return
    if not owns(temp, identity):
        raise OSError('Staged download is missing or changed')
    os.link(temp, target, follow_symlinks=False)
    sync_directory(target.parent)


def complete(database, row):
    identifier = row['id']
    url = os.fsdecode(row['url'])
    target = Path(os.fsdecode(row['destination']))
    temp = Path(os.fsdecode(row['temporary'])) if row['temporary'] else None
    identity = (row['device'], row['inode'])
    if row['status'] == 'done':
        # Finalize a staging file left by an interruption after publication.
        if temp and owns(temp, identity):
            temp.unlink()
        change(database, identifier, 'done')
        return

    try:
        if row['status'] != 'ready':
            if temp and owns(temp, identity):
                temp.unlink()
            with staging(target) as (temp, stream):
                identity = file_identity(os.fstat(stream.fileno()))
                change(database, identifier, 'downloading', temp, identity)
                fetch(url, stream)
            sync_directory(target.parent)
            change(database, identifier, 'ready', temp, identity)
        publish(temp, target, identity)
        change(database, identifier, 'done', temp, identity)
    except OSError as error:
        if temp and owns(target, identity):
            # Publication happened. Keep the prepared journal and reconcile on the next run.
            raise
        if temp and owns(temp, identity):
            temp.unlink()
        change(database, identifier, 'failed', error=error.strerror or str(error))
        warn(f'Download {identifier} failed; retained for retry.')
        return False
    if temp and owns(temp, identity):
        temp.unlink()
    change(database, identifier, 'done')
    notify('Download complete', target.name)
    return True


def drain():
    root = state_directory()
    with state_lock(root, 'drain.lock'), journal(root) as database:
        rows = database.execute("""
            SELECT * FROM jobs WHERE status IN ('pending','downloading','ready')
            OR (status='done' AND temporary IS NOT NULL) ORDER BY id
        """).fetchall()
        failures = sum(complete(database, row) is False for row in rows)
    return int(bool(failures))


def show_status():
    if not (state_path() / 'queue.sqlite3').is_file():
        print('No recorded Newsboat downloads.')
        return 0
    with journal(state_directory()) as database:
        for item in database.execute('SELECT id, destination, status, error FROM jobs ORDER BY id'):
            label = Path(os.fsdecode(item['destination'])).name
            detail = f" ({item['error']})" if item['error'] else ''
            print(f"{item['id']} {item['status']} {label!r}{detail}")
    return 0


def watch():
    root = state_directory()
    with state_lock(root, 'watch.lock', nonblocking=True):
        previous = None
        while True:
            try:
                info = queue_path().stat()
                revision = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            except FileNotFoundError:
                revision = ()
            if revision != previous:
                previous = revision
                try:
                    import_queue()
                except (OSError, ValueError, sqlite3.Error) as error:
                    warn(f'Newsboat handoff deferred: {error}')
            time.sleep(1)


def direct(url, command):
    if not url or url.startswith('-') or any(ord(char) < 32 or ord(char) == 127 for char in url):
        raise ValueError('Expected a download URL')
    argv = shlex.split(command) if command else ['yt-dlp', '--embed-metadata', '-ic']
    if not argv or argv[0].startswith('-'):
        raise ValueError('Expected a downloader command')
    if argv == ['curl', '-LO']:
        target = destination_path(download_name(url), Path.cwd())
        identifier = submit('run-curl', url, str(target))
    else:
        if Path(argv[0]).name == 'yt-dlp':
            argv.append('--')
        identifier = submit('run-direct', url, *argv)
    print(identifier, flush=True)
    notify('Download queued', f'Task spooler job {identifier}')
    return 0


def run_curl(url, path):
    enclosure_url(url)
    target = Path(path)
    temp, identity = None, (None, None)
    try:
        with staging(target) as (temp, stream):
            identity = file_identity(os.fstat(stream.fileno()))
            fetch(url, stream)
        publish(temp, target, identity)
    finally:
        if temp and owns(temp, identity):
            temp.unlink()
    notify('Download complete', target.name)
    return 0


def run_direct(url, argv):
    result = subprocess.run([*argv, url], check=False)
    if result.returncode == 0:
        notify('Download complete', Path(argv[0]).name)
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    qndl = sub.add_parser('direct', prog='qndl')
    qndl.add_argument('url')
    qndl.add_argument('command', nargs='?', default='')
    newsboat = sub.add_parser('newsboat', prog='queueandnotify')
    options = newsboat.add_mutually_exclusive_group()
    options.add_argument('--check', action='store_true', help='read-only queue syntax check')
    options.add_argument('--status', action='store_true', help='show recorded download outcomes')
    options.add_argument('--retry', action='store_true', help='resubmit failed records')
    sub.add_parser('watch', prog='podentr')
    sub.add_parser('drain')
    for role in ('run-curl', 'run-direct'):
        worker = sub.add_parser(role)
        worker.add_argument('url')
        if role == 'run-curl':
            worker.add_argument('path')
        else:
            worker.add_argument('argv', nargs=argparse.REMAINDER)

    args = parser.parse_args()
    try:
        if args.action == 'direct':
            return direct(args.url, args.command)
        if args.action == 'newsboat':
            return show_status() if args.status else import_queue(args.retry, args.check)
        if args.action == 'watch':
            try:
                watch()
            except BlockingIOError:
                warn('A Newsboat queue watcher is already running.')
            return 0
        if args.action == 'drain':
            return drain()
        if args.action == 'run-curl':
            return run_curl(args.url, args.path)
        return run_direct(args.url, args.argv)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, sqlite3.Error) as error:
        warn(f'Download queue: {error}')
        if args.action == 'direct':
            notify('Download could not be queued', str(error))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
