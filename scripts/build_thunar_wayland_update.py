#!/usr/bin/env python3
"""Build a guarded workstation update for the reviewed Thunar custom actions."""
import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_menu_preferences_update import BEFORE, AFTER, THUNAR
from build_rofibeats_update import blob, render, sha

BACKEND = '.config/4ndr0tools/thunar/actions.py'
REPAIRED = '45b6f6561fd852ef9eb62b4b8c862240aff3d4f1b0e437089c388a7b7be3b01d'
PREPARE = '''
def prepare_thunar_wayland(data, home):
    meta = data['metadata']
    name = meta['thunar_path']
    parents(home, home/name)
    raw = repair_source(home/name)
    pin = digest(raw)
    before, corrected, after = meta['thunar_pins']
    if pin in (before, corrected):
        raw = transform_thunar_wayland(raw)
    elif pin != after:
        raise ValueError('Thunar actions differ from the reviewed copies; preserved: ' + name)
    if digest(raw) != after:
        raise ValueError('Thunar action output differs from its reviewed hash')
    encoded = base64.b64encode(raw).decode()
    meta['files'][name] = {pin: encoded, after: encoded}
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    backend = blob(ref, 'config/4ndr0tools/thunar/actions.py')
    encoded = base64.b64encode(backend).decode()
    meta.update(files={THUNAR: {}, BACKEND: {'absent': encoded, sha(backend): encoded}},
                thunar_path=THUNAR, thunar_pins=[BEFORE, AFTER, REPAIRED],
                executable_paths=[], receipt_prefix='thunar-wayland-review-',
                providers=['thunar', 'python3', 'zenity', 'wl-copy', 'gio', 'pkexec', 'sudoedit',
                           'xdg-terminal-exec', 'kitty', 'feh', 'diffuse', 'ffmpeg', 'mpv',
                           'udisksctl', 'awww', 'hyprctl'])
    meta['protected'] = sorted((set(meta['protected']) | {'.config/4ndr0tools/dispatch/open.py',
        '.local/bin/dmenuhandler', '.local/bin/wl-handler', '.local/bin/linkhandler',
        '.config/hypr/UserScripts/WallpaperSelect.sh', '.config/hypr/scripts/WallustAwww.sh',
        '.config/hypr/scripts/Refresh.sh'}) - {THUNAR, BACKEND})
    config.update(description='Migrate the reviewed Thunar custom actions for Wayland.',
                  scope='Thunar uca.xml and the shared user-local action dispatcher.')
    transform = blob(ref, 'scripts/thunar_wayland_transform.py')
    return render(ref, output, meta, config, extra=b'\n'+transform+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_thunar_wayland)')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
