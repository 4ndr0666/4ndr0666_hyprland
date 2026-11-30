#!/usr/bin/env python3
"""Personal link dispatchers with literal argv and private document downloads.

The launcher waits for document viewers so their temporary inputs remain valid.
Wallpaper inputs persist in a private content-addressed cache because setbg may
retain a symlink. No packaged files, MIME defaults or theme settings are changed.
"""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit

CHOICES = ('copy url', 'ytf', 'feh', 'mpv', 'mpv loop', 'mpv float',
           'queue yt-dlp', 'queue yt-dlp audio', 'queue download',
           'zathura', 'text editor', 'setbg', 'browser', 'lynx')
VIDEO = {'.mkv', '.webm', '.mp4'}
IMAGE = {'.png', '.jpg', '.jpe', '.jpeg', '.gif', '.webp'}
DOCUMENT = {'.pdf', '.cbz', '.cbr'}
AUDIO = {'.mp3', '.flac', '.opus'}
MEDIA_HOSTS = ('youtube.com', 'youtu.be', 'hooktube.com', 'bitchute.com',
               'videos.lukesmith.xyz', 'odysee.com')


def command(variable, default):
    argv = shlex.split(os.environ.get(variable) or default)
    if not argv or argv[0].startswith('-'):
        raise ValueError(f'Invalid {variable} command')
    return argv


def run(argv, *, data=None, timeout=None):
    # Menus and interactive applications deliberately have no lifetime deadline.
    result = subprocess.run(argv, input=data, text=True, timeout=timeout, check=False)
    if result.returncode:
        raise ValueError(f'{Path(argv[0]).name} exited with {result.returncode}')


def menu(prompt, rows=()):
    if shutil.which('wofi'):
        argv = ['wofi', '--dmenu', '--prompt', prompt, '--width', '500', '--lines', '15']
    elif shutil.which('dmenu'):
        argv = ['dmenu', '-i', '-p', prompt]
    else:
        raise ValueError('A chooser requires wofi or dmenu')
    result = subprocess.run(argv, input='\n'.join(rows), text=True, capture_output=True, check=False)
    if result.returncode:
        return ''
    return result.stdout.rstrip('\n')


def clipboard():
    argv = ['wl-paste', '--no-newline'] if shutil.which('wl-paste') else ['xclip', '-o']
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=3, check=False)
        return result.stdout.rstrip('\n') if result.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def local_file(feed):
    parsed = urlsplit(feed)
    if parsed.scheme == 'file':
        if parsed.netloc not in ('', 'localhost'):
            raise ValueError('Remote file:// hosts are unsupported')
        path = Path(unquote(parsed.path))
    elif parsed.scheme:
        return None
    else:
        path = Path(feed).expanduser()
    return path.resolve(strict=True) if path.is_file() else None


def http_url(feed):
    parsed = urlsplit(feed)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('A download requires an HTTP(S) URL or an existing local file')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError('Use a URL without embedded credentials')
    return parsed


@contextmanager
def document(feed, extension):
    local = local_file(feed)
    if local is not None:
        yield local
        return
    http_url(feed)
    # The URL basename never selects a path. Each invocation owns its directory.
    with tempfile.TemporaryDirectory(prefix='4ndr0-document-') as folder:
        path = Path(folder)/('document'+extension)
        with path.open('xb') as stream:
            result = subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                '--proto', '=http,https', '--proto-redir', '=http,https', '--connect-timeout', '15',
                '--max-time', '120', '--max-filesize', '134217728', '--', feed],
                stdout=stream, check=False, timeout=125)
        if result.returncode:
            raise ValueError(f'Document download failed (curl exit {result.returncode})')
        yield path


def file_digest(stream):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(65536), b''):
        digest.update(chunk)
    return digest.hexdigest()


