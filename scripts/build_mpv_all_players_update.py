#!/usr/bin/env python3
"""Build the guarded file-only update for desktop MPV all-player commands."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

COMMANDS = {
    'playallmpv': 'f03f0d23fe9817ea2e023ca25a3b1c196f35fe57e8e407fa3c38b16591f1f1a4',
    'pauseallmpv': '4d8f46e1812003dc273ecb49edb2c8e1285e02833ee239104b1062128786a091',
}
HELPER = '.config/4ndr0tools/wl-media/media_ipc.py'
HELPER_PIN = '7205a80373a59b2416818a29a7f5139c4ec376d8a0c97a1e1510991a9be96451'


def build(ref, output):
    ref = resolve_ref(ref)
    launchers = {'.local/bin/' + name: pin for name, pin in COMMANDS.items()}
    files = {}
    for name, pin in {**launchers, HELPER: HELPER_PIN}.items():
        payload = blob(ref, 'config/4ndr0tools/wl-media/' + Path(name).name)
        files[name] = dict.fromkeys((pin, sha(payload)), base64.b64encode(payload).decode())
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], files=files, executable_paths=list(launchers),
        protected=['.config/mpv/mpv.conf', '.config/mpv/input.conf',
                   '.config/mpv/scripts/desktop-ipc.lua', '.local/bin/wl-media', '.local/bin/wofi_media.sh'],
        receipt_prefix='mpv-all-players-review-', providers=['mpv', 'notify-send'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, require_prompt_toolkit=False,
        required_commands=['python3', 'bash'], unchanged_status='ALREADY_REPAIRED',
        next_session_command=None,
        description='Repair playallmpv and pauseallmpv for verified per-player IPC.',
        scope='Update two pinned launchers and their shared IPC helper. No playback, player launch, package or MPV configuration changes during install.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
