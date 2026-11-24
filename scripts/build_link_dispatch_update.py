#!/usr/bin/env python3
"""Build the four-file repair of the reviewed personal link dispatchers."""
import argparse
import base64
import json
from pathlib import Path

from build_local_bin_update import BIN, KNOWN_BIN_NAMES, MEDIA
from build_rofibeats_update import blob, render, resolve_ref, sha

PINS = {'linkhandler': ['01b70048ceb8365fbb79a00fa646d86992ec72d0c722f860b50ec145c5dd91a7'],
        'wl-handler': ['01ee076d86f3aecd80616611dd9970ce13e45e6644ca82c287c6359ac5559ec2'],
        'dmenuhandler': ['118e3d072870d4854c919f5beb329b9de1b0022d816e88ba6b699d707cd49356',
                        '07efba066e60a19475a07b730d96d5ecdf4de6867bdf706657ed24caa8f8c973']}
HELPER = '.config/4ndr0tools/dispatch/open.py'


def configuration(ref):
    ref = resolve_ref(ref)
    files = {}
    for name in (*PINS, 'open.py'):
        source = 'config/4ndr0tools/dispatch/'+name
        raw = blob(ref, source)
        encoded = base64.b64encode(raw).decode()
        pins = PINS[name] if name in PINS else ['absent', 'b30dcc8b10e25a73fa2abf6ba1e5487ff78057ac4ddd018f3a8a530335c135c6']
        files[BIN+name if name in PINS else HELPER] = {pin: encoded for pin in (*pins, sha(raw))}
    captured = json.loads(blob(ref, 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = set(captured['paths']) | {BIN+n for n in KNOWN_BIN_NAMES} | {
        '.config/hypr/configs/TouchpadControl.lua', '.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py', '.config/4ndr0tools/newsboat/downloads.py',
        *(MEDIA+n for n in ('wl-media', 'media_ipc.py', 'migrated-directories')),
        *('.config/4ndr0tools/bashmount/'+n for n in ('launch.py', 'bashmount', 'COPYING')),
        *('.config/4ndr0tools/transmission/'+n for n in ('manager.py', 'stig_compat.py')),
        '.config/waybar/config', '.config/waybar/configs/[TOP] 4ndr0bar', '.config/waybar/UserModules',
    }
    meta = dict(candidate=ref, hosts=['theworkpc'], loaders=[captured['loader_sha256']], files=files,
                protected=sorted(protected-files.keys()), executable_paths=[BIN+n for n in PINS],
                receipt_prefix='link-dispatch-review-', providers=['python3', 'curl', 'wofi', 'dmenu',
                'wl-paste', 'wl-copy', 'qndl', 'mpv', 'zathura', 'feh', 'gio', 'nsxiv', 'setbg', 'swaybg'])
    config = dict(candidate=ref, allow_package_install=False, required_commands=['python3', 'bash'],
                  require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
                  description='Repair the existing link dispatchers and their document download paths.',
                  help_epilog='python3 update.py applies the file repair. Use --plan or --rollback FILE as needed.',
                  scope='Three local dispatch entry points and one configuration-owned Python helper.')
    return ref, meta, config


def build(ref, output):
    ref, meta, config = configuration(ref)
    return render(ref, output, meta, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
