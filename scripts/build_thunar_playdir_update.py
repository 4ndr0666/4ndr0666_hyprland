#!/usr/bin/env python3
"""Build the guarded upgrade for the already installed Thunar action dispatcher."""
import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha
from build_thunar_wayland_update import BACKEND, REPAIRED, THUNAR

BASE = '2cb952429c8108b8e6712adbec365ffe5ca26445'
LAUNCHER = '.config/Thunar/scripts/playdir.sh'
LAUNCHER_BASE = '51de49d7ad3c662404448755f45367a5b485beda1c376f21cd8fbe051013c2b0'
RESULT = 'bfbfb98485763b575eb8319a7314097a40d7535c49d7969331c4e0f94fd6247f'
PREPARE = '''
def prepare_playdir(data, home):
    meta = data['metadata']
    name = meta['thunar_path']
    parents(home, home/name)
    raw = repair_source(home/name)
    pin = digest(raw)
    before, after = meta['xml_pins']
    if pin == before:
        raw = add_playdir_action(raw)
    elif pin != after:
        raise ValueError('Unreviewed Thunar actions preserved: ' + name)
    if digest(raw) != after:
        raise ValueError('Unexpected MPV gallery XML result')
    encoded = base64.b64encode(raw).decode()
    meta['files'][name] = {pin: encoded, after: encoded}
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    source = 'config/4ndr0tools/thunar/actions.py'
    backend = blob(ref, source)
    launcher = blob(ref, 'config/4ndr0tools/thunar/playdir.sh')
    def versions(body, before):
        encoded = base64.b64encode(body).decode()
        return {**dict.fromkeys(before, encoded), sha(body): encoded}
    meta.update(files={THUNAR: {}, BACKEND: versions(backend, [sha(blob(BASE, source))]),
                       LAUNCHER: versions(launcher, ['absent', LAUNCHER_BASE])},
                thunar_path=THUNAR, xml_pins=[REPAIRED, RESULT],
                providers=['thunar', 'python3', 'mpv'], receipt_prefix='playdir-review-',
                executable_paths=[], creation_modes={LAUNCHER: 0o755})
    # Preserve the original mode on an existing launcher, including scripts
    # previously invoked as sh playdir.sh from a shell or custom action.
    meta['protected'] = sorted((set(meta['protected']) | {
        '.config/4ndr0tools/dispatch/open.py', '.local/bin/dmenuhandler', '.local/bin/wl-handler',
        '.local/bin/linkhandler', '.config/hypr/UserScripts/WallpaperSelect.sh',
        '.config/hypr/scripts/WallustAwww.sh', '.config/hypr/scripts/Refresh.sh'}) - meta['files'].keys())
    config.update(description='Add the selected-file MPV gallery and repair the reviewed playdir launcher.',
                  scope='One Thunar action, the shared dispatcher and the original playdir launcher.')
    return render(ref, output, meta, config,
                  extra=b'\n'+blob(ref, 'scripts/thunar_playdir_transform.py')+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_playdir)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
