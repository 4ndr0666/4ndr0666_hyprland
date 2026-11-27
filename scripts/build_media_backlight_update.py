#!/usr/bin/env python3
"""Build captured-input media/backlight repairs with non-activating observations."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT=Path(__file__).resolve().parents[1]
BASE='2a0b6845d3127eb1973a0063aa27a2a862a55f27'
NAMES=['scripts/MediaCtrl.sh','scripts/Brightness.sh','scripts/BrightnessKbd.sh','scripts/Backlight.sh']


def metadata(ref):
    data=parent.metadata(ref); files={}
    for name in NAMES:
        after=parent.blob(ref,'config/hypr/'+name); variants={parent.sha(after):base64.b64encode(after).decode()}
        if name=='scripts/Backlight.sh':variants['absent']=base64.b64encode(after).decode()
        else:
            for before in [parent.blob(BASE,'config/hypr/'+name),parent.blob(ref,'tests/fixtures/personal-paths/media-backlight-desktop/'+name)]:
                variants[parent.sha(before)]=base64.b64encode(after).decode()
        files['.config/hypr/'+name]={'optional':False,'variants':variants}
    data.update(files=files,hosts=['theworkpc']); return data


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip()
    config={'candidate':ref,'allow_package_install':False,'required_commands':['python3','hyprctl'],
            'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED','next_session_command':None,
            'scope':'MediaCtrl.sh, Brightness.sh, BrightnessKbd.sh and the shared Backlight.sh only. Read-only provider/device observations; no brightness/playback action, reload, profile, package or daemon change.',
            'description':'Repair reviewed media/backlight helpers and collect read-only availability and level/status observations. Missing hardware or providers are reported explicitly.',
            'help_epilog':'Common commands:\n  python3 update.py                  # guarded repair and read-only observations\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore printed file-only journal'}
    encoded=base64.b64encode(json.dumps({'metadata':metadata(ref),'config':config},sort_keys=True,separators=(',',':')).encode()).decode()
    raw='#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py','media_backlight_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw+='PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(media_backlight_main(PERSONAL))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True);raw=raw.encode()
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--source-ref',required=True);cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args();print(json.dumps(build(args.source_ref,args.output),indent=2))
