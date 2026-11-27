#!/usr/bin/env python3
"""Build the pinned desktop helper-only Lua controls repair and non-activating probes."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT = Path(__file__).resolve().parents[1]
FIX = 'tests/fixtures/personal-paths/lua-controls-desktop/'


def metadata(ref):
    data = parent.metadata(ref)
    files = {}
    for name in ['scripts/Animations.sh', 'scripts/ChangeBlur.sh', 'scripts/MonitorProfiles.sh']:
        before = parent.blob(ref, FIX + name)
        after = parent.blob(ref, 'config/hypr/' + name)
        files['.config/hypr/' + name] = {'optional': False, 'variants': {parent.sha(before): base64.b64encode(after).decode(), parent.sha(after): base64.b64encode(after).decode()}}
    raw = parent.blob(ref, 'config/hypr/scripts/LuaControls.py')
    files['.config/hypr/scripts/LuaControls.py'] = {'optional': False, 'variants': {'absent': base64.b64encode(raw).decode(), parent.sha(raw): base64.b64encode(raw).decode()}}
    data.update(files=files, hosts=['theworkpc'], backend_sha256=parent.sha(raw))
    return data


def build(ref, output):
    ref = subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True).strip()
    config = {'candidate': ref, 'allow_package_install': False, 'required_commands': ['python3','hyprctl'], 'require_prompt_toolkit': False,
              'unchanged_status': 'ALREADY_REPAIRED', 'next_session_command': None,
              'description': 'Repair three reviewed Lua controls entry scripts plus their shared backend. Preserve current animation/monitor data; collect option and compile-only API observations without activating a selector, effect, layout or reload.',
              'scope': 'Helper code only: Animations.sh, ChangeBlur.sh, MonitorProfiles.sh, LuaControls.py. User profile/config data stays untouched.',
              'help_epilog': 'Common commands:\n  python3 update.py                  # guarded helper repair and non-activating probes\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore the printed helper-only journal'}
    encoded = base64.b64encode(json.dumps({'metadata': metadata(ref), 'config': config},sort_keys=True,separators=(',',':')).encode()).decode()
    raw = '#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py']:
        raw += parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw += 'PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(controls_update_main(PERSONAL))\n'
    raw = raw.encode();output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--source-ref',required=True);cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args();print(json.dumps(build(args.source_ref,args.output),indent=2))
