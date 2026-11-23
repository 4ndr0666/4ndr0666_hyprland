#!/usr/bin/env python3
"""Deliver the RofiBeats repair and approved shortcut preferences together."""

import argparse
import base64
import json
from pathlib import Path

from build_key_hints_update import FIX as HINT_FIXTURES, PREPARE, transform as installed_menu
from build_personal_layout_update import FIX as LAYOUT_FIXTURES, translate as installed_layout
from build_rofibeats_update import BASELINE, blob, metadata_for, render, resolve_ref, sha, source_path


LOCAL_PINS = {
    '.config/hypr/UserConfigs/UserKeybinds.lua': '14523aababcb54e7b99b2fd28e4887029d1779f4c40aecd6bba84dcfea65ad61',
    '.config/hypr/UserScripts/KeyHints.sh': '80cb4233b1c7898cf61bfaa3873ecc3f411e6eaa132e7546edc993370686179a',
    '.config/hypr/scripts/KeyHints.sh': '1c04e4080cff2593bba91567d81fcb8ab28fcc2ddc4e3b1b765653aa7c914932',
}
HINT_ACTIONS = '.config/hypr/scripts/KeyHintActions.py'


def local_originals():
    originals = {}
    for name, pin in LOCAL_PINS.items():
        relative = name.removeprefix('.config/hypr/')
        if relative == 'UserConfigs/UserKeybinds.lua':
            body = installed_layout(blob(BASELINE, LAYOUT_FIXTURES + 'UserKeybinds.lua'))
        else:
            body = installed_menu(name, blob(BASELINE, HINT_FIXTURES + relative))
        if sha(body) != pin:
            raise ValueError('Reconstructed desktop input differs from receipt: ' + name)
        originals[name] = body
    return originals


def build(ref, output):
    ref = resolve_ref(ref)
    metadata, config = metadata_for(ref)
    transform_code = blob(ref, 'scripts/shortcut_preference_transforms.py')
    scope = {}
    exec(compile(transform_code, 'shortcut_preference_transforms.py', 'exec'), scope)
    metadata['menu_pins'] = {}
    for name, before in local_originals().items():
        after = scope['transform_preferences'](name, before)
        metadata['menu_pins'][name] = {'before': sha(before), 'after': sha(after)}
        metadata['files'][name] = {}
    before_actions = blob(BASELINE, source_path(HINT_ACTIONS))
    if sha(before_actions) != '30ee4043de0d4ba60c77d5c4f6d0caf7e28fd5cf3f3bc084bae35598d39b957e':
        raise ValueError('Prior KeyHints backend differs from native receipt')
    actions = blob(ref, source_path(HINT_ACTIONS))
    encoded = base64.b64encode(actions).decode()
    metadata['files'][HINT_ACTIONS] = {sha(before_actions): encoded, sha(actions): encoded}
    metadata['executable_paths'] += [name for name in LOCAL_PINS if name.endswith('.sh')]
    metadata['protected'] = sorted(set(metadata['protected']) - set(metadata['files']))
    metadata['receipt_prefix'] = 'rofibeats-shortcuts-review-'
    metadata['providers'] += ['hyprctl', 'yad', 'swaync-client']
    config.update(
        description='Repair RofiBeats and apply the approved desktop shortcuts.',
        scope=('Repair the RofiBeats launcher/backend and four shortcut and KeyHints files. '
               'Keep J/K, restore Alt+Tab, add layout-aware Super+I, and remove LosslessCut routes. '
               'Local menus are transformed on the desktop. Preserve 399 other known paths.'),
        next_session_command='hyprctl reload',
    )
    extra = b'\n' + transform_code + b'\ntransform_menu = transform_preferences\n' + PREPARE.encode()
    return render(ref, output, metadata, config, extra=extra, main='file_repair_main(DATA, prepare_local_menus)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
