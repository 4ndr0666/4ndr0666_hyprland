#!/usr/bin/env python3
"""Open bashmount in the current terminal or the user's terminal application."""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import sys


def command():
    installed = shutil.which('bashmount')
    if installed:
        return [installed]
    return ['bash', str(Path(__file__).resolve().with_name('bashmount'))]


def terminal():
    configured = os.environ.get('TERMINAL')
    if configured:
        result = shlex.split(configured)
        if not result or not shutil.which(result[0]):
            raise ValueError('The configured TERMINAL command is unavailable')
        return result
    for name in ('kitty', 'foot', 'alacritty', 'wezterm', 'gnome-terminal', 'xterm'):
        if shutil.which(name):
            return [name]
    raise ValueError('Install a terminal application or set TERMINAL')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='show availability without opening the menu')
    args = parser.parse_args()
    try:
        argv = command()
        missing = [name for name in ('bash', 'lsblk', 'findmnt') if not shutil.which(name)]
        if missing:
            raise ValueError('Missing commands: ' + ', '.join(missing))
        if args.check:
            print(json.dumps({'status': 'READY', 'command': argv,
                              'udisksctl': bool(shutil.which('udisksctl')),
                              'eject': bool(shutil.which('eject'))}, indent=2))
            return 0
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            prefix = terminal()
            name = Path(prefix[0]).name
            separator = ['--'] if name == 'gnome-terminal' else ['-e']
            if name == 'wezterm':
                separator = ['start', '--']
            argv = prefix + separator + argv
        os.execvp(argv[0], argv)
    except (OSError, ValueError) as error:
        print(f'bashmount launcher: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
