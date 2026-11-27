#!/usr/bin/env python3
"""Build the exact-input manual-lock ordering repair, without activating a lock."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT=Path(__file__).resolve().parents[1]
BASE='1e50ece8755305935ce0b76e74be3bef625463a2'


def metadata(ref):
    data=parent.metadata(ref);name='config/hypr/scripts/LockScreen.sh';before=parent.blob(BASE,name)
    original=json.loads(parent.blob(ref,'tests/fixtures/personal-paths/capture-manifest.json'))
    if parent.sha(before)!=original['files']['scripts/LockScreen.sh']:raise ValueError('Native lock input baseline drift')
    after=parent.blob(ref,name);encoded=base64.b64encode(after).decode()
    pins=json.loads(parent.blob(ref,'tests/fixtures/personal-paths/keyboard-global-desktop/receipt-pins.json'))
    data.update(files={'.config/hypr/scripts/LockScreen.sh':{'optional':False,'variants':{parent.sha(raw):encoded for raw in [before,after]}}},hosts=['theworkpc'],loaders=sorted(set(data['loaders'])|{pins['loader_sha256']}))
    return data


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip()
    config={'candidate':ref,'allow_package_install':False,'required_commands':['python3','bash','timeout','hyprctl','hyprlock'],
            'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED','next_session_command':None,
            'scope':'LockScreen.sh only: start a detached current-compositor lock client before bounded optional weather. No actual lock, weather request, reload, input, profile, startup, package or service action from updater.',
            'description':'Repair reviewed manual-lock ordering and collect read-only lock/weather path evidence.',
            'help_epilog':'Common commands:\n  python3 update.py                  # guarded repair and read-only evidence\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore printed helper journal'}
    data={'metadata':metadata(ref),'config':config}
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).decode();raw='#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py','keyboard_global_update_runtime.py','lock_weather_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw+='PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(lock_weather_main(PERSONAL))\n'
    raw=raw.encode();output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