def wallpaper_copy(path):
    root = Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')
    if not root.is_absolute():
        raise ValueError('XDG_CACHE_HOME must be absolute')
    folder = root/'4ndr0tools'/'dispatch'
    # Reject symlinked or foreign-owned cache components below the home/cache root.
    for parent in (root, root/'4ndr0tools', folder):
        try:
            parent.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            pass
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise ValueError('Wallpaper cache must be an owner-controlled directory')
    with tempfile.NamedTemporaryFile(prefix='.incoming-', dir=folder) as stream:
        hasher = hashlib.sha256()
        with path.open('rb') as source:
            for chunk in iter(lambda: source.read(65536), b''):
                stream.write(chunk)
                hasher.update(chunk)
        stream.flush()
        digest = hasher.hexdigest()
        target = folder/(digest+path.suffix)
        try:
            os.link(stream.name, target)
        except FileExistsError:
            descriptor = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as current:
                info = os.fstat(current.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError('Unreviewed wallpaper cache entry preserved')
                if file_digest(current) != digest:
                    raise ValueError('Wallpaper cache content changed; preserved')
    return target


def automatic(feed):
    local = local_file(feed)
    parsed = urlsplit(feed)
    suffix = (local if local else Path(unquote(parsed.path))).suffix.lower()
    host = (parsed.hostname or '').lower()
    media_host = next((domain for domain in MEDIA_HOSTS if host == domain or host.endswith('.'+domain)), None)
    if media_host == 'youtube.com' and not parsed.path.startswith(('/watch', '/playlist', '/shorts')):
        media_host = None
    if suffix in VIDEO or media_host:
        return 'mpv', str(local) if local else feed
    if suffix in IMAGE:
        return 'nsxiv', feed
    if suffix in DOCUMENT:
        return 'zathura', feed
    if suffix in AUDIO:
        return ('mpv', str(local)) if local else ('queue download', feed)
    return ('text editor', str(local)) if local else ('browser', feed)



def text_desktop():
    roots = [Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')]
    roots += [Path(name) for name in os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share').split(':') if name]
    for root in roots:
        if not root.is_absolute():
            raise ValueError('XDG data paths must be absolute')
        path = root/'applications/text.desktop'
        if path.is_file():
            return path
    return None


def dispatch(action, feed, entry):
    terminal = lambda: command('TERMINAL', 'kitty')
    if action == 'copy url':
        run(['wl-copy'] if shutil.which('wl-copy') else ['xclip', '-selection', 'clipboard', '-in'], data=feed, timeout=5)
    elif action == 'ytf':
        # zsh evaluates only this fixed program. The URL is a positional argument.
        run([*terminal(), '-e', 'zsh', '-ic', 'ytf "$1"; read -r "?ENTER to close… "', 'ytf', feed])
    elif action in ('mpv', 'mpv loop', 'mpv float'):
        flags = {'mpv': ['--quiet'], 'mpv loop': ['--quiet', '--loop'],
                 'mpv float': ['--geometry=+0-0', '--autofit=30%', '--title=mpvfloat']}[action]
        run([*(terminal()+['-e'] if action == 'mpv float' else []), 'mpv', *flags, '--', feed])
    elif action in ('queue yt-dlp', 'queue yt-dlp audio', 'queue download'):
        argv = ['qndl', feed]
        if action == 'queue yt-dlp audio':
            argv.append('yt-dlp -o "%(title)s.%(ext)s" -f bestaudio --embed-metadata --restrict-filenames')
        elif action == 'queue download':
            http_url(feed)
            argv.append('curl -LO')
        run(argv, timeout=15)
    elif action in ('feh', 'nsxiv', 'zathura', 'text editor', 'setbg'):
        suffix = Path(unquote(urlsplit(feed).path)).suffix.lower()
        extension = suffix if suffix in IMAGE | DOCUMENT else ('.pdf' if action == 'zathura' else '.txt')
        with document(feed, extension) as path:
            if action == 'text editor':
                desktop = text_desktop()
                argv = ['gio', 'launch', str(desktop), str(path)] if desktop else [*terminal(), '-e', *command('EDITOR', 'vim'), '--', str(path)]
            elif action == 'zathura':
                argv = ['zathura', '--', str(path)]
            elif action == 'feh':
                argv = ['feh', '--sort', 'mtime', '--no-jump-on-resort', '--tap-zones', '--start-at', str(path)]
            elif action == 'nsxiv':
                argv = ['nsxiv', '-a', '--', str(path)]
            else:
                saved = wallpaper_copy(path)
                if os.environ.get('HYPRLAND_INSTANCE_SIGNATURE'):
                    controller = Path.home()/'.config/hypr/UserScripts/WallpaperSelect.sh'
                    option = '--remember-image' if entry == 'wl-handler' else '--set-image'
                    run([str(controller), option, str(saved)], timeout=240)
                    return
                argv = ['setbg', str(saved)] if entry == 'wl-handler' else ['swaybg', '-i', str(saved), '--mode', 'fill']
            if action == 'setbg' and entry != 'wl-handler':
                # swaybg is a persistent wallpaper daemon. Its input is cached.
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            else:
                run(argv)
    elif action == 'browser':
        run([*command('BROWSER', 'firefox'), feed])
    elif action == 'lynx':
        run([*terminal(), '-e', 'lynx', '--', feed])
    else:
        raise ValueError('Unknown dispatch action')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('entry', choices=['linkhandler', 'wl-handler', 'dmenuhandler'])
    parser.add_argument('feed', nargs='?')
    args = parser.parse_args()
    try:
        feed = args.feed if args.feed is not None else clipboard()
        if not feed and args.entry != 'linkhandler':
            feed = menu('Paste URL or Path:')
        if not feed:
            return 0
        if any(ord(c)<32 or ord(c)==127 for c in feed):
            raise ValueError('Expected a single-line URL or path')
        if feed.startswith('-'):
            local = Path(feed)
            if not local.is_file():
                raise ValueError('An option is not a URL')
            feed = str(local.resolve())
        if args.entry == 'linkhandler':
            action, feed = automatic(feed)
        else:
            action = menu('Open it with?', CHOICES)
            if not action:
                return 0
            if action not in CHOICES:
                raise ValueError('The chooser returned an unknown action')
        dispatch(action, feed, args.entry)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as error:
        print(f'Link dispatch stopped: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
