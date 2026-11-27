#!/usr/bin/env python3
"""Translate only the captured personal layout/cycling callbacks to native Lua."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
FIX='tests/fixtures/personal-paths/full-desktop-20261116/'
TARGET='.config/hypr/UserConfigs/UserKeybinds.lua'
BEFORE='2ac69bb0d71dd4b004e15324fd228a1c551d08a3642654e8d4e29855ac8c5080'


def sha(raw):return hashlib.sha256(raw).hexdigest()
def blob(ref,name):return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+name],timeout=15)


def translate(raw):
    changes=[
        (b'hl.dispatch(hl.dsp.exec_cmd("hyprctl dispatch layoutmsg " .. (direction == "next" and "cyclenext" or "cycleprev")))',b'hl.dispatch(hl.dsp.layout(direction == "next" and "cyclenext" or "cycleprev"))'),
        (b'hl.dispatch(hl.dsp.exec_cmd("hyprctl dispatch " .. (direction == "next" and "cyclenext" or "cycleprev")))',b'hl.dispatch(hl.dsp.window.cycle_next({ next = (direction == "next") }))'),
        (b'hl.dsp.exec_cmd("hyprctl dispatch layoutmsg removemaster")',b'hl.dsp.layout("removemaster")'),
        (b'hl.dispatch(hl.dsp.exec_cmd("hyprctl dispatch layoutmsg mfact +0.3"))',b'hl.dispatch(hl.dsp.layout("mfact +0.3"))'),
        (b'hl.dispatch(hl.dsp.exec_cmd("hyprctl dispatch splitratio +0.3"))',b'hl.dispatch(hl.dsp.layout("splitratio +0.3"))'),
        (b'-- Dynamically routes the shell command based on layout to bypass Lua API strict validation.',b'-- Dispatch directly through the native Lua API for the active layout.'),
        (b'-- Preserve the established layout-ratio control utilizing safe shell fallback.',b'-- Preserve the established layout-ratio step through native layout messages.'),
        (b'hl.bind(mainMod .. " + J", function() cycle_window("next") end,',b'-- User bindings replace the defaults so one keypress runs one action.\nhl.unbind(mainMod .. " + J")\nhl.unbind(mainMod .. " + K")\nhl.bind(mainMod .. " + J", function() cycle_window("next") end,'),
    ]
    for before,after in changes:
        if raw.count(before)!=1:raise ValueError('Reviewed personal callback changed: '+before.decode())
        raw=raw.replace(before,after)
    return raw


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    before=blob(ref,FIX+'UserKeybinds.lua')
    if sha(before)!=BEFORE:raise ValueError('Native personal binding baseline drift')
    after=translate(before);pins=json.loads(blob(ref,FIX+'receipt-pins.json'))
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['loader_sha256']],files={TARGET:{sha(v):base64.b64encode(after).decode() for v in [before,after]}},protected=sorted(set(pins['paths'])-{TARGET}),receipt_prefix='personal-layout-review-',providers=['hyprctl'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command='hyprctl reload',description='Repair the exact personal cycling and layout callbacks; preserve every other binding.',help_epilog='Common commands:\n  python3 update.py                  # guarded file-only repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration using printed journal',scope='UserConfigs/UserKeybinds.lua only: five dispatcher translations, explicit replacement of the two duplicate J/K defaults and explanatory comments. Preserve key chords, personal launchers, direction semantics, layout ratio steps, every other captured file and all nested copies. No window/input/layout action, reload, lock/logout, service/package action during installation.')
    encoded=base64.b64encode(json.dumps(dict(metadata=metadata,config=config),sort_keys=True,separators=(',',':')).encode());raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,path=str(output),bytes=len(raw),sha256=sha(raw))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);args=p.parse_args();print(json.dumps(build(args.source_ref,args.output),indent=2))
