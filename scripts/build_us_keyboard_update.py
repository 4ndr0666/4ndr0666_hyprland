#!/usr/bin/env python3
"""Build the workstation-only per-window keyboard shortcut update."""

import argparse
import json
from pathlib import Path

from build_key_hints_update import PREPARE
from build_rofibeats_shortcuts_update import local_originals
from build_rofibeats_update import blob, render, resolve_ref, sha
from shortcut_preference_transforms import transform_preferences
from us_keyboard_preference import BINDINGS, HINTS


PINS = {
    BINDINGS: 'a106dbb945c40e0ed14cbf1b2aa5bfb467a430050d54aaf38f2f1bdc974dcb23',
    HINTS: 'bbad75db86693b544c2e67447bb4e406a682e59f0327ff7759a7d809c89c3e56',
}


def desktop_originals():
    bodies = local_originals()
    for name, pin in PINS.items():
        native = transform_preferences(name, bodies[name])
        if sha(native) != pin:
            raise ValueError('Reconstructed input differs from installed receipt: ' + name)
        yield name, native


def build(ref, output):
    ref = resolve_ref(ref)
    transform = blob(ref, 'scripts/us_keyboard_preference.py')
    definitions = {}
    exec(compile(transform, 'us_keyboard_preference.py', 'exec'), definitions)
    menu_pins = {
        name: {'before': PINS[name], 'after': sha(definitions['transform_menu'](name, before))}
        for name, before in desktop_originals()
    }
    manifest = json.loads(blob(ref, 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = set(manifest['paths']) | {
        '.config/hypr/configs/TouchpadControl.lua',
        '.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py',
    }
    metadata = dict(candidate=ref, hosts=['theworkpc'], loaders=[manifest['loader_sha256']],
                    files={name: {} for name in PINS}, menu_pins=menu_pins,
                    executable_paths=[HINTS], protected=sorted(protected - PINS.keys()),
                    receipt_prefix='us-keyboard-review-', providers=['python3', 'hyprctl'])
    config = dict(candidate=ref, allow_package_install=False, required_commands=['python3', 'bash'],
                  require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED',
                  next_session_command='hyprctl reload',
                  description='Disable the per-window keyboard shortcut and its personal menu row.',
                  help_epilog='python3 update.py applies the update. Use --plan or --rollback FILE as needed.',
                  scope='Two personal files remove the per-window keyboard shortcut and its KeyHints entry.')
    return render(ref, output, metadata, config, extra=b'\n' + transform + PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_local_menus)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
