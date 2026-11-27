#!/usr/bin/env python3
"""Build narrow native-verified border/refresh/retirement/rule-helper repairs."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT = Path(__file__).resolve().parents[1]
FIX = 'tests/fixtures/personal-paths/refresh-desktop/'


def variants(ref):
    files = {}
    for name in ['scripts/Refresh.sh', 'scripts/RefreshNoWaybar.sh',
                 'scripts/RainbowBordersToggle.sh', 'scripts/UserConfigsSwitcher.sh',
                 'scripts/update_WindowRules.sh']:
        before = parent.blob(ref, FIX + name)
        after = parent.blob(ref, 'config/hypr/' + name)
        files[name] = {'optional': False, 'variants': {parent.sha(before): after, parent.sha(after): after}}
    name = 'UserScripts/RainbowBorders.sh'
    before = parent.blob(ref, FIX + name)
    after = parent.blob(ref, 'config/hypr/' + name)
    modes = {}
    for mode in ['wallust_random', 'rainbow', 'gradient_flow']:
        old = parent.replace_once(before, b'EFFECT_TYPE="wallust_random"', b'EFFECT_TYPE="' + mode.encode() + b'"')
        new = parent.replace_once(after, b'EFFECT_TYPE="wallust_random"', b'EFFECT_TYPE="' + mode.encode() + b'"')
        modes[parent.sha(old)] = new
        modes[parent.sha(new)] = new
    # Repair the chosen state in place; absence never enables a disabled effect.
    files[name] = {'optional': True, 'variants': modes}
    files[name + '.bak'] = {'optional': True, 'variants': dict(modes)}
    return files


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True).strip()
    metadata = parent.metadata(ref)
    metadata['files'] = {'.config/hypr/' + n: {'optional': x['optional'], 'variants': {pin: base64.b64encode(raw).decode() for pin, raw in x['variants'].items()}} for n, x in variants(ref).items()}
    metadata['hosts'] = ['theworkpc']
    metadata['source_capture_files'] = sorted({n.removeprefix('.config/hypr/') for n in metadata['files']} | {'hyprland.lua', 'configs/ENVariables.lua', 'UserConfigs/ENVariables.lua'})
    config = {'candidate': ref, 'allow_package_install': False, 'required_commands': [],
              'require_prompt_toolkit': False, 'unchanged_status': 'ALREADY_REPAIRED',
              'next_session_command': 'hyprctl reload && hyprctl configerrors',
              'description': 'Repair verified border IPC, finite-effect lifecycle, switcher retirement and guarded rule helper. No daemon or package changes are invoked.',
              'help_epilog': 'Common commands:\n  python3 update.py                  # repair, reload and collect native evidence\n  python3 update.py --plan           # check only; no activation\n  python3 update.py --rollback FILE  # guarded file recovery; no package or daemon changes',
              'scope': 'Five helper files plus the existing active/disabled border script only; preserve user configuration, enabled state and selected effect mode.'}
    encoded = base64.b64encode(json.dumps({'metadata': metadata, 'config': config}, sort_keys=True, separators=(',', ':')).encode()).decode()
    raw = ('#!/usr/bin/env python3\n' + parent.blob(ref, 'scripts/user_tools_update_runtime.py').decode()
           + '\n' + parent.blob(ref, 'scripts/personal_path_update_runtime.py').decode()
           + '\n' + parent.blob(ref, 'scripts/refresh_native_probe_runtime.py').decode()
           + '\nPERSONAL=json.loads(base64.b64decode("' + encoded + '"))\n'
           + 'if __name__=="__main__":\n    raise SystemExit(refresh_native_main(PERSONAL))\n').encode()
    output = Path(output)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Existing artifact differs; choose another output path')
    output.write_bytes(raw)
    output.chmod(0o700)
    return {'candidate': ref, 'path': str(output), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
