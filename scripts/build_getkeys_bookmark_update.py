#!/usr/bin/env python3
"""Build a guarded refresh of the personal getkeys bookmark reference sheets."""

import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha

DATA_ROOT = '.local/share/4ndr0666/getkeys'
LAUNCHER = '.local/bin/getkeys'
PINS = {
    'lf': '8ad7dfeb33bac049a7f76db5c6fc9f7317e559024ae5b0646c5f9edd1a80bb3c',
    'nsxiv': '2428e0253e0f34be25651322a76b5b7e18aaee8fa3a835ad7d283b79062090de',
    'vim': '6c657ab218b8a1d5495443d663ff86042aa3adb125886bd8326d8fb38f228aa6',
    'zsh': 'absent',
}
PREPARE = '''
def prepare_getkeys(data, home):
    default_data = home / '.local/share'
    if Path(os.environ.get('XDG_DATA_HOME') or default_data) != default_data:
        raise ValueError('Update targets the reviewed ~/.local/share/4ndr0666/getkeys directory')
    meta = data['metadata']
    launcher = home / meta['launcher_path']
    parents(home, launcher)
    if digest(repair_source(launcher)) != meta['launcher_sha256'] or not launcher.stat().st_mode & 0o100:
        raise ValueError('Unreviewed getkeys launcher preserved: ' + str(launcher))
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    files = {}
    for name, prior in PINS.items():
        raw = blob(ref, 'config/4ndr0tools/getkeys/'+name)
        files[f'{DATA_ROOT}/{name}'] = dict.fromkeys((prior,sha(raw)),base64.b64encode(raw).decode())
    meta.update(files=files, launcher_path=LAUNCHER, executable_paths=[],
                launcher_sha256=sha(blob(ref,'scripts/local-bin-tooling/getkeys')),
                providers=['getkeys','glow'], receipt_prefix='getkeys-bookmarks-review-')
    meta['protected'] = sorted((set(meta['protected']) | {
        LAUNCHER, f'{DATA_ROOT}/keyhint', '.config/lf/lfrc',
        '.config/nsxiv/exec/key-handler', '.config/nvim/init.vim',
        '.config/zsh/lf-shortcutrc', '.config/zsh/vim-shortcuts.vim',
    }) - files.keys())
    config.update(description='Align the getkeys sheets with current bookmark bindings.',
                  scope='The LF, nsxiv, Vim and Zsh getkeys reference sheets.')
    return render(ref, output, meta, config, extra=PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_getkeys)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
