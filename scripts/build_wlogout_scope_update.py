#!/usr/bin/env python3
"""Build the guarded update of the reviewed desktop wlogout wrapper."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

TARGET = '.config/hypr/scripts/Wlogout.sh'
PRIOR = '7a9a90c90a86f2e6b7e82cb995338d05ecc79901b2a8ef6dc45f5abcdae74917'


def build(ref, output):
    ref = resolve_ref(ref)
    raw = blob(ref, 'config/hypr/scripts/Wlogout.sh')
    metadata = dict(
        candidate=ref, hosts=['theworkpc'],
        files={TARGET:dict.fromkeys((PRIOR, sha(raw)), base64.b64encode(raw).decode())},
        executable_paths=[TARGET], providers=['python3', 'hyprctl', 'wlogout'],
        receipt_prefix='wlogout-scope-review-',
        protected=[
            '.config/wlogout/layout', '.config/wlogout/style.css',
            '.config/hypr/configs/Keybinds.lua', '.config/hypr/UserConfigs/UserKeybinds.lua',
            '.config/hypr/UserScripts/KeyHints.sh', '.config/hypr/scripts/KeyHints.sh',
            '.config/hypr/hypr/scripts/Wlogout.sh',
        ],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3','bash'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Limit the reviewed power-menu toggle to its own current-session popup.',
        scope='Wlogout.sh only, preserving the installed menu and logout action.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
