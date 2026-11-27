#!/usr/bin/env python3
"""Build the guarded four-file picker/controller repair; never run desktop actions during apply."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
from build_personal_layout_update import ROOT,blob,sha

FIX='tests/fixtures/personal-paths/wallpaper-picker-desktop-20261117/'
PINS={
 '.config/hypr/UserScripts/WallpaperSelect.sh':'e3ca15687623a8b7b43cfc6317e76b983ebf7ddcfde339263b15ab008d238577',
 '.config/hypr/UserScripts/WallpaperRandom.sh':'1d3e8cced6f18aeba913c829f178108a3cb8c2be9b2616de4d7e9678a3d7be4a',
 '.config/hypr/UserScripts/WallpaperAutoChange.sh':'0f846873b81d4431351a662d29f03779fac21d5f4d63b74f8cae5e85a966eb1c',
 '.config/hypr/UserScripts/WallpaperEffects.sh':'c2d5593680929b552922aa2a3e7129cce0e134086c6e4ffcf028f86d247df879',
}


def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip();files={}
    for name,pin in PINS.items():
        rel=name.removeprefix('.config/hypr/');before=blob(ref,FIX+rel);after=blob(ref,'config/hypr/'+rel)
        if sha(before)!=pin:raise ValueError('Captured picker baseline drift: '+name)
        files[name]={sha(v):base64.b64encode(after).decode() for v in [before,after]}
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'));protected=sorted((set(pins['paths'])|{'.config/hypr/configs/TouchpadControl.lua'})-set(files))
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['loader_sha256']],files=files,executable_paths=sorted(files),protected=protected,receipt_prefix='wallpaper-picker-review-',providers=['magick','ffmpeg','mpvpaper','awww','wallust','rofi','jq','timeout','python3'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command='"$HOME/.config/hypr/UserScripts/WallpaperSelect.sh"',description='Repair exact wallpaper selection and current-session transitions, preserving image/video/random choices.',help_epilog='Common commands:\n  python3 update.py                  # guarded file-only repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration from printed journal',scope='Only UserScripts/WallpaperSelect.sh, WallpaperEffects.sh, WallpaperRandom.sh and WallpaperAutoChange.sh. Exact row/path selection, optional keyed previews, bounded current-session PIDfd transitions and shared guarded controller calls. Preserve all18effects, all-output muted looping video, native rotation transition defaults, personal settings and399other known paths. No picker, image/video, owner/process control, refresh, reload, lock/logout, rotation startup, service or package action during installation.')
    encoded=base64.b64encode(json.dumps(dict(metadata=metadata,config=config),sort_keys=True,separators=(',',':')).encode());raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,path=str(output),bytes=len(raw),sha256=sha(raw))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
