#!/usr/bin/env python3
"""Build the approved native Waybar idle migration and startup owner fix."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import build_idle_startup_update as parent

ROOT=parent.ROOT


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    data=parent.configuration(ref);metadata=data['metadata'];config=data['config']
    # Semantic baseline for removing only the captured, unsafe custom definition.
    from waybar_idle_migration import Jsonc
    before=parent.blob(parent.BASE,'config/waybar/ModulesCustom')
    metadata['legacy_idle']=Jsonc(before.decode()).root['value']['custom/hypridle']
    path='config/hypr/scripts/Hypridle.sh';before=parent.blob(parent.BASE,path);after=parent.blob(ref,path);encoded=base64.b64encode(after).decode()
    metadata['files']['.config/hypr/scripts/Hypridle.sh']={parent.sha(raw):encoded for raw in [before,after]}
    names=subprocess.check_output(['git','-C',str(ROOT),'ls-tree','-r','--name-only',ref,'--','config/waybar/configs'],text=True,timeout=15).splitlines()
    metadata['waybar_candidates']=['config','config.jsonc','Modules','ModulesCustom','ModulesGroups','ModulesWorkspaces','UserModules']+[name.removeprefix('config/waybar/') for name in names]
    config.update(required_commands=['python3','waybar','hyprlock'],description='Use native Waybar idle inhibition, retain manual locking, and repair the duplicate startup path.',
                  scope='Guarded file-only startup/helper/Waybar migration. No service administration, daemon signals/start, lock, reload, logout or package actions. Current idle daemons remain running; graphical activation and sole-owner acceptance are pending.',
                  help_epilog='Common commands:\n  python3 update.py                  # guarded update, backups, evidence archive\n  python3 update.py --plan           # applicability check without config changes\n  python3 update.py --rollback FILE  # guarded file-only restoration')
    raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','waybar_idle_migration.py','native_idle_update_runtime.py']:
        raw+=parent.blob(ref,'scripts/'+name)+b'\n'
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode())
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(native_idle_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; use a new output path')
    output.write_bytes(raw);output.chmod(0o700)
    return dict(candidate=ref,bytes=len(raw),sha256=parent.sha(raw),path=str(output))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
