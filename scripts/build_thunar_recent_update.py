#!/usr/bin/env python3
"""Build the guarded PlayRecent upgrade for the accepted MPV gallery."""
import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha
from build_thunar_playdir_update import BACKEND, LAUNCHER, RESULT as XML_BASE, THUNAR

BASE = '0b3a54e64ec404fcd6f8cda5d7da3e132942876b'
XML_RESULT = '25e962ed0f15a4d98085b962c19d8038b100ed4e8cbabbbd77d10a0809746e46'
PREPARE = '''
def prepare_recent(data, home):
    meta = data['metadata']
    name = meta['thunar_path']
    parents(home, home/name)
    raw = repair_source(home/name)
    pin = digest(raw)
    before, after = meta['xml_pins']
    if pin == before:
        raw = transform_recent(raw)
    elif pin != after:
        raise ValueError('Unreviewed Thunar actions preserved: ' + name)
    if digest(raw) != after:
        raise ValueError('Unexpected PlayRecent XML result')
    encoded = base64.b64encode(raw).decode()
    meta['files'][name] = {pin: encoded, after: encoded}
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    source = 'config/4ndr0tools/thunar/actions.py'
    candidate = blob(ref, source)
    encoded = base64.b64encode(candidate).decode()
    meta.update(files={THUNAR: {}, BACKEND: dict.fromkeys((sha(blob(BASE, source)), sha(candidate)), encoded)},
                thunar_path=THUNAR, xml_pins=[XML_BASE, XML_RESULT],
                providers=['thunar', 'gio', 'python3', 'mpv'], receipt_prefix='playrecent-review-',
                executable_paths=[])
    meta['protected'] = sorted((set(meta['protected']) | {
        '.config/4ndr0tools/dispatch/open.py', '.local/bin/dmenuhandler', '.local/bin/wl-handler',
        '.local/bin/linkhandler', '.config/hypr/UserScripts/WallpaperSelect.sh',
        '.config/hypr/scripts/WallustAwww.sh', '.config/hypr/scripts/Refresh.sh', LAUNCHER})
        - meta['files'].keys())
    config.update(description='Browse Thunar Recent media by recency, starting at the selected item.',
                  scope='Shared Thunar dispatcher and the existing PlayRecent action only.')
    return render(ref, output, meta, config,
                  extra=b'\n'+blob(ref, 'scripts/thunar_recent_transform.py')+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_recent)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
