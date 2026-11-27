#!/usr/bin/env python3
"""Operations used by the personal Thunar custom actions on Hyprland."""
import argparse
import errno
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote, unquote_to_bytes, urlsplit

IMAGE = set('.jpg .jpeg .png .gif .webp .bmp .tif .tiff .svg .ico .heic .avif .auto'.split())
VIDEO = set('.mp4 .mkv .avi .mov .wmv .ts .flv .webm .m4v'.split())
MEDIA = IMAGE | VIDEO | set('.mp3 .flac .opus .ogg .wav .m4a'.split())


class Cancelled(Exception):
    pass


def run(*argv, timeout=None, **kwargs):
    return subprocess.run(argv, check=True, timeout=timeout, **kwargs)


def dialog(*args):
    result = subprocess.run(['zenity', *args], capture_output=True, text=True)
    if result.returncode == 1:
        raise Cancelled
    result.check_returncode()
    return result.stdout.removesuffix('\n')


def confirm(message):
    dialog('--question', '--no-markup', '--text', message)


def require(paths, count=None):
    if not paths or (count is not None and len(paths) != count):
        raise ValueError('Select one item' if count == 1 else 'Select at least one item')
    return paths[0]


def terminal(*argv):
    # xdg-terminal-exec chooses the configured graphical terminal.
    if shutil.which('xdg-terminal-exec'):
        run('xdg-terminal-exec', *argv)
    else:
        run('kitty', *(['-e', *argv] if argv else []))


def fail(exc):
    raise exc


def walk(root, *, nested=True):
    for base, dirs, files in os.walk(root, followlinks=False, onerror=fail):
        dirs[:] = sorted(d for d in dirs if not (Path(base)/d).is_symlink())
        yield from (Path(base)/name for name in sorted(files))
        if not nested:
            break


def convert(paths, extension):
    failed = []
    for path in paths:
        try:
            if not path.is_file():
                raise ValueError('Expected an image file')
            if path.suffix.lower() in ({'.jpg', '.jpeg'} if extension == '.jpeg' else {extension}):
                continue
            with tempfile.TemporaryDirectory(prefix='.thunar-convert-', dir=path.parent) as temp:
                output = Path(temp)/('image'+extension)
                run('ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-i',
                    str(path), '-frames:v', '1', str(output), timeout=120)
                for index in range(10000):
                    target = path.with_name(path.stem + (f'_{index}' if index else '') + extension)
                    try:
                        os.link(output, target)
                    except FileExistsError:
                        continue
                    break
                else:
                    raise ValueError('No unused output name')
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            failed.append(f'{path.name}: {exc}')
    if failed:
        raise ValueError('\n'.join(failed))


def move_files(pairs):
    completed = []
    names = set()
    for src, dest in pairs:
        if dest in names or os.path.lexists(dest):
            raise ValueError(f'Destination already exists: {dest}')
        if dest.is_relative_to(src):
            raise ValueError(f'Cannot move a folder into itself: {src}')
        names.add(dest)
    try:
        for src, dest in pairs:
            # GNU mv -n can exit zero on a collision. Check that the source moved.
            run('mv', '-nT', '--', str(src), str(dest))
            if os.path.lexists(src):
                raise ValueError(f'Destination appeared during move: {dest}')
            completed.append((src, dest))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f'Moved {len(completed)} of {len(pairs)} items. {exc}') from exc


def select_target(paths, destination):
    folder = Path(destination).resolve(strict=True)
    if not folder.is_dir():
        raise ValueError('Select a destination folder')
    return [(p, folder/p.name) for p in paths]


def flatten(root):
    if root.is_symlink() or not root.is_dir() or root == Path('/') or root == Path.home():
        raise ValueError('Select a regular project folder to flatten')
    pairs = [(p, root/p.name) for p in walk(root)
             if p.parent != root and not p.is_symlink() and p.is_file()]
    confirm(f'Move {len(pairs)} nested files into {root} and remove empty subfolders?')
    move_files(pairs)
    for base, _, _ in os.walk(root, topdown=False, onerror=fail):
        if Path(base) != root:
            try:
                Path(base).rmdir()
            except OSError as exc:
                if exc.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                    raise


