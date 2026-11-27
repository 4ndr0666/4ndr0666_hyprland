#!/usr/bin/env python3
"""Build a one-file MPV recovery for the reviewed Thunar installation."""

import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha
from build_thunar_playdir_update import LAUNCHER
from build_thunar_recent_update import XML_RESULT
from build_thunar_wayland_update import BACKEND, THUNAR

BASE = '440bfcc0235877e662eaa8b545204f1cbf3e3c0a'
SOURCE = 'config/4ndr0tools/thunar/actions.py'
PREPARE = '''
def prepare_mpv_recovery(data, home):
    for name, pin in data['metadata']['caller_pins'].items():
        parents(home, home/name)
        if digest(repair_source(home/name)) != pin:
            raise ValueError('Unreviewed Thunar caller preserved: ' + name)
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    backend = blob(ref, SOURCE)
    encoded = base64.b64encode(backend).decode()
    callers = {
        THUNAR: XML_RESULT,
        LAUNCHER: sha(blob(BASE, 'config/4ndr0tools/thunar/playdir.sh')),
    }
    meta.update(files={BACKEND: dict.fromkeys((sha(blob(BASE, SOURCE)), sha(backend)), encoded)},
                caller_pins=callers, executable_paths=[], providers=['mpv', 'gio', 'thunar'],
                receipt_prefix='thunar-mpv-review-')
    meta['protected'] = sorted((set(meta['protected']) | callers.keys() | {
        '.config/zsh/.zprofile', '.config/zsh/.zshrc', '.config/zsh/aliasrc',
        '.config/zsh/functions.zsh', '.config/zsh/bm-dirs', '.config/zsh/bm-files',
        '.config/lf/lfrc', '.config/nsxiv/exec/key-handler', '.config/nvim/init.vim',
    }) - {BACKEND})
    config.update(description='Start Thunar playback when the optional MPV playdir profile is unavailable.',
                  scope='Only the shared Thunar action dispatcher.')
    return render(ref, output, meta, config, extra=PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_mpv_recovery)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
