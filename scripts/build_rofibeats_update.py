#!/usr/bin/env python3
"""Build the guarded RofiBeats file update for the captured desktop."""

import argparse
import base64
import json
from pathlib import Path
import subprocess

from build_personal_layout_update import ROOT, blob, sha

BASELINE = '7cf6218fa778f98e459210a7b77e47cfc0026235'
ENTRY = '.config/hypr/UserScripts/RofiBeats.sh'
ENTRY_PIN = '5c2ea38006bbfa22e67974251573782939ce89c4f509beca7aa8707af1718a2b'
BACKEND = '.config/hypr/scripts/RofiBeats.py'


def source_path(name):
    return 'config/hypr/' + name.removeprefix('.config/hypr/')


def metadata_for(ref):
    before = blob(BASELINE, source_path(ENTRY))
    if sha(before) != ENTRY_PIN:
        raise ValueError('RofiBeats baseline differs from the desktop receipt')
    entry = blob(ref, source_path(ENTRY))
    backend = blob(ref, source_path(BACKEND))
    entry_data = base64.b64encode(entry).decode()
    backend_data = base64.b64encode(backend).decode()
    files = {
        ENTRY: {ENTRY_PIN: entry_data, sha(entry): entry_data},
        BACKEND: {'absent': backend_data, sha(backend): backend_data},
    }
    pins = json.loads(blob(ref, 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = set(pins['paths']) | {
        '.config/hypr/configs/TouchpadControl.lua', '.config/hypr/scripts/KeyHintActions.py',
    }
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], loaders=[pins['loader_sha256']], files=files,
        executable_paths=[ENTRY], protected=sorted(protected - set(files)),
        receipt_prefix='rofibeats-review-', providers=['python3', 'mpv', 'rofi', 'notify-send'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3', 'bash'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Repair the RofiBeats menu and limit playback controls to its own MPV player.',
        help_epilog=(
            'Common commands:\n'
            '  python3 update.py                  # guarded file repair and private receipt\n'
            '  python3 update.py --plan           # applicability only\n'
            '  python3 update.py --rollback FILE  # guarded restoration using printed journal'
        ),
        scope=(
            'Repair UserScripts/RofiBeats.sh and add scripts/RofiBeats.py. Preserve 403 other known paths, '
            'including both key-hint menus and their backend. Installation only changes those two files. '
            'Existing station data, themes and playback are outside the installer transaction.'
        ),
    )
    return metadata, config


def render(ref, output, metadata, config, *, extra=b'', main='file_repair_main(DATA)'):
    data = base64.b64encode(json.dumps(dict(metadata=metadata, config=config), sort_keys=True, separators=(',', ':')).encode())
    raw = b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py', 'idle_startup_update_runtime.py', 'file_repair_update_runtime.py']:
        raw += blob(ref, 'scripts/' + name) + b'\n'
    raw += extra
    raw += b'\nDATA=json.loads(base64.b64decode("' + data + b'"))\nif __name__=="__main__":\n    raise SystemExit(' + main.encode() + b')\n'
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw)
    output.chmod(0o700)
    return dict(candidate=ref, path=str(output), bytes=len(raw), sha256=sha(raw))


def resolve_ref(ref):
    return subprocess.check_output(
        ['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True, timeout=15,
    ).strip()


def build(ref, output):
    ref = resolve_ref(ref)
    metadata, config = metadata_for(ref)
    return render(ref, output, metadata, config)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
