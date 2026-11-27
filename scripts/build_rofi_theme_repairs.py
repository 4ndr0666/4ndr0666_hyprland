#!/usr/bin/env python3
"""Build guarded repairs for the reviewed desktop Rofi theme files."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha


def build(ref, output):
    ref = resolve_ref(ref)
    pins = json.loads(blob(ref, 'tests/fixtures/rofi-desktop-theme-pins.json'))
    files = {}
    for name, before in pins['targets'].items():
        after = blob(ref, 'config/rofi/' + name)
        data = base64.b64encode(after).decode()
        files['.config/rofi/' + name] = dict.fromkeys((before, sha(after)), data)
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], files=files,
        protected=['.config/rofi/' + name for name in pins['protected']],
        receipt_prefix='rofi-theme-repair-review-', providers=['python3', 'rofi'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3', 'bash', 'rofi'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Repair the desktop Rofi syntax, palette references, and duplicate declarations.',
        scope='Fix the 14 reviewed Rasi files and preserve the 46 other captured paths.',
    )
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
