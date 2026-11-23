#!/usr/bin/env python3
"""Build the pinned Transmission and Waybar update for the workstation."""
import argparse
import base64
import json
from pathlib import Path

from build_bashmount_update import BIN, MEDIA, KNOWN_BIN_NAMES
from build_key_hints_update import PREPARE
from build_rofibeats_update import blob, render, resolve_ref, sha

BACKEND='.config/4ndr0tools/transmission/'
PINS={
 BIN+'transadd':'2e3add3178ec541064231f64f187ff3288c2a7a0363cc81959d8ea5c6019e528',
 BIN+'td-toggle':'1bba0d0b5fbfe473d7e1ce344ff679a2ded7d69fcb2ffeaf10646b1c11564f32',
 BIN+'torwrap':'91ac7a1f7f2cc3ebb523c588ee2b2c4ee0b704a6a0f0ed785f7db2bc0b514c8b',
 BIN+'peertubetorrent':'e23264e16daad24f52a7dd9e42631bdb12582b9ef76de4c8ce99d3474617ecfa',
}
TRANSFORMS={
 '.config/hypr/UserConfigs/UserKeybinds.lua':dict(before='45db6f43ed13b214540fb2cb76760cc7cc89f7c18a13258f1358cf57d731f379',after='c4ede24a5a8f01ea8785d7ae7b70dd5a8b7afe4e622aa0d59eb3d30b5291d0b6'),
 '.config/hypr/scripts/KeyHints.sh':dict(before='c1b6fcf15f06f4296d235374fdec6a5f9e3da370f459807229bb7d4a8b541f39',after='3915b3f7eafa1a7440c3d24ced994179f76ab98cf98cecef2716e08678c482a2'),
 '.config/waybar/UserModules':dict(before='393bb437063b8793d26c8db5c184b0d19324930acadedcef907065f482ce48a8',after='4335e7d31c86447802edd9c3065ebf61b3f7dfcd6f51e142c497db21991e0174'),
 '.config/waybar/configs/[TOP] 4ndr0bar':dict(before='1f0c99a1c12fbcfe0e576f3589a295e462bee71396f4b53e726e71efd480979a',after='f40f10cf4cdf6e3391a6438541f8a4a903843f0c85c004d5037020793f9621b8'),
}

GRAPH = """
def prepare_transmission(data, home):
    root = home / '.config/waybar'
    active = root / 'config'
    expected = root / 'configs/[TOP] 4ndr0bar'
    if active.resolve(strict=True) != expected:
        raise ValueError('Active Waybar profile differs from the reviewed 4ndr0bar; preserved')
    pending = [active]
    captured = set()
    visited = set()
    while pending:
        candidate = pending.pop()
        captured.add(str(candidate.relative_to(home)))
        path = candidate.resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError('External Waybar include needs review')
        if path in visited:
            continue
        visited.add(path)
        if len(visited) > 64:
            raise ValueError('Waybar include graph exceeds 64 files')
        captured.add(str(path.relative_to(home)))
        raw = repair_source(path)
        parsed = Jsonc(raw.decode(), allow_duplicate_unrelated=True, allow_terminal_root_comma=True)
        for node in parsed.nodes:
            key = node['path']
            if key and key[-1] == 'signal' and node['value'] == 7 and 'custom/transmission' not in key:
                raise ValueError('Signal 7 is already allocated in the active Waybar graph')
            top = len(key) == 1 or len(key) == 2 and isinstance(key[0], int)
            if top and key[-1] == 'include':
                includes = node['value'] if isinstance(node['value'], list) else [node['value']]
                for item in includes:
                    if not isinstance(item, str):
                        raise ValueError('Invalid Waybar include')
                    item = item.replace('$HOME', str(home))
                    if item.startswith('~/'):
                        item = str(home / item[2:])
                    if '$' in item or '*' in item:
                        raise ValueError('Waybar include requires review')
                    include = Path(item)
                    pending.append(include if include.is_absolute() else path.parent / include)
    prepare_local_menus(data, home)
    data['metadata']['protected'] = sorted(set(data['metadata']['protected']) | (captured - data['metadata']['files'].keys()))
"""


def build(ref,output):
    ref=resolve_ref(ref)
    files={}
    for name,pin in {**PINS,BACKEND+'manager.py':'absent',BACKEND+'jsonc.py':'absent'}.items():
        source='config/4ndr0tools/transmission/'+Path(name).name
        body=blob(ref,source)
        encoded=base64.b64encode(body).decode()
        files[name]={pin:encoded,sha(body):encoded}
    files.update({name:{} for name in TRANSFORMS})
    captured=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected=set(captured['paths'])|{BIN+n for n in KNOWN_BIN_NAMES}|{
      '.config/hypr/configs/TouchpadControl.lua','.config/hypr/scripts/KeyHintActions.py','.config/hypr/scripts/RofiBeats.py',
      '.config/4ndr0tools/newsboat/downloads.py',
      *(MEDIA+n for n in ('wl-media','media_ipc.py','migrated-directories')),
      *('.config/4ndr0tools/bashmount/'+n for n in ('launch.py','bashmount','COPYING')),
    }
    meta=dict(candidate=ref,hosts=['theworkpc'],loaders=[captured['loader_sha256']],files=files,
              menu_pins=TRANSFORMS,protected=sorted(protected-files.keys()),executable_paths=sorted(set(PINS)|{'.config/hypr/scripts/KeyHints.sh'}),
              receipt_prefix='transmission-waybar-review-',providers=['python3','transmission-remote','transmission-daemon','stig','waybar','dmenu','kitty'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,
                unchanged_status='ALREADY_REPAIRED',next_session_command='hyprctl reload',
                description='Repair Transmission entry points and integrate the workstation Waybar module.',
                help_epilog='python3 update.py applies the file update. Use --plan or --rollback FILE as needed.',
                scope='Four local launchers, two backend files, F9 and KeyHints, plus the reviewed Waybar module/profile. File-only installation.')
    transforms=blob(ref,'scripts/transmission_waybar.py').replace(b'from waybar_idle_migration import Jsonc\n',b'')
    extra=b'\n'+blob(ref,'scripts/waybar_idle_migration.py')+b'\n'+transforms+b'\ntransform_menu=transform\n'+PREPARE.encode()+GRAPH.encode()
    return render(ref,output,meta,config,extra=extra,main='file_repair_main(DATA, prepare_transmission)')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref',required=True)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    print(json.dumps(build(a.source_ref,a.output),indent=2))
