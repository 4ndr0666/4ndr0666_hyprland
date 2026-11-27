#!/usr/bin/env python3
"""Build the three-file repair for the reviewed desktop, with no session actions."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FIX = 'tests/fixtures/personal-paths/session-actions-desktop/'
PINS = {
    '.config/hypr/configs/Keybinds.lua': 'a426e2446bbd4c4f33b7ddb5e8458de087354dc8198b5b6b4d3508b3d84e4487',
    '.config/hypr/scripts/LockScreen.sh': '9d7b79ca709955ab915f3e1dae6db0f83b7d119dce4151973e4739cf1a7dd1fc',
    '.config/wlogout/layout': 'a874fe0359dddb104d2b3941795927d8522ac1fc54a86b14dc151ec3013ce2a4',
}


def blob(ref, name):
    return subprocess.check_output(['git', '-C', str(ROOT), 'show', ref + ':' + name], timeout=15)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def replacement(name, before, ref):
    if name.endswith('LockScreen.sh'):
        return blob(ref, 'config/hypr/scripts/LockScreen.sh')
    old, new = ((b'hl.dsp.exec_cmd("hyprctl dispatch exit 0")', b'hl.dsp.exit()')
                if name.endswith('Keybinds.lua') else
                (b'"action" : "hyprctl dispatch exit"', b'"action" : "hyprctl dispatch \'hl.dsp.exit()\'"'))
    if before.count(old) != 1:
        raise ValueError('Reviewed callback is not unique: ' + name)
    return before.replace(old, new)


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True, timeout=15).strip()
    files = {}
    for name, pin in PINS.items():
        before = blob(ref, FIX + name)
        if sha(before) != pin:
            raise ValueError('Native baseline drift: ' + name)
        after = replacement(name, before, ref)
        files[name] = {sha(raw): base64.b64encode(after).decode() for raw in [before, after]}
    pins = json.loads(blob(ref, FIX + 'receipt-pins.json'))
    protected = sorted(set(pins) - set(files))
    metadata = dict(candidate=ref, hosts=['theworkpc'], loaders=[pins['.config/hypr/hyprland.lua']['sha256']],
                    files=files, executable_paths=['.config/hypr/scripts/LockScreen.sh'],
                    protected=protected, receipt_prefix='session-actions-repair-', providers=['hyprctl', 'hyprlock', 'wlogout', 'timeout'])
    config = dict(candidate=ref, allow_package_install=False, required_commands=['python3', 'bash', 'timeout', 'hyprctl', 'hyprlock'],
                  require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command='hyprctl reload',
                  description='Repair the reviewed lock helper and two legacy exit callbacks, preserving other personal configuration.',
                  help_epilog='Common commands:\n  python3 update.py                  # guarded repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration using printed journal',
                  scope='Three files only: LockScreen.sh, one Ctrl+Alt+Delete expression and one wlogout logout action. Preserve cursor settings, all other bindings, layout/style, idle policy and service ownership. No session action, reload, process/service/package control during installation.')
    raw = b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py', 'idle_startup_update_runtime.py', 'file_repair_update_runtime.py']:
        raw += blob(ref, 'scripts/' + name) + b'\n'
    encoded = base64.b64encode(json.dumps(dict(metadata=metadata, config=config), sort_keys=True, separators=(',', ':')).encode())
    raw += b'\nDATA=json.loads(base64.b64decode("' + encoded + b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Artifact differs; use another path')
    output.write_bytes(raw)
    output.chmod(0o700)
    return dict(candidate=ref, path=str(output), bytes=len(raw), sha256=sha(raw))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
