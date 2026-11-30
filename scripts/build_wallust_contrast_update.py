#!/usr/bin/env python3
"""Package the desktop Wallust contrast config and template update."""

import argparse
import base64
import json
from pathlib import Path
import tomllib
from zipfile import ZipFile

from build_rofibeats_update import blob, render, resolve_ref, sha

BASE = '7fbb77b8e3df8efacb60da12f5f726c67591ecf7'
CONFIG = 'wallust/wallust.toml'
TEMPLATE = 'wallust/templates/colors-rofi.rasi'
ARCHIVE_PINS = {
    CONFIG: '421d03b5674900daef9e43be88b1360b9c6a0b5e4a36d5933ea0e90d2c1088fb',
    TEMPLATE: 'c112a65f439896ddf39581d50581daa3be4089897a71e86c3d931da00aeeece7',
}


def reviewed_personal_config(raw):
    if sha(raw) != ARCHIVE_PINS[CONFIG]:
        raise ValueError('Unexpected personal Wallust configuration')
    # 3.5 names the same dark salience family explicitly.
    result = raw.replace(b'palette = "salience"', b'palette = "saliencedark"')
    result = result.replace(b'[templates]', b'check_contrast = true\n\n[templates]')
    before, after = (tomllib.loads(value.decode()) for value in (raw, result))
    before.update(palette='saliencedark', check_contrast=True)
    if before != after:
        raise ValueError('Personal Wallust settings changed outside the reviewed migration')
    return result


def build(ref, output, personal_archive=None):
    ref = resolve_ref(ref)
    files = {}
    for path in (CONFIG, TEMPLATE):
        prior = blob(BASE, 'config/' + path)
        payload = blob(ref, 'config/' + path)
        encoded = base64.b64encode(payload).decode()
        files['.config/' + path] = dict.fromkeys((sha(prior), sha(payload)), encoded)
    if personal_archive is not None:
        with ZipFile(personal_archive) as archive:
            originals = {path: archive.read(path) for path in ARCHIVE_PINS}
        if any(sha(raw) != ARCHIVE_PINS[path] for path, raw in originals.items()):
            raise ValueError('Wallust archive differs from the reviewed files')
        config = reviewed_personal_config(originals[CONFIG])
        files['.config/' + CONFIG].update(
            dict.fromkeys((ARCHIVE_PINS[CONFIG], sha(config)), base64.b64encode(config).decode())
        )
        variants = files['.config/' + TEMPLATE]
        variants[ARCHIVE_PINS[TEMPLATE]] = variants[sha(blob(ref, 'config/' + TEMPLATE))]

    metadata = dict(
        candidate=ref, hosts=['theworkpc'], files=files,
        protected=[
            '.config/hypr/scripts/WallustAwww.sh',
            '.config/hypr/UserScripts/WallpaperSelect.sh',
            '.config/waybar/wallust/colors-waybar.css',
            '.config/rofi/wallust/colors-rofi.rasi',
        ],
        receipt_prefix='wallust-contrast-review-', providers=['wallust', 'rofi', 'waybar'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, require_prompt_toolkit=False,
        required_commands=['python3', 'wallust'], unchanged_status='ALREADY_REPAIRED',
        next_session_command=None,
        description='Improve Wallust palette and Rofi text contrast.',
        scope='Update only the reviewed Wallust TOML and Rofi template. No wallpaper generation, reload or package change during installation.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--personal-archive', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output, args.personal_archive), indent=2))
