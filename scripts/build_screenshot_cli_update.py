#!/usr/bin/env python3
"""Build a guarded file-only update for a reviewed screenshot entry point."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE='e7937910456ea0784989a2d0d88afc1970fcc484'
INSTALLED='ed8a4abe9146438819662994af94f4e276d61480'
DESTINATION_RELEASE='d0883bd55ef028aef4053e7dd084e55c5b857fb5'
FIX='tests/fixtures/personal-paths/screenshot-cli-desktop/'
SCRIPT='config/hypr/scripts/ScreenShot.sh'
MENU_SCRIPT='config/hypr/UserScripts/RofiScreenshot.sh'
MENU_BASE='2a1272625fe4886b06c4437661280e4cbcb6b12e'


def blob(ref,name):return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+name],timeout=15)
def sha(raw):return hashlib.sha256(raw).hexdigest()


def build(ref,output,*,menu=False):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    target=MENU_SCRIPT if menu else SCRIPT
    after=blob(ref,target)
    if menu:
        installed=blob(MENU_BASE,target)
        if sha(installed)!='08786a75c5a3f5e32ab9baeb62d8d5ca3249c7760a5fc0191af4079215c8a639':raise ValueError('Reviewed screenshot menu baseline drift')
        known=(installed,after)
    else:
        before=blob(ref,FIX+'ScreenShot.sh')
        if before!=blob(BASE,SCRIPT) or sha(before)!='5bc76ddca395c6602cda22068bb507d9405091a9404d441e225b3c5893a2f955':raise ValueError('Captured screenshot baseline drift')
        known=(before,blob(INSTALLED,SCRIPT),blob(DESTINATION_RELEASE,SCRIPT),after)
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/idle-origin-desktop/receipt-pins.json'))
    variants=dict.fromkeys(map(sha,known),base64.b64encode(after).decode())
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['.config/hypr/hyprland.lua']],files={'.'+SCRIPT:variants},executable=True,receipt_prefix='screenshot-cli-review-',providers=['grim','slurp','hyprctl','jq','wl-copy','notify-send','swappy','xdg-open'],protected=['.config/hypr/UserScripts/4ndr0init.sh','.config/hypr/configs/Startup_Apps.lua','.config/hypr/UserConfigs/Startup_Apps.lua','.config/hypr/UserConfigs/Laptops.lua','.config/hypr/UserConfigs/UserKeybinds.lua','.config/hypr/scripts/Sounds.sh','.config/hypr/UserScripts/RofiScreenshot.sh','.config/hypr/scripts/IdleSession.py','.config/hypr/hypridle.conf','.config/waybar/Modules','.config/waybar/ModulesCustom'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,description='Repair the exact screenshot CLI; collect file identities and provider availability only.',help_epilog='Common commands:\n  python3 update.py                  # guarded file repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded file-only restoration',scope='ScreenShot.sh only. Use HOME/Pictures/screenshots. Preserve all seven modes, active-window save-only behavior, sounds and existing bindings. No screenshot, clipboard, GUI, daemon/service/package action or configuration reload during update.')
    if menu:
        metadata.update(files={'.'+target:variants}, receipt_prefix='rofi-screenshot-review-',
                        providers=['rofi','grim','slurp','hyprctl','jq','wl-copy','notify-send','viewnior'])
        metadata['protected'].remove('.'+MENU_SCRIPT)
        metadata['protected'].append('.'+SCRIPT)
        config.update(description='Align the reviewed Rofi screenshot menu with the desktop screenshot directory and PNG clipboard format.',
                      scope='RofiScreenshot.sh only. Save captures in HOME/Pictures/screenshots and copy as image/png.')
    data=dict(metadata=metadata,config=config);raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    encoded=base64.b64encode(json.dumps(data,sort_keys=True,separators=(',',':')).encode());raw+=b'\nDATA=json.loads(base64.b64decode("'+encoded+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; use a new output path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,bytes=len(raw),sha256=sha(raw),path=str(output))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--menu',action='store_true',help='Target the Rofi screenshot menu');a=p.parse_args();print(json.dumps(build(a.source_ref,a.output,menu=a.menu),indent=2))
