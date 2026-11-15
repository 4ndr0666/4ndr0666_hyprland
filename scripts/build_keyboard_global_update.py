#!/usr/bin/env python3
"""Build the exact-input global keyboard repair; preserve both existing bindings."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT=Path(__file__).resolve().parents[1]
BASE='990912fa637900bf5558c76d5b47616144ee2c54'
FIX='tests/fixtures/personal-paths/keyboard-global-desktop/'


def metadata(ref):
    data=parent.metadata(ref);name='config/hypr/scripts/KeyboardLayout.sh'
    before=parent.blob(ref,FIX+'scripts/KeyboardLayout.sh');pins=json.loads(parent.blob(ref,FIX+'receipt-pins.json'))
    if parent.sha(before)!=pins['global_helper_sha256']:raise ValueError('Native input fixture drift')
    after=parent.blob(ref,name);encoded=base64.b64encode(after).decode()
    variants={parent.sha(raw):encoded for raw in [before,parent.blob(BASE,name),after]}
    data.update(files={'.config/hypr/scripts/KeyboardLayout.sh':{'optional':False,'variants':variants}},hosts=['theworkpc'],loaders=sorted(set(data['loaders'])|{pins['loader_sha256']}))
    return data


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip()
    config={'candidate':ref,'allow_package_install':False,'required_commands':['python3','bash','hyprctl'],
            'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED','next_session_command':None,
            'scope':'Global KeyboardLayout.sh only. Preserve both bindings, per-window helper/listener/cache, initializer, startup, keymaps, profiles and packages. Read-only status query; no layout switching or reload.',
            'description':'Repair reviewed global keyboard status/switch and collect a read-only receipt.',
            'help_epilog':'Common commands:\n  python3 update.py                  # guarded repair and status receipt\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # guarded file recovery, never switches layouts'}
    data={'metadata':metadata(ref),'config':config}
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).decode()
    raw='#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py','keyboard_global_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw+='PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(keyboard_global_main(PERSONAL))\n'
    raw=raw.encode();output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
