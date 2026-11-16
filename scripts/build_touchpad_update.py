#!/usr/bin/env python3
"""Build the coupled Lua profile/manual touchpad helper repair, with no input actions."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
from build_personal_layout_update import ROOT,blob,sha

FIX='tests/fixtures/personal-paths/touchpad-desktop-20261116/'
PINS={
 '.config/hypr/scripts/TouchPad.sh':'cecd6c58f080defa084af9852c78b20446d6e4b0678cafd090ea1d88facecba6',
 '.config/hypr/UserConfigs/Laptops.lua':'9f67cf02079883a2b7ae37e1801b0ad5c814ad964b376549456c782a1c260e8a',
}


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    files={}
    for name,pin in PINS.items():
        relative=name.removeprefix('.config/hypr/');before=blob(ref,FIX+relative)
        if sha(before)!=pin:raise ValueError('Captured touchpad baseline drift: '+name)
        after=blob(ref,'config/hypr/'+relative)
        files[name]={sha(v):base64.b64encode(after).decode() for v in [before,after]}
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['loader_sha256']],files=files,executable_paths=['.config/hypr/scripts/TouchPad.sh'],protected=sorted(set(pins['paths'])-set(files)),receipt_prefix='touchpad-review-',providers=['hyprctl','python3'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command='hyprctl reload',description='Repair the exact touchpad helper and its Lua controller together; preserve the configured device and other hotkeys.',help_epilog='Common commands:\n  python3 update.py                  # guarded two-file repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration using printed journal',scope='Only scripts/TouchPad.sh and UserConfigs/Laptops.lua. Preserve the empty/configured device field, every existing hotkey and all400other captured files. No device query/control, helper execution, reload, lock/logout, service or package action during installation. The controller remains inactive without an explicit/configured pointer.')
    data=base64.b64encode(json.dumps(dict(metadata=metadata,config=config),sort_keys=True,separators=(',',':')).encode());raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    raw+=b'\nDATA=json.loads(base64.b64decode("'+data+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,path=str(output),bytes=len(raw),sha256=sha(raw))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();print(json.dumps(build(args.source_ref,args.output),indent=2))
