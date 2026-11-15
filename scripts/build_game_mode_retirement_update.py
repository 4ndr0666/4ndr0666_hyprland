#!/usr/bin/env python3
"""Build the requested Game Mode retirement and read-only blur binding capture."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT = Path(__file__).resolve().parents[1]
BASE = '568bd6d4ad67a8a3e4e85e9d84958cec5ffd00b3'


def metadata(ref):
    data = parent.metadata(ref)
    files = {}
    for name in ['scripts/GameMode.sh', 'scripts/4ndr0666_Quick_Settings.sh']:
        before = parent.blob(BASE, 'config/hypr/' + name)
        after = parent.blob(ref, 'config/hypr/' + name)
        variants = {parent.sha(before): base64.b64encode(after).decode(), parent.sha(after): base64.b64encode(after).decode()}
        if name == 'scripts/GameMode.sh':
            original = parent.blob(ref, 'tests/fixtures/personal-paths/game-mode-retirement/GameMode.sh')
            variants[parent.sha(original)] = base64.b64encode(after).decode()
        files['.config/hypr/' + name] = {'optional': False, 'variants': variants}
    data.update(files=files, hosts=['theworkpc'])
    return data


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True, timeout=30).strip()
    config = {'candidate': ref, 'allow_package_install': False, 'required_commands': ['python3', 'hyprctl'],
              'require_prompt_toolkit': False, 'unchanged_status': 'ALREADY_RETIRED', 'next_session_command': None,
              'scope': 'Remove the Game Mode menu action and replace its script with an inert compatibility notice; preserve original in backup. No compositor effects, wallpaper, daemon, profile or package actions.',
              'description': 'Retire Game Mode as requested and collect read-only blur options and matching bindings. No blur action or reload is invoked.',
              'help_epilog': 'Common commands:\n  python3 update.py                  # retire and collect read-only evidence\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore the printed file-only journal'}
    encoded = base64.b64encode(json.dumps({'metadata': metadata(ref), 'config': config}, sort_keys=True, separators=(',', ':')).encode()).decode()
    raw = '#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py', 'personal_path_update_runtime.py', 'refresh_native_probe_runtime.py', 'lua_controls_update_runtime.py', 'game_mode_retirement_runtime.py']:
        raw += parent.blob(ref, 'scripts/' + name).decode() + '\n'
    raw += 'PERSONAL=json.loads(base64.b64decode("' + encoded + '"))\nif __name__=="__main__":\n    raise SystemExit(game_retirement_main(PERSONAL))\n'
    output = Path(output); output.parent.mkdir(parents=True, exist_ok=True); raw = raw.encode()
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw); output.chmod(0o700)
    return {'candidate': ref, 'path': str(output), 'bytes': len(raw), 'sha256': parent.sha(raw)}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True); cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args(); print(json.dumps(build(args.source_ref, args.output), indent=2))
