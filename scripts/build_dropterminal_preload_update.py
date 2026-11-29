#!/usr/bin/env python3
"""Build the guarded desktop update for hidden Dropterminal preload."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

SCRIPT = '.config/hypr/scripts/Dropterminal.sh'
STARTUP = '.config/hypr/configs/Startup_Apps.lua'
SCRIPT_PIN = '21a09b1b3a28ec904b3f007d8e485d8fedef55f613735eca79ab328a9445b4dd'
STARTUP_PIN = '1ad63020c2efe116352924fc4bcc076a07d308c34c5c139b59b6c70d62186df0'
BEFORE = b'    hl.exec_cmd(scriptsDir .. "/Dropterminal.sh kitty &")\n'
AFTER = b'    hl.exec_cmd(appearance_quote(scriptsDir .. "/Dropterminal.sh") .. " --preload kitty")\n'


def startup_update(raw):
    if sha(raw) != STARTUP_PIN or raw.count(BEFORE) != 1:
        raise ValueError('Native Startup_Apps.lua differs from the reviewed input')
    return raw.replace(BEFORE, AFTER, 1)


def build(ref, native_startup, output):
    ref = resolve_ref(ref)
    script = blob(ref, 'config/hypr/scripts/Dropterminal.sh')
    startup = startup_update(native_startup.read_bytes())

    def variants(before, after):
        return dict.fromkeys((before, sha(after)), base64.b64encode(after).decode())

    metadata = dict(
        candidate=ref, hosts=['theworkpc'],
        files={SCRIPT: variants(SCRIPT_PIN, script), STARTUP: variants(STARTUP_PIN, startup)},
        executable_paths=[SCRIPT],
        protected=[
            '.config/hypr/hyprland.lua',
            '.config/hypr/configs/Keybinds.lua',
            '.config/hypr/UserConfigs/UserKeybinds.lua',
            '.config/hypr/UserConfigs/Startup_Apps.lua',
            '.config/hypr/UserScripts/4ndr0init.sh',
            '.config/hypr/UserScripts/Dropterminal.sh',
            '.config/hypr/scripts/IdleSession.py',
            '.config/hypr/scripts/4ndr0666_Quick_Settings.sh',
        ],
        providers=['bash', 'python3', 'hyprctl', 'jq', 'flock', 'kitty'],
        receipt_prefix='dropterminal-preload-review-',
    )
    config = dict(
        candidate=ref, allow_package_install=False, require_prompt_toolkit=False,
        required_commands=['bash', 'python3', 'hyprctl', 'jq', 'flock', 'kitty'],
        unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Preload the verified desktop dropdown hidden at the next login.',
        scope='Update Dropterminal.sh and only its startup invocation. Backups and receipt remain private.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--native-startup', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.native_startup, args.output), indent=2))
