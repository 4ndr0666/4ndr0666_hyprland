#!/usr/bin/env python3
"""Read-only Hyprland integration capture; run inside the existing graphical session.

Usage: python3 collect_hyprland_integration.py
Creates only a private evidence directory/archive under the user's state directory.
Does not reload Hyprland, install tools, run package actions, or change configuration.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_state(path):
    info = {'path': str(path), 'exists': path.exists(), 'symlink': path.is_symlink(), 'executable': os.access(path, os.X_OK)}
    if path.is_symlink():
        info['link_target'] = os.readlink(path)
    if path.is_file():
        try:
            if path.stat().st_size > 8 * 1024 * 1024:
                info['hash_status'] = 'not-captured:size-limit'
            else:
                info['sha256'] = sha(path.read_bytes())
        except OSError as exc:
            info['read_error'] = str(exc)
    return info


def capture(home, state_root):
    state_root.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix='hyprland-integration-', dir=state_root))
    report = {'schema_version': 1, 'status': 'COLLECTED_NEEDS_REVIEW',
              'collector_sha256': sha(Path(__file__).read_bytes()),
              'scope': 'Native observation only; no deployment or full certification.',
              'host': socket.gethostname(), 'machine': platform.machine(), 'uid': os.getuid(),
              'session': {key: os.environ.get(key) for key in ['HYPRLAND_INSTANCE_SIGNATURE', 'WAYLAND_DISPLAY', 'XDG_SESSION_TYPE']},
              'commands': [], 'files': {}, 'session_path_providers': {}, 'selected_active_bindings': []}
    command_list = [('version', ['hyprctl', 'version']), ('configerrors', ['hyprctl', 'configerrors']),
                    ('monitors', ['hyprctl', '-j', 'monitors']), ('instances', ['hyprctl', 'instances']),
                    ('binds', ['hyprctl', '-j', 'binds'])]
    for label, argv in command_list:
        start = time.monotonic();stdout = stderr = b'';rc = None;error = None
        try:
            p = subprocess.run(argv, capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
            stdout, stderr, rc = p.stdout, p.stderr, p.returncode
        except subprocess.TimeoutExpired as exc:
            stdout, stderr = exc.stdout or b'', exc.stderr or b'';error = 'Timed out after 15 seconds'
        except OSError as exc:
            error = str(exc)
        record = {'name': label, 'argv': argv, 'cwd': os.getcwd(), 'exit': rc, 'error': error,
                  'duration_seconds': round(time.monotonic()-start, 6), 'stdout_sha256': sha(stdout), 'stderr_sha256': sha(stderr)}
        if label == 'binds':
            # The complete bind list can contain arbitrary private commands. Retain
            # only routing identities for the four accepted preference shortcuts.
            record['stdout_retention'] = 'Raw output not retained; only parsed routing identities for selected keys.'
            record['stdout_sha256'] = None  # Private arguments are neither retained nor fingerprinted.
            try:
                bindings = json.loads(stdout)
                if not isinstance(bindings, list): raise ValueError('expected JSON list')
                for row in bindings:
                    if not isinstance(row, dict) or (row.get('key'), row.get('modmask')) not in {('F2',64),('F8',65),('F10',64),('F10',65)}:
                        continue
                    args = str(row.get('arg', ''))
                    try: tokens = shlex.split(args)
                    except ValueError: tokens = []
                    known = {'lf','mpv','4ndr0pac','wofi_media.sh','wl-media','kitty','alacritty'}
                    report['selected_active_bindings'].append({'key': row['key'], 'modmask': row['modmask'],
                        'dispatcher': row.get('dispatcher'), 'program_names': [Path(t).name for t in tokens if Path(t).name in known],
                        'uses_home_local_bin': str(home / '.local/bin') in args})
            except (ValueError, TypeError) as exc:
                record['parse_error'] = str(exc)
        else:
            record['stdout_retention'] = label + '.stdout'
            (directory / (label + '.stdout')).write_bytes(stdout)
        (directory / (label + '.stderr')).write_bytes(stderr)
        report['commands'].append(record)
        if label == 'configerrors':
            report['configerrors_observation'] = {'exit_zero': rc == 0, 'empty_stdout': not stdout.strip(), 'stderr_present': bool(stderr.strip())}
        if label == 'monitors':
            try:
                monitors = json.loads(stdout)
                report['active_monitors'] = sum(not row.get('disabled', False) for row in monitors if isinstance(row, dict)) if isinstance(monitors, list) else None
            except ValueError:
                report['active_monitors'] = None
    hypr = home / '.config/hypr'
    for name in ['hyprland.lua','UserConfigs/UserKeybinds.lua','configs/Keybinds.lua','scripts/KeyHints.sh',
                 'UserScripts/KeyHints.sh','configs/Startup_Apps.lua','UserScripts/4ndr0init.sh']:
        report['files']['hypr/' + name] = file_state(hypr / name)
    for name in ['4ndr0pac/4ndr0pac','4ndr0pac/4ndr0pac.sh','4ndr0pac/rollback_plan.py','4ndr0pac/repository_setup.py','wl-media/wl-media','wl-media/media_ipc.py']:
        report['files']['4ndr0tools/' + name] = file_state(home / '.config/4ndr0tools' / name)
    for name in ['4ndr0pac','wofi_media.sh','wl-media']:
        report['files']['local-bin/' + name] = file_state(home / '.local/bin' / name)
    for name in ['start-hyprland','hyprctl','lf','mpv','kitty','wofi','python3','notify-send']:
        report['session_path_providers'][name] = shutil.which(name)
    (directory / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    entries = sorted(p for p in directory.iterdir() if p.is_file())
    (directory / 'SHA256SUMS').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in entries))
    archive = directory.with_suffix('.tar.gz')
    with tarfile.open(archive, 'w:gz') as tar:
        for path in sorted(directory.iterdir()):
            data = path.read_bytes();info = tarfile.TarInfo(directory.name + '/' + path.name)
            info.size = len(data);info.mode = 0o600;info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
    archive.chmod(0o600)
    return {'status': report['status'], 'archive': str(archive), 'sha256': sha(archive.read_bytes()),
            'evidence_directory': str(directory), 'configerrors': report.get('configerrors_observation'),
            'active_monitors': report.get('active_monitors'), 'full_certification': False}


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    home = Path.home()
    state_root = Path(os.environ.get('XDG_STATE_HOME', str(home / '.local/state'))) / 'gup-r7'
    print(json.dumps(capture(home, state_root), indent=2))


if __name__ == '__main__':
    main()
