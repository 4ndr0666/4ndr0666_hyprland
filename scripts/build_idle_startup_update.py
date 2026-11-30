#!/usr/bin/env python3
"""Build a file-only startup ownership repair; never activate a daemon or service."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE='e86a5adc51f9892c64d5e5a00c1376410828c1f2'
DROPDOWN_BEFORE = b'    hl.exec_cmd(scriptsDir .. "/Dropterminal.sh kitty &")\n'
DROPDOWN_AFTER = b'    hl.exec_cmd(shell_quote(scriptsDir .. "/Dropterminal.sh") .. " --preload kitty")\n'
FIX='tests/fixtures/personal-paths/idle-origin-desktop/'


def blob(ref,path):return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+path],timeout=15)
def sha(raw):return hashlib.sha256(raw).hexdigest()


def startup(raw):
    before=b'    hl.exec_cmd("hypridle")\n'
    if raw.count(before)!=1:raise ValueError('Reviewed startup must have exactly one direct idle launch')
    quote='shell_quote' if b'local function shell_quote(value)' in raw else 'appearance_quote' if b'local function appearance_quote(value)' in raw else None
    if quote is None:raise ValueError('Startup has no reviewed quote function')
    return raw.replace(before,b'    -- Respect the configured idle owner; do not race a user service.\n    hl.exec_cmd("python3 " .. '+quote.encode()+b'(scriptsDir .. "/IdleSession.py") .. " start")\n')


def canonical_variants(before, after):
    def commands(raw):
        return [line for line in raw.splitlines() if not line.strip().startswith(b'--')]

    idle_only = startup(before)
    if commands(idle_only) == commands(after):
        return [(before, after)]
    if (before.count(DROPDOWN_BEFORE) != 1 or after.count(DROPDOWN_AFTER) != 1
            or commands(idle_only) != commands(after.replace(DROPDOWN_AFTER, DROPDOWN_BEFORE))):
        raise ValueError('Canonical startup has unrelated changes')

    # Each input keeps its own dropdown behavior. In particular, updating a
    # pre-preload file must not activate the dropdown migration by accident.
    return [
        (before, after.replace(DROPDOWN_AFTER, DROPDOWN_BEFORE)),
        (before.replace(DROPDOWN_BEFORE, DROPDOWN_AFTER), after),
    ]


def configuration(ref):
    pins=json.loads(blob(ref,FIX+'receipt-pins.json'));native=blob(ref,FIX+'configs/Startup_Apps.lua')
    if sha(native)!=pins['.config/hypr/configs/Startup_Apps.lua']:raise ValueError('Native startup fixture identity mismatch')
    canonical_before=blob(BASE,'config/hypr/configs/Startup_Apps.lua');canonical_after=blob(ref,'config/hypr/configs/Startup_Apps.lua')
    variants={}
    for before,after in [(native,startup(native)), *canonical_variants(canonical_before, canonical_after)]:
        for raw in [before,after]:variants[sha(raw)]=base64.b64encode(after).decode()
    helper=blob(ref,'config/hypr/scripts/IdleSession.py')
    data=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['.config/hypr/hyprland.lua']],
              files={'.config/hypr/configs/Startup_Apps.lua':variants,'.config/hypr/scripts/IdleSession.py':{'absent':base64.b64encode(helper).decode(),sha(helper):base64.b64encode(helper).decode()}})
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,
                description='Repair only the reviewed idle startup statement and install its owner-check helper; no live daemon/service action.',
                help_epilog='Common commands:\n  python3 update.py                  # file-only repair and private receipt\n  python3 update.py --plan           # check without applying\n  python3 update.py --rollback FILE  # guarded file rollback',
                scope='Startup_Apps.lua idle statement plus IdleSession.py only. No service administration, daemon signal/start, graphical reload, logout, packages, lock or idle policy change. Current duplicates remain until a separately authorized native activation.')
    return dict(metadata=data,config=config)


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    data=configuration(ref)
    raw=b'#!/usr/bin/env python3\n'+blob(ref,'scripts/user_tools_update_runtime.py')+b'\n'+blob(ref,'scripts/idle_startup_update_runtime.py')
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode())
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(main(DATA["config"],lambda c,h:select_idle_startup(DATA["metadata"],c,h)))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another output path')
    output.write_bytes(raw);output.chmod(0o700)
    return dict(candidate=ref,bytes=len(raw),sha256=sha(raw),path=str(output))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source-ref',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build(args.source_ref,args.output),indent=2))
