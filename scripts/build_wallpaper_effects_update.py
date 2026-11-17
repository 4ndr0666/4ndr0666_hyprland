#!/usr/bin/env python3
"""Build a guarded wallpaper-effects/palette repair; never run desktop actions during apply."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
from build_personal_layout_update import ROOT,blob,sha

FIX='tests/fixtures/personal-paths/wallpaper-effects-desktop-20261117/'
PINS={
 '.config/hypr/UserScripts/WallpaperEffects.sh':'aef4540cdff3c4cd6ae469a69e479683adbda26a6d7ce7d3265d6d69a6c6a700',
 '.config/hypr/scripts/WallustAwww.sh':'a98088a7910a5b285e483a2df76d07fa43cc3b5583a5834ae5a4361e70c4ef0a',
}


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip();files={}
    for name,pin in PINS.items():
        rel=name.removeprefix('.config/hypr/');before=blob(ref,FIX+rel);after=blob(ref,'config/hypr/'+rel)
        if sha(before)!=pin:raise ValueError('Captured wallpaper baseline drift: '+name)
        files[name]={sha(v):base64.b64encode(after).decode() for v in [before,after]}
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'));protected=sorted((set(pins['paths'])|{'.config/hypr/configs/TouchpadControl.lua'})-set(files))
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['loader_sha256']],files=files,executable_paths=sorted(files),protected=protected,receipt_prefix='wallpaper-effects-review-',providers=['magick','awww','wallust','rofi','jq','timeout'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command='No reload needed. Test Super+Shift+W with one effect, then No Effects.',description='Repair wallpaper effects through the validated palette provider, preserving the saved original and all existing effect choices.',help_epilog='Common commands:\n  python3 update.py                  # guarded file-only repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration from printed journal',scope='Only UserScripts/WallpaperEffects.sh and scripts/WallustAwww.sh. Preserve all18choices, focused-output selection, original image, keybindings, personal settings and401other known paths including the new touchpad controller. No wallpaper/effect/palette generation, refresh, reload, lock/logout, service, process control or package action during installation.')
    encoded=base64.b64encode(json.dumps(dict(metadata=metadata,config=config),sort_keys=True,separators=(',',':')).encode());raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,path=str(output),bytes=len(raw),sha256=sha(raw))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
