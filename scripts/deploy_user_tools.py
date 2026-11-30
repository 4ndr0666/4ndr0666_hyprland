#!/usr/bin/env python3
"""Connect configuration-owned tools to their established user-local launch names.

Normally called automatically by copy.sh, after its configuration deployment.
Run directly to repair missing launchers for an already deployed tools tree:
    python3 scripts/deploy_user_tools.py
No packages, system files, services or existing commands are replaced.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import subprocess
import sys


TOOLS = {'4ndr0pac': ('4ndr0pac', '4ndr0pac'),
         'wl-media': ('wl-media', 'wl-media'),
         'wofi_media.sh': ('wl-media', 'wl-media'),
         'dmenumedia': ('wl-media', 'wl-media'),
         'playallmpv': ('wl-media', 'playallmpv'),
         'pauseallmpv': ('wl-media', 'pauseallmpv'),
         'mounter': ('bashmount', 'launch.py'),
         'unmounter': ('bashmount', 'launch.py'),
         'transadd': ('transmission', 'transadd'),
         'td-toggle': ('transmission', 'td-toggle'),
         'torwrap': ('transmission', 'torwrap'),
         'peertubetorrent': ('transmission', 'peertubetorrent'),
         **{name: ('dispatch', name) for name in ('linkhandler', 'wl-handler', 'dmenuhandler', 'setbg')}}


def real_directory(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError(f'preserved non-directory/symlink parent: {path}')


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'missing or non-regular tool payload: {path}')


def deploy(home):
    home = home.resolve(strict=True)
    root = home / '.config' / '4ndr0tools'
    bindir = home / '.local' / 'bin'
    # The copy workflow owns this layout. Follow no user-supplied directory link.
    for parent in [home / '.config', root, root / '4ndr0pac', root / 'wl-media', root / 'bashmount', root / 'transmission', root / 'dispatch', home / '.local', bindir]:
        real_directory(parent)
    frontend = root / '4ndr0pac' / '4ndr0pac'
    python_files = [frontend, root / '4ndr0pac' / 'rollback_plan.py', root / '4ndr0pac' / 'repository_setup.py', root / 'wl-media' / 'media_ipc.py', root / 'bashmount' / 'launch.py']
    shell_files = [root / '4ndr0pac' / '4ndr0pac.sh', root / 'wl-media' / 'wl-media', root / 'bashmount' / 'bashmount']
    shell_files += [root / 'wl-media' / name for name in ('playallmpv', 'pauseallmpv')]
    python_files.append(root / 'dispatch' / 'open.py')
    shell_files += [root / 'dispatch' / name for name in ('linkhandler', 'wl-handler', 'dmenuhandler', 'setbg')]
    python_files += [root / 'transmission' / name for name in ('manager.py', 'stig_compat.py')]
    shell_files += [root / 'transmission' / name for name in ('transadd', 'td-toggle', 'torwrap', 'peertubetorrent')]
    for path in python_files:
        regular(path)
        ast.parse(path.read_bytes(), filename=str(path))
    for path in shell_files:
        regular(path)
        result = subprocess.run(['bash', '-n', str(path)], capture_output=True, text=True, timeout=15)
        if result.returncode:
            raise ValueError(f'invalid Bash payload {path}: {result.stderr.strip()}')
    for target in [frontend, root / 'wl-media' / 'wl-media']:
        if not os.access(target, os.X_OK):
            raise ValueError(f'payload is not executable; preserved: {target}')
    created, outcomes = [], []
    bindir.mkdir(parents=True, exist_ok=True)
    try:
        for name, parts in TOOLS.items():
            target = root.joinpath(*parts)
            destination = bindir / name
            try:
                # Atomic exclusive publication: never replace a raced-in user command.
                os.symlink(str(target), destination)
            except FileExistsError:
                if destination.is_symlink() and destination.resolve() == target.resolve():
                    status = 'already-linked'
                else:
                    status = 'retained-user-command'
                outcomes.append({'name': name, 'status': status, 'path': str(destination),
                                 'executable': os.access(destination, os.X_OK)})
            else:
                identity = destination.lstat()
                created.append((destination, target, identity.st_dev, identity.st_ino))
                outcomes.append({'name': name, 'status': 'linked', 'path': str(destination), 'executable': True})
        return {'status': 'LINKED' if all(r['executable'] for r in outcomes) else 'PRESERVED_UNAVAILABLE',
                'commands': outcomes, 'scope': 'Launch-path integration only; no package operations or GUI acceptance.'}
    except BaseException:
        # Roll back only this invocation's links, preserving any intervening edit.
        for path, target, device, inode in reversed(created):
            try:
                current = path.lstat()
                if (current.st_dev, current.st_ino) == (device, inode) and path.is_symlink() and os.readlink(path) == str(target):
                    path.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                print(f'Could not remove an owned partial launcher {path}: {cleanup_error}', file=sys.stderr)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args()
    try:
        result = deploy(Path.home())
        print(json.dumps(result, indent=2))
        return 0 if result['status'] == 'LINKED' else 3
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as exc:
        print(f'User-tool launcher integration stopped: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
