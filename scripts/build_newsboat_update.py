#!/usr/bin/env python3
"""Build the guarded personal Newsboat and task-spooler update."""

import argparse
import base64
import json
from pathlib import Path

from build_local_bin_update import BIN, KNOWN_BIN_NAMES, MEDIA
from build_rofibeats_update import blob, render, resolve_ref, sha


PINS = {
    BIN+'podentr': '339fa1824ae8979fb9b1b2b11b8f299f78297d6c780cedd57df405988d7d72be',
    BIN+'qndl': '610b056b5ea5910cddadf7370445e9b3c687c19299e4521663cc0a4d925dddc1',
    BIN+'queueandnotify': '7e45ab3974ec4d74e24d4a33a713278141e226addff6f67e9be0901c5900f2ba',
}
BACKEND = '.config/4ndr0tools/newsboat/downloads.py'


def build(ref, output):
    ref = resolve_ref(ref)
    files = {}
    for name, pin in {**PINS, BACKEND: 'absent'}.items():
        source = 'newsboat-downloads.py' if name == BACKEND else Path(name).name
        body = blob(ref, 'scripts/local-bin-tooling/' + source)
        encoded = base64.b64encode(body).decode()
        files[name] = {pin: encoded, sha(body): encoded}
    desktop = json.loads(blob(ref, 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = set(desktop['paths']) | {BIN+name for name in KNOWN_BIN_NAMES} | {
        '.config/hypr/configs/TouchpadControl.lua', '.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py',
        *(MEDIA+name for name in ('wl-media', 'media_ipc.py', 'migrated-directories')),
    }
    metadata = dict(candidate=ref, hosts=['theworkpc'], loaders=[desktop['loader_sha256']], files=files,
                    executable_paths=sorted(PINS), protected=sorted(protected - files.keys()),
                    receipt_prefix='newsboat-download-review-',
                    providers=['python3', 'curl', 'tsp', 'ts', 'yt-dlp', 'notify-send'])
    config = dict(candidate=ref, allow_package_install=False, required_commands=['python3','bash'],
                  require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
                  description='Install the reviewed Newsboat queue and download helpers.',
                  help_epilog=('python3 update.py applies the file update.\n'
                               'queueandnotify --check reads the queue without submitting downloads.\n'
                               'queueandnotify --status shows the recorded outcomes.'),
                  scope='Three reviewed local entry points and a shared downloader. Application is file-only.')
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
