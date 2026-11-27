#!/usr/bin/env python3
"""Build the exact-input, user-local MPV configuration update."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

ROOT = '.config/mpv/'
IPC_SCRIPT = ROOT + 'scripts/desktop-ipc.lua'
PINS = {
    ROOT + 'mpv.conf': (
        '67dadec803a6db4344e53852311361bd732335696ffbcf923d1fedab6a6945e9',
        'a009ce0aa1f451034a3d8cb89891c9874be97e8dc341a4600b3887fd8e3b0636',
    ),
    ROOT + 'input.conf': (
        'a6c72becb4d94f4925c81cdb86216a452d2c6d62e71da903a1519338636c409c',
        '6482608901e502477c4a165ddeecf7316bc6c824842068f7c5cce5d9c104e0a8',
    ),
}

PREPARE = '''
def prepare_mpv_config(data, home):
    cfg = home / '.config'
    if (Path(os.environ.get('XDG_CONFIG_HOME') or cfg) != cfg
            or Path(os.environ.get('MPV_HOME') or cfg / 'mpv') != cfg / 'mpv'):
        raise ValueError('Update targets the reviewed ~/.config/mpv profile')
    meta = data['metadata']
    paths = {'.config/mpv/input.conf': update_mpv_input, '.config/mpv/mpv.conf': update_mpv_conf}
    for name, transform in paths.items():
        path = home / name
        parents(home, path)
        raw = repair_source(path)
        original = digest(raw)
        before, after = meta['pins'][name]
        if original == before:
            raw = transform(raw)
        elif original != after:
            raise ValueError('Unreviewed MPV config preserved: ' + name)
        if digest(raw) != after:
            raise ValueError('Unexpected MPV config output: ' + name)
        meta['files'][name] = dict.fromkeys((before, after), base64.b64encode(raw).decode())
'''


def build(ref, output):
    ref = resolve_ref(ref)
    script = blob(ref, 'scripts/mpv/desktop-ipc.lua')
    entries = dict.fromkeys(PINS)
    entries[IPC_SCRIPT] = dict.fromkeys(('absent', sha(script)), base64.b64encode(script).decode())
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], pins=PINS, files=entries,
        receipt_prefix='mpv-config-review-', receipt_hash_only=sorted(entries),
        providers=['mpv'],
        protected=[
            '.config/hypr/UserConfigs/UserKeybinds.lua',
            '.config/4ndr0tools/wl-media/media_ipc.py',
            '.config/4ndr0tools/thunar/actions.py',
        ],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED',
        next_session_command=None,
        description='Update the reviewed MPV configuration and add per-player IPC.',
        scope='The reviewed MPV playback defaults, input bindings, and per-player IPC script.',
    )
    transform = blob(ref, 'scripts/mpv_config_transform.py')
    return render(ref, output, metadata, config, extra=transform + PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_mpv_config)')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
