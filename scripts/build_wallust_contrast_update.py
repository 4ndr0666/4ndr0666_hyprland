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


def reviewed_personal_config(raw, major):
    if sha(raw) != ARCHIVE_PINS[CONFIG]:
        raise ValueError('Unexpected personal Wallust configuration')
    palette = 'saliencedark' if major == '3' else 'salience'
    result = raw.replace(b'palette = "salience"', f'palette = "{palette}"'.encode())
    result = result.replace(b'[templates]', b'check_contrast = true\n\n[templates]')
    before, after = (tomllib.loads(value.decode()) for value in (raw, result))
    before.update(palette=palette, check_contrast=True)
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
    canonical = blob(ref, 'config/' + CONFIG)
    original = blob(BASE, 'config/' + CONFIG)
    canonical_v4 = canonical.replace(b'palette = "saliencedark"', b'palette = "salience"\nstyle = "dark"')
    config_families = [(original, canonical, canonical_v4)]
    if personal_archive is not None:
        with ZipFile(personal_archive) as archive:
            originals = {path: archive.read(path) for path in ARCHIVE_PINS}
        if any(sha(raw) != ARCHIVE_PINS[path] for path, raw in originals.items()):
            raise ValueError('Wallust archive differs from the reviewed files')
        config_families.append((originals[CONFIG], reviewed_personal_config(originals[CONFIG], '3'),
                                reviewed_personal_config(originals[CONFIG], '4')))
        variants = files['.config/' + TEMPLATE]
        variants[ARCHIVE_PINS[TEMPLATE]] = variants[sha(blob(ref, 'config/' + TEMPLATE))]

    renderer_variants = {'3': {}, '4': {}}
    for family in config_families:
        for major, payload in zip(renderer_variants, family[1:], strict=True):
            renderer_variants[major].update(dict.fromkeys(map(sha, family), base64.b64encode(payload).decode()))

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
    encoded = base64.b64encode(json.dumps(renderer_variants, sort_keys=True).encode())
    probe = blob(ref, 'scripts/wallust_contrast_preflight.py')
    extra = probe + b'\nRENDERER_VARIANTS=json.loads(base64.b64decode("' + encoded + b'"))\n'
    return render(ref, output, metadata, config, extra=extra,
                  main='file_repair_main(dict(DATA, renderer_variants=RENDERER_VARIANTS), prepare_wallust_contrast)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--personal-archive', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output, args.personal_archive), indent=2))