def shred(paths):
    files, directories = set(), set()
    for path in paths:
        if path in (Path('/'), Path.home()) or path.is_symlink() or path.is_mount():
            raise ValueError('Select ordinary files or project folders to shred')
        if path.is_dir():
            device = path.stat().st_dev
            for base, dirs, names in os.walk(path, followlinks=False, onerror=fail):
                for name in dirs:
                    member = Path(base)/name
                    if member.is_symlink() or member.stat().st_dev != device or member.is_mount():
                        raise ValueError(f'Folder contains a symlink or mount: {member}')
                directories.add(Path(base))
                files.update(Path(base)/name for name in names)
        else:
            files.add(path)
    def verify_file(path):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f'Cannot shred a link or special file: {path}')
    for path in files:
        verify_file(path)
    confirm(f'Shred and permanently delete {len(files)} files and {len(directories)} folders?')
    for path in sorted(files):
        verify_file(path)
        run('shred', '-fuz', '--', str(path))
    for path in sorted(directories, key=lambda p: len(p.parts), reverse=True):
        path.rmdir()


def local_uri_path(uri):
    parsed = urlsplit(uri)
    if parsed.scheme == 'file' and parsed.netloc in ('', 'localhost'):
        path = Path(os.fsdecode(unquote_to_bytes(parsed.path)))
        if path.is_absolute():
            return path
    return None


def recent_media():
    result = run('gio', 'list', '-u', '-a', 'standard::target-uri,recent::modified',
                 'recent:///', timeout=10, capture_output=True, text=True)
    entries = []
    for line in result.stdout.splitlines():
        fields = line.split('\t', 3)
        if len(fields) != 4:
            continue
        uri, _, _, attrs = fields
        values = dict(attr.split('=', 1) for attr in attrs.split(' ') if '=' in attr)
        target = values.get('standard::target-uri', '')
        modified = values.get('recent::modified', '')
        if not re.fullmatch(r'-?[0-9]+', modified):
            continue
        path = local_uri_path(target)
        if path is not None and path.is_file() and path.suffix.lower() in IMAGE | VIDEO:
            entries.append((int(modified), uri, path))
    # GVfs exposes bookmark modification time, which is Thunar's recency,
    # independent of the timestamps on the original media files.
    return sorted(entries, key=lambda item: (-item[0], os.fsencode(item[2]), item[1]))


def play_recent(selected=None):
    entries = recent_media()
    start = None
    if selected:
        if selected.startswith('recent:'):
            # GIO may spell these virtual paths recent:/ID or recent:///ID.
            selection = urlsplit(selected).path
            start = next((path for _, uri, path in entries if urlsplit(uri).path == selection), None)
            if start is None:
                raise ValueError('Selected Recent item is no longer a playable local image or video')
        else:
            selected_path = local_uri_path(selected) if selected.startswith('file:') else Path(selected)
            start = next((path for _, _, path in entries if path == selected_path), None)
    paths = list(dict.fromkeys(path for _, _, path in entries))
    play_ordered(paths, start=start)


def media_files(path, extensions, *, nested):
    if path.is_dir():
        return sorted(p for p in walk(path, nested=nested) if not p.is_symlink() and p.is_file() and p.suffix.lower() in extensions)
    if path.is_file() and path.suffix.lower() in extensions:
        return [path]
    raise ValueError(f'Unsupported media selection: {path}')


