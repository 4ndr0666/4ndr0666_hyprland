#!/usr/bin/env python3
"""Build the narrow desktop menu/path follow-up from literal native fixtures."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent
from build_screenshot_cli_update import MENU_BASE, MENU_SCRIPT

ROOT = Path(__file__).resolve().parents[1]
FIX = 'tests/fixtures/personal-paths/menu-desktop/'


def variants(ref):
    result = {}
    for name in ['scripts/KeyBinds.sh', 'scripts/keybinds_parser.py',
                 'scripts/4ndr0666_Quick_Settings.sh', 'UserScripts/RofiScreenshot.sh']:
        result[name] = (parent.blob(ref, FIX + name), parent.blob(ref, 'config/hypr/' + name))
    name = 'UserConfigs/UserKeybinds.lua'
    before = parent.blob(ref, FIX + name)
    after = parent.replace_once(before, b'"python3 /usr/local/bin/play-with-mpv.py"',
                                b'shell_quote(os.getenv("HOME") .. "/.config/hypr/scripts/PlayWithMPV.sh")')
    result[name] = (before, after)
    name = 'UserScripts/KeyHints.sh'
    before = parent.blob(ref, FIX + name)
    result[name] = (before, parent.replace_once(before, b'python3 /usr/local/bin/play-with-mpv.py &',
                                              b'"$HOME/.config/hypr/scripts/PlayWithMPV.sh" &'))
    name = 'scripts/KeyHints.sh'
    before = parent.current_system_hints(parent.blob(ref, 'tests/fixtures/personal-paths/current-desktop/' + name))
    result[name] = (before, parent.replace_once(before, b'"Play With MPV" | "MPV Network Profile")',
                    b'"Play With MPV")\n\t\t\t"$HOME/.config/hypr/scripts/PlayWithMPV.sh" &\n\t\t\t;;\n\t\t"MPV Network Profile")'))
    result['scripts/PlayWithMPV.sh'] = (None, parent.blob(ref, 'config/hypr/scripts/PlayWithMPV.sh'))
    return result


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True).strip()
    metadata = parent.metadata(ref)
    metadata['files'] = {}
    metadata['hosts'] = ['theworkpc']
    for name, (before, after) in variants(ref).items():
        encoded = base64.b64encode(after).decode()
        pins = {
            parent.sha(before) if before is not None else 'absent': encoded,
            parent.sha(after): encoded}
        if 'config/hypr/' + name == MENU_SCRIPT:
            pins[parent.sha(parent.blob(MENU_BASE, MENU_SCRIPT))] = encoded
        metadata['files']['.config/hypr/' + name] = {'variants': pins}
    config = {'candidate': ref, 'allow_package_install': False, 'required_commands': [],
              'require_prompt_toolkit': False, 'unchanged_status': 'ALREADY_REPAIRED',
              'next_session_command': 'hyprctl reload && hyprctl configerrors',
              'description': 'Repair reviewed desktop menu, keybind search, screenshot handling and Play with MPV routes. No packages or applications are started.',
              'scope': 'Eight pinned desktop file targets only; preserve personal settings, manual locking, hyprcat, geometry and workspace placement.'}
    encoded = base64.b64encode(json.dumps({'metadata': metadata, 'config': config}, sort_keys=True, separators=(',', ':')).encode()).decode()
    raw = ('#!/usr/bin/env python3\n' + parent.blob(ref, 'scripts/user_tools_update_runtime.py').decode()
           + '\n' + parent.blob(ref, 'scripts/personal_path_update_runtime.py').decode()
           + '\nPERSONAL=json.loads(base64.b64decode("' + encoded + '"))\n'
           + 'if __name__=="__main__":\n    raise SystemExit(personal_main(PERSONAL["metadata"],PERSONAL["config"]))\n').encode()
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
