#!/usr/bin/env python3
"""Build the backend-only RofiBeats theme recovery update."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import BACKEND, ENTRY, blob, render, resolve_ref, sha, source_path


BASELINE = 'a14b3d2'
NATIVE_BEFORE = '2a3913bd8b3c4dc69f52f7ffe0c76356a0ef1ee0751a97545773a0d2916b0002'


def build(ref, output):
    ref = resolve_ref(ref)
    prior = blob(BASELINE, source_path(BACKEND))
    if sha(prior) != NATIVE_BEFORE:
        raise ValueError('Backend baseline differs from the native pin')
    candidate = blob(ref, source_path(BACKEND))
    payload = base64.b64encode(candidate).decode()
    metadata = dict(
        candidate=ref, hosts=['theworkpc'],
        files={BACKEND: dict.fromkeys((NATIVE_BEFORE, sha(candidate)), payload)},
        protected=[
            ENTRY, '.config/hypr/UserConfigs/UserKeybinds.lua',
            '.config/hypr/configs/Keybinds.lua', '.config/hypr/scripts/KeyHints.sh',
            '.config/rofi/config-rofi-Beats-menu.rasi', '.config/rofi/config-rofi-Beats.rasi',
            '.config/rofi/config.rasi', '.config/rofi/online_music.list',
        ],
        receipt_prefix='rofibeats-theme-review-',
        providers=['python3', 'rofi', 'mpv', 'notify-send'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3', 'bash'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Let RofiBeats open a plain menu when its theme fails to parse.',
        scope='RofiBeats.py only. Preserve launcher, keybindings, themes, and station list.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
