#!/usr/bin/env python3
"""Build a file-only repair for the exact reviewed desktop initializer."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE='32d9f8992d32f2b61ce8b4f0c215ed124b23da5e'
FIX='tests/fixtures/personal-paths/startup-owner-desktop/'


def blob(ref,name):return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+name],timeout=15)
def sha(raw):return hashlib.sha256(raw).hexdigest()


def configuration(ref):
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/idle-origin-desktop/receipt-pins.json'))
    native=blob(ref,FIX+'4ndr0init.sh');prior=blob(ref,FIX+'canonical-before.sh');current=blob(ref,'config/hypr/UserScripts/4ndr0init.sh')
    if sha(native)!='4720b7baa7140a606fa0e3ca7262c7d76afec5002afbfded408d1d003cd078f3' or prior!=blob(BASE,'config/hypr/UserScripts/4ndr0init.sh'):raise ValueError('Reviewed initializer baseline changed')
    files={'.config/hypr/UserScripts/4ndr0init.sh':{sha(raw):base64.b64encode(current).decode() for raw in [native,prior,current]}}
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['.config/hypr/hyprland.lua']],files=files)
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,
                description='Repair the exact reviewed initializer; collect read-only ownership diagnostics. No live startup or restart.',
                help_epilog='Common commands:\n  python3 update.py                  # guarded file repair and read-only receipt\n  python3 update.py --plan           # check without applying\n  python3 update.py --rollback FILE  # guarded file-only restoration',
                scope='4ndr0init.sh only; preserve startup/Lua, personal applications, idle/lock, network and bar policies. Read-only --check after installation. No daemon/service administration, environment import, graphical reload, packages or live default initializer execution.')
    return dict(metadata=metadata,config=config)


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip();data=configuration(ref)
    raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','graphical_owner_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode())
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(graphical_owner_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; use a new output path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,bytes=len(raw),sha256=sha(raw),path=str(output))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
