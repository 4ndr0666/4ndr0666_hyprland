#!/usr/bin/env python3
"""Build a guarded update for the reviewed LF bookmark chooser and bm-route."""
import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha

LF = '.config/lf/lfrc'
ROUTE = '.local/bin/bm-route'
HELPER = '.config/4ndr0tools/lf/bookmarks.py'
LF_BASE = '84b2da85217496ecf1bea4582232d35a4d622ea6ec78bd8ae0ccd78bee218766'
LF_RESULT = '8b6388d9ccfdd9c3b6a008ec100da2aed036e96adf16c57fcfb2bf941d148797'
ROUTE_BASE = '576cc338caab5afcabc7e631e366cc856240d50a3c4df98c98b81ed14cf95dfe'
PREPARE = '''
def prepare_lf_bookmarks(data, home):
    meta = data['metadata']
    path = meta['lf_path']
    parents(home, home/path)
    raw = repair_source(home/path)
    pin = digest(raw)
    before, after = meta['lf_pins']
    if pin == before:
        raw = transform_lf_bookmarks(raw)
    elif pin != after:
        raise ValueError('Unreviewed LF config preserved: ' + path)
    if digest(raw) != after:
        raise ValueError('Unexpected LF transformation')
    encoded = base64.b64encode(raw).decode()
    meta['files'][path] = {pin: encoded, after: encoded}
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    files = {LF: {}}
    for name, source, before in [(ROUTE, 'bm-route', ROUTE_BASE), (HELPER, 'bookmarks.py', 'absent')]:
        body = blob(ref, 'config/4ndr0tools/lf/'+source)
        encoded = base64.b64encode(body).decode()
        files[name] = dict.fromkeys((before, sha(body)), encoded)
    meta.update(files=files, lf_path=LF, lf_pins=[LF_BASE, LF_RESULT], executable_paths=[ROUTE],
                receipt_prefix='lf-bookmark-review-', providers=['lf', 'fzf', 'python3', 'cp', 'mv'])
    meta['protected'] = sorted((set(meta['protected']) | {
        '.config/4ndr0tools/dispatch/open.py', '.local/bin/linkhandler',
        '.local/bin/dmenuhandler', '.local/bin/wl-handler', '.config/Thunar/uca.xml',
        '.config/4ndr0tools/thunar/actions.py', '.config/Thunar/scripts/playdir.sh',
        '.config/hypr/UserScripts/WallpaperSelect.sh', '.config/hypr/scripts/WallustAwww.sh',
        '.config/hypr/scripts/Refresh.sh', '.config/lf/shortcutrc', '.config/shell/bm-dirs',
        '.config/shell/bm-files', '.local/bin/shortcuts'}) - files.keys())
    config.update(description='Use LF bookmarks for jump, copy and move without shell evaluation.',
                  scope='LF J, C and M chooser commands, bm-route and one shared helper.')
    return render(ref, output, meta, config,
                  extra=b'\n'+blob(ref, 'scripts/lf_bookmark_transform.py')+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_lf_bookmarks)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
