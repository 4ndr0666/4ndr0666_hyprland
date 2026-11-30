#!/usr/bin/env python3
"""Build the file-only desktop clipboard history update."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

PATH = '.config/hypr/scripts/ClipManager.sh'
PIN = 'ca3842a8d22bfa22e03ff84c9e9d9115f0204c2ec6f9b34f42048b55dae524c4'


def build(ref, output):
    ref = resolve_ref(ref)
    payload = blob(ref, 'config/hypr/scripts/ClipManager.sh')
    variants = dict.fromkeys((PIN, sha(payload)), base64.b64encode(payload).decode())
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], files={PATH: variants}, executable_paths=[PATH],
        protected=['.config/hypr/configs/Keybinds.lua', '.config/hypr/configs/Startup_Apps.lua', '.config/rofi/config-clipboard.rasi'],
        receipt_prefix='clipboard-manager-review-',
    )
    config = dict(
        candidate=ref, allow_package_install=False, require_prompt_toolkit=False,
        required_commands=['python3', 'bash'], unchanged_status='ALREADY_REPAIRED',
        next_session_command=None,
        description='Restore clipboard history without stopping other menus or copying partial data.',
        scope='Update the pinned ClipManager.sh file. No clipboard, history database, compositor or package change during install.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