def mpv_profile_options():
    # Named profiles are local MPV settings. Passing an unavailable name is
    # fatal, while the action's own playback options also work on their own.
    try:
        result = subprocess.run(['mpv', '--profile=help'], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return ()
    if any(line.split(maxsplit=1)[:1] == [b'playdir'] for line in result.stdout.splitlines()):
        return ('--profile=playdir',)
    return ()


def launch_playlist(paths, *, shuffle, duration, index=None):
    with tempfile.TemporaryDirectory(prefix='thunar-mpv-') as temp:
        playlist = Path(temp)/'selection.m3u'
        # Escaped local URIs keep whitespace, newlines and percent signs literal.
        playlist.write_text('#EXTM3U\n'+''.join(path.as_uri()+'\n' for path in paths), encoding='ascii')
        options = ['--shuffle' if shuffle else '--shuffle=no']
        if index is not None:
            options.append('--playlist-start='+str(index))
        run('mpv', *mpv_profile_options(), *options, '--image-display-duration='+str(duration),
            '--playlist='+str(playlist))


def play(paths):
    if not paths:
        raise ValueError('No playable files found')
    launch_playlist(paths, shuffle=True, duration=5)


def playdir(selected, duration=5.0, *, images_only=False):
    """Open the selected item in a newest-first playlist, keeping earlier items."""
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Image duration must be a positive number of seconds')
    extensions = IMAGE if images_only else IMAGE | VIDEO
    if selected.is_dir():
        # Retain recursive discovery for the original directory CLI.
        folder, start, recursive = selected, None, True
    elif selected.is_file() and selected.suffix.lower() in extensions:
        folder, start, recursive = selected.parent, selected, False
    else:
        raise ValueError(f'Select a supported image, video or folder: {selected}')
    ranked = []
    for path in walk(folder, nested=recursive):
        if path.suffix.lower() not in extensions or (path != start and path.is_symlink()):
            continue
        try:
            info = path.stat()
        except FileNotFoundError:
            continue  # A sibling may have disappeared during discovery.
        if stat.S_ISREG(info.st_mode):
            ranked.append((-info.st_mtime_ns, os.fsencode(path), path))
    ranked.sort()
    paths = [path for _, _, path in ranked]
    play_ordered(paths, start=start, duration=duration)


def play_ordered(paths, *, start=None, duration=5):
    if not paths:
        raise ValueError('No playable images or videos found')
    if start is not None and start not in paths:
        raise ValueError('The selected item disappeared before playback')
    index = paths.index(start) if start is not None else 0
    launch_playlist(paths, shuffle=False, duration=duration, index=index)


def queue(selected):
    helper = Path(__file__).resolve().parents[1]/'wl-media/media_ipc.py'
    listed = run(sys.executable, str(helper), 'list', timeout=10, capture_output=True, text=True)
    sockets = listed.stdout.splitlines()
    if not sockets:
        raise ValueError('Open an MPV player with IPC enabled first')
    socket = sockets[0] if len(sockets) == 1 else dialog('--list', '--title=Queue in MPV', '--column=Player', *sockets)
    if socket not in sockets:
        raise ValueError('Unknown MPV player')
    selections = list(dict.fromkeys(p for item in selected for p in media_files(item, MEDIA, nested=True)))
    for path in selections:
        run(sys.executable, str(helper), 'queue', socket, str(path), timeout=10)


def wallpaper(path):
    scripts = Path.home()/'.config/hypr'
    monitors = json.loads(run('hyprctl', 'monitors', '-j', timeout=5, capture_output=True).stdout)
    focused = [item['name'] for item in monitors if item.get('focused') and not item.get('disabled')]
    if len(focused) != 1 or not path.is_file():
        raise ValueError('Select one image in a Hyprland session with a focused output')
    run('awww', 'query', timeout=5, stdout=subprocess.DEVNULL)
    run(str(scripts/'UserScripts/WallpaperSelect.sh'), '--prepare-image', timeout=45)
    run('awww', 'img', '-o', focused[0], str(path), '--transition-fps', '60',
        '--transition-type', 'any', '--transition-duration', '2',
        '--transition-bezier', '.43,1.19,1,.4', timeout=12)
    run(str(scripts/'scripts/WallustAwww.sh'), str(path), timeout=45)
    run(str(scripts/'scripts/Refresh.sh'), timeout=45)


def mount_iso(path):
    if not path.is_file() or path.suffix.lower() != '.iso':
        raise ValueError('Select an ISO image')
    env = {**os.environ, 'LC_ALL': 'C'}
    result = run('udisksctl', 'loop-setup', '--read-only', '--file', str(path),
                 timeout=30, capture_output=True, text=True, env=env)
    match = re.search(r' as (/dev/loop[0-9]+)\.\s*$', result.stdout)
    if not match:
        raise ValueError(f'Loop attached but device could not be identified: {result.stdout.strip()}')
    device = match[1]
    try:
        run('udisksctl', 'mount', '--block-device', device, '--options', 'ro', timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        try:
            run('udisksctl', 'loop-delete', '--block-device', device, timeout=15)
        except (OSError, subprocess.SubprocessError) as cleanup:
            raise ValueError(f'Mount failed and {device} may remain attached: {cleanup}') from error
        raise


def dispatch(action, paths):
    one = {'terminal', 'admin-open', 'admin-edit', 'copy-path', 'copy-content', 'flatten',
           'iso', 'symlink', 'wallpaper', 'gallery', 'playdir'}
    first = None if action == 'recent' else require(paths, 1 if action in one else None)
    args = list(map(str, paths))
    if action == 'terminal':
        if not first.is_dir():
            raise ValueError('Select a folder')
        os.chdir(first)
        terminal()
    elif action == 'compare':
        run('diffuse', '--', *args)
    elif action == 'admin-open':
        run('thunar', 'admin://'+quote(str(first), safe='/'), timeout=30)
    elif action == 'admin-edit':
        if not first.is_file():
            raise ValueError('Select a file to edit')
        terminal('sudoedit', '--', str(first))
    elif action == 'copy-path':
        run('wl-copy', '--type', 'text/plain', input=os.fsencode(first), timeout=10)
    elif action == 'copy-content':
        if not first.is_file():
            raise ValueError('Select a regular file')
        with first.open('rb') as source:
            run('wl-copy', stdin=source, timeout=10)
    elif action in ('owner-root', 'owner-user'):
        if any(p in (Path('/'), Path.home()) or p.is_symlink() for p in paths):
            raise ValueError('Select ordinary files or project folders')
        owner = '0:0' if action == 'owner-root' else f'{os.getuid()}:{os.getgid()}'
        confirm(f'Change ownership recursively on {len(paths)} selected items?')
        run('pkexec', '/usr/bin/chown', '-hRP', owner, '--', *args)
    elif action == 'move':
        destination = dialog('--file-selection', '--directory', '--title=Select Destination Folder')
        if not destination:
            raise Cancelled
        move_files(select_target(paths, destination))
    elif action == 'flatten':
        flatten(first)
    elif action == 'rename':
        run('thunar', '--bulk-rename', '--', *args)
    elif action == 'permissions':
        labels = ['user-read','user-write','user-exec','group-read','group-write','group-exec','all-read','all-write','all-exec']
        rows = [word for i, label in enumerate(labels) for word in ('TRUE' if i < 2 else 'FALSE', label)]
        chosen = dialog('--list','--checklist','--title=Change Permissions','--separator=:','--column=Set','--column=Permission',*rows)
        selected = set(filter(None, chosen.split(':')))
        if not selected <= set(labels):
            raise ValueError('Unexpected permission choice')
        mode = sum(1 << (8-i) for i, label in enumerate(labels) if label in selected)
        run('chmod', f'{mode:03o}', '--', *args)
    elif action == 'executable':
        run('chmod', '+x', '--', *args)
    elif action == 'iso':
        mount_iso(first)
    elif action == 'symlink':
        folder = dialog('--file-selection', '--directory', '--title=Place symbolic link in folder')
        if not folder:
            raise Cancelled
        (Path(folder)/first.name).symlink_to(first)
    elif action == 'wallpaper':
        wallpaper(first)
    elif action == 'slideshow':
        run('feh', '-Z', '-F', '-D', '5', '--', *args)
    elif action == 'gallery':
        run('feh', '--sort', 'mtime', '--no-jump-on-resort', '--tap-zones', '--start-at', str(first))
    elif action == 'playdir':
        playdir(first)
    elif action in ('play-dir', 'play-images'):
        extensions = IMAGE if action == 'play-images' else MEDIA
        play(list(dict.fromkeys(p for item in paths for p in media_files(item, extensions, nested=True))))
    elif action == 'recent':
        play_recent(str(paths[0]) if paths else None)
    elif action == 'queue':
        queue(paths)
    elif action in ('png', 'jpeg'):
        convert(paths, '.'+action)
    elif action == 'shred':
        shred(paths)
    else:
        raise ValueError(f'Unknown action: {action}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action')
    parser.add_argument('paths', nargs='*')
    if sys.argv[1:2] == ['playdir']:
        cli = argparse.ArgumentParser(prog='playdir', description='Browse images and videos from newest to oldest.')
        cli.add_argument('path', help='Start at a selected file, or play a directory recursively')
        cli.add_argument('duration', type=float, nargs='?', default=5, help='Seconds per image (default: 5)')
        cli.add_argument('--images-only', action='store_true')
        options = cli.parse_intermixed_args(sys.argv[2:])
    else:
        options = parser.parse_args()
    try:
        if hasattr(options, 'path'):
            playdir(Path(os.path.abspath(options.path)), options.duration, images_only=options.images_only)
        elif options.action == 'recent':
            play_recent(options.paths[0] if options.paths else None)
        else:
            dispatch(options.action, [Path(os.path.abspath(p)) for p in options.paths])
        return 0
    except Cancelled:
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        message = f'Thunar action failed: {exc}'
        print(message, file=sys.stderr)
        try:
            run('notify-send', 'Thunar', message, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
