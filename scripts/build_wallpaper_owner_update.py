#!/usr/bin/env python3
"""Package the guarded desktop wallpaper route migration."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha


PINS = {
    '.local/bin/setbg': (
        'config/4ndr0tools/dispatch/setbg',
        '384c34bf639ed23ddb14228702f91dcb112f5910d659ff0ca0e5cd4c335f4fa0',
    ),
    '.config/4ndr0tools/dispatch/open.py': (
        'config/4ndr0tools/dispatch/open.py',
        'f4044e882a9075228208f7d063a14d1fa86e2a1b3fdec515f624d3e6dc36ba8a',
    ),
    '.config/hypr/UserScripts/WallpaperSelect.sh': (
        'config/hypr/UserScripts/WallpaperSelect.sh',
        'd05b0b70332fd5ce07c929f5f2aa0f141cd5ef8c96946b43b348cd5e7cfc87cb',
    ),
}


def build(ref, output):
    ref = resolve_ref(ref)
    files = {}
    for destination, (source, baseline) in PINS.items():
        payload = blob(ref, source)
        files[destination] = dict.fromkeys((baseline, sha(payload)), base64.b64encode(payload).decode())

    protected = [
        '.config/lf/lfrc',
        '.config/nsxiv/exec/key-handler',
        '.config/Thunar/uca.xml',
        '.config/hypr/hyprland.lua',
        '.config/hypr/scripts/WallustAwww.sh',
        '.config/hypr/scripts/Refresh.sh',
        '.local/bin/dmenuhandler',
        '.local/bin/wl-handler',
    ]
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], files=files,
        executable_paths=['.local/bin/setbg', '.config/hypr/UserScripts/WallpaperSelect.sh'],
        protected=protected, receipt_prefix='wallpaper-owner-review-',
        providers=['awww', 'wallust', 'file', 'realpath', 'hyprctl'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, require_prompt_toolkit=False,
        required_commands=['bash', 'python3'], unchanged_status='ALREADY_REPAIRED',
        next_session_command=None,
        description='Route desktop wallpaper callers through awww and Wallust.',
        scope='Update three pinned files. Preserve launcher bindings and palette settings. No graphical actions during installation.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
