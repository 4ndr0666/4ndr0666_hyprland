#!/usr/bin/env python3
"""Build the reviewed desktop appearance migration, including native probes."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT = Path(__file__).resolve().parents[1]
FIX = 'tests/fixtures/personal-paths/appearance-desktop/'


def startup(raw):
    helper = b'''local function appearance_quote(value)
    return "'" .. value:gsub("'", "'\\\\''") .. "'"
end

'''
    raw = parent.replace_once(raw, b'hl.on("hyprland.start", function ()', helper + b'hl.on("hyprland.start", function ()')
    return parent.replace_once(raw, b'    hl.exec_cmd(UserScripts .. "/4ndr0init.sh")',
                               b'    hl.exec_cmd(UserScripts .. "/4ndr0init.sh")\n    hl.exec_cmd(appearance_quote(UserScripts .. "/gtkthemes"))')


def environment(raw):
    return parent.replace_once(raw, b'hl.env("QT_QPA_PLATFORMTHEME", "qt6ct")\n', b'')


def metadata(ref):
    data = parent.metadata(ref)
    files = {}
    for name in ['UserScripts/gtkthemes', 'initial-boot.sh', 'scripts/WallustAwww.sh', 'scripts/ThemeChanger.sh',
                 'configs/Startup_Apps.lua', 'configs/ENVariables.lua', 'scripts/DarkLight.sh']:
        before = parent.blob(ref, FIX + name)
        if name == 'scripts/DarkLight.sh':
            after = b'#!/usr/bin/env bash\nprintf "%s\\n" "Dark/light switching was retired by user preference. Existing colors and themes are retained." >&2\nexit 0\n'
        elif name == 'configs/Startup_Apps.lua':
            after = startup(before)
        elif name == 'configs/ENVariables.lua':
            after = environment(before)
        else:
            after = parent.blob(ref, 'config/hypr/' + name)
        variants = {parent.sha(before): base64.b64encode(after).decode(), parent.sha(after): base64.b64encode(after).decode()}
        if name != 'scripts/DarkLight.sh':
            canonical = parent.blob(ref, 'config/hypr/' + name)
            variants[parent.sha(canonical)] = base64.b64encode(canonical).decode()
        files['.config/hypr/' + name] = {'optional': name == 'scripts/DarkLight.sh', 'variants': variants}
    data.update(files=files, hosts=['theworkpc'], source_capture_files=[n.removeprefix('.config/hypr/') for n in files] + ['hyprland.lua', 'UserConfigs/Startup_Apps.lua', 'UserConfigs/ENVariables.lua', 'UserScripts/4ndr0init.sh', 'UserScripts/startup', 'UserScripts/startup4ndr0666'])
    # The probe, resource and policy are pinned to this same committed source.
    assets = {}
    for name in ['Colorful-Dark-Kvantum#.svg', 'Colorful-Dark-Kvantum#.kvconfig']:
        raw = parent.blob(ref, 'config/Kvantum/Colorful-Dark-Kvantum#/' + name)
        assets[name] = base64.b64encode(raw).decode()
    data['kvantum_assets'] = assets
    data['qt_probe_source'] = base64.b64encode(parent.blob(ref, 'tools/appearance/qt_probe.cpp')).decode()
    return data


def build(ref, output, qt_followup=False):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True).strip()
    data = metadata(ref)
    config = {'candidate': ref, 'allow_package_install': False, 'required_commands': [], 'require_prompt_toolkit': False,
              'unchanged_status': 'ALREADY_REPAIRED', 'next_session_command': 'hyprctl reload && hyprctl configerrors',
              'description': 'Repair reviewed desktop appearance paths, preserve personal files, apply shared GTK preferences and collect bounded native GTK/Qt evidence. Missing official theme assets may be downloaded with a pinned SHA256; no packages or services are installed/restarted.',
              'help_epilog': 'Common commands:\n  python3 update.py                  # discover, repair, apply preferences and collect evidence\n  python3 update.py --plan           # check file policy only; no download or preference writes\n  python3 update.py --rollback FILE  # guarded config recovery; leaves added theme assets\n  python3 update.py --restore-gtk FILE  # restore the printed preference journal if values still match',
              'scope': 'Reviewed appearance helpers/startup/environment plus surgical Qt settings and missing custom Kvantum resources. Keep other applications, geometry, bindings, fonts and hyprcat.'}
    if qt_followup:
        config.update(next_session_command=None, description='Repair Qt6 normal font weight and inspect actual Qt5/Qt6 proxy/base styles. Only the Qt6 general-font field may change; no GTK writes, downloads, reload, packages or daemon actions.', scope='Qt6 general-font serialization only; other reviewed files remain anchors.', help_epilog='Common commands:\n  python3 update.py                  # correct font format and collect Qt evidence\n  python3 update.py --plan           # inspect only\n  python3 update.py --rollback FILE  # restore the printed one-file journal')
    encoded = base64.b64encode(json.dumps({'metadata': data, 'config': config}, sort_keys=True, separators=(',', ':')).encode()).decode()
    raw = '#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py', 'personal_path_update_runtime.py', 'refresh_native_probe_runtime.py', 'appearance_profile.py', 'appearance_update_runtime.py']:
        raw += parent.blob(ref, 'scripts/' + name).decode() + '\n'
    entry = 'qt_followup_main' if qt_followup else 'appearance_main'
    raw += 'PERSONAL=json.loads(base64.b64decode("' + encoded + '"))\nif __name__=="__main__":\n    raise SystemExit(' + entry + '(PERSONAL))\n'
    raw = raw.encode()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Existing artifact differs; choose another output path')
    output.write_bytes(raw)
    output.chmod(0o700)
    return {'candidate': ref, 'path': str(output), 'bytes': len(raw), 'sha256': parent.sha(raw)}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    cli.add_argument('--qt-followup', action='store_true')
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output, args.qt_followup), indent=2))
