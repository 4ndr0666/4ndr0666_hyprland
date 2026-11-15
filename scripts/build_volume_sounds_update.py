#!/usr/bin/env python3
"""Build the captured-input audio repair and read-only receipt."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_personal_path_update as parent

ROOT=Path(__file__).resolve().parents[1]
BASE='6ec05c66f1bc783d035ef64a8cbf8deff3ba290f'


def metadata(ref):
    data=parent.metadata(ref);files={}
    for name in ['Volume.sh','Sounds.sh','MediaCtrl.sh','Backlight.sh']:
        before=parent.blob(BASE,'config/hypr/scripts/'+name)
        if name in ['Volume.sh','Sounds.sh'] and before!=parent.blob(ref,'tests/fixtures/personal-paths/volume-sounds-desktop/scripts/'+name):
            raise ValueError('Literal native fixture differs from its reviewed baseline: '+name)
        after=parent.blob(ref,'config/hypr/scripts/'+name)
        files['.config/hypr/scripts/'+name]={'optional':False,'variants':{parent.sha(before):base64.b64encode(after).decode(),parent.sha(after):base64.b64encode(after).decode()}}
    data.update(files=files,hosts=['theworkpc']);return data


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip()
    config={'candidate':ref,'allow_package_install':False,'required_commands':['python3','hyprctl'],
            'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED','next_session_command':None,
            'scope':'Volume.sh, Sounds.sh and optional-notification deadlines in MediaCtrl.sh/Backlight.sh. Retain all controls and preferences. Getters and sound-file resolution only; no volume/mute, playback, reload, profile, package or service change.',
            'description':'Repair reviewed speaker/microphone controls and retained sound feedback; capture literal helper inputs and read-only audio/theme observations.',
            'help_epilog':'Common commands:\n  python3 update.py                  # guarded repair and read-only evidence\n  python3 update.py --plan           # check only\n  python3 update.py --rollback FILE  # restore the printed helper journal'}
    encoded=base64.b64encode(json.dumps({'metadata':metadata(ref),'config':config},sort_keys=True,separators=(',',':')).encode()).decode()
    raw='#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','personal_path_update_runtime.py','refresh_native_probe_runtime.py','lua_controls_update_runtime.py','volume_sounds_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name).decode()+'\n'
    raw+='PERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(volume_sounds_main(PERSONAL))\n'
    raw=raw.encode();output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Existing artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'path':str(output),'bytes':len(raw),'sha256':parent.sha(raw)}


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--source-ref',required=True);cli.add_argument('--output',type=Path,required=True)
    a=cli.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
