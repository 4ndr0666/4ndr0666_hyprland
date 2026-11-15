#!/usr/bin/env python3
"""Build reviewed weather repairs; personal place is supplied only on the receiver."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT=Path(__file__).resolve().parents[1]
BASE='845c6d2095b64e6e4d650834a35f57e7fce351b3'
NAMES=['Weather.py','Weather.sh','WeatherWrap.sh']


def metadata(ref):
    data=parent.metadata(ref);files={}
    for name in NAMES:
        path='config/hypr/UserScripts/'+name;before=parent.blob(BASE,path);after=parent.blob(ref,path);encoded=base64.b64encode(after).decode()
        files['.config/hypr/UserScripts/'+name]={'optional':False,'variants':{parent.sha(raw):encoded for raw in [before,after]}}
    pins=json.loads(parent.blob(ref,'tests/fixtures/personal-paths/keyboard-global-desktop/receipt-pins.json'))
    data.update(files=files,hosts=['theworkpc'],loaders=sorted(set(data['loaders'])|{pins['loader_sha256']}));return data


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip()
    config={'candidate':ref,'allow_package_install':False,'required_commands':['python3','bash','timeout','curl'],
            'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED','next_session_command':None,
            'scope':'Three weather scripts and fixed place in UserConfigs/Weather.json. No settings outside weather, locking, input, reload, package or service changes. After installation run one bounded weather lookup using existing providers/cache.',
            'description':'Repair weather caches/fallbacks, save the chosen fixed place once and preview weather.',
            'help_epilog':'Common commands:\n  python3 update.py                  # asks for place once, updates, previews, records evidence\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore printed file-only journal; caches not rolled back'}
    encoded=base64.b64encode(json.dumps({'metadata':metadata(ref),'config':config},sort_keys=True,separators=(',',':')).encode()).decode();raw='#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py','keyboard_global_update_runtime.py','weather_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw+='PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(weather_update_main(PERSONAL))\n';raw=raw.encode()
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; use another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
