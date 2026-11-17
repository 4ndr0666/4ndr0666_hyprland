#!/usr/bin/env python3
"""Build the exact-input, file-only personal color picker/calculator repair."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
from build_personal_layout_update import ROOT, blob, sha

FIX = 'tests/fixtures/personal-paths/picker-calc-desktop-20261117/'
PINS = {
    '.config/hypr/UserScripts/colorpicker': '68c6124997b97d17779924513ae6ebd5b28953a36a795cf3dae261a06073035e',
    '.config/hypr/UserScripts/RofiCalc.sh': 'ff841d1027157aeb07a53afd61d332f0273805ccce2d91eae105a8ccade4f5a4',
}


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref+'^{commit}'], text=True, timeout=15).strip()
    files = {}
    for name, pin in PINS.items():
        rel = name.removeprefix('.config/hypr/')
        before = blob(ref, FIX+Path(rel).name)
        after = blob(ref, 'config/hypr/'+rel)
        if sha(before) != pin:
            raise ValueError('Reviewed native input changed: '+name)
        files[name] = {sha(v): base64.b64encode(after).decode() for v in [before, after]}
    pins = json.loads(blob(ref, 'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = sorted((set(pins['paths']) | {'.config/hypr/configs/TouchpadControl.lua'}) - set(files))
    metadata = dict(candidate=ref, hosts=['theworkpc'], loaders=[pins['loader_sha256']], files=files,
                    executable_paths=sorted(files), protected=protected, receipt_prefix='picker-calc-review-',
                    providers=['hyprpicker', 'rofi', 'qalc', 'wl-copy', 'magick', 'convert', 'notify-send', 'timeout'])
    config = dict(candidate=ref, allow_package_install=False, required_commands=['python3', 'bash'],
                  require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
                  description='Repair private color previews and repeated Rofi calculation; retain shortcuts and theme.',
                  help_epilog='Common commands:\n  python3 update.py                  # guarded file repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration using printed journal',
                  scope='Only UserScripts/colorpicker and RofiCalc.sh; private scratch, provider/error handling, literal calculator arguments and no global Rofi signals. Preserve0755, existing shortcuts/themes,401other known paths and all nested copies. Installation performs no clipboard, graphical, reload, process, service or package action.')
    encoded = base64.b64encode(json.dumps(dict(metadata=metadata, config=config), sort_keys=True, separators=(',', ':')).encode())
    raw = b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py', 'idle_startup_update_runtime.py', 'file_repair_update_runtime.py']:
        raw += blob(ref, 'scripts/'+name) + b'\n'
    raw += b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output = Path(output); output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw); output.chmod(0o700)
    return dict(candidate=ref, path=str(output), bytes=len(raw), sha256=sha(raw))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref', required=True); p.add_argument('--output', type=Path, required=True)
    args = p.parse_args(); print(json.dumps(build(args.source_ref, args.output), indent=2))
