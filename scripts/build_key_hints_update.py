#!/usr/bin/env python3
"""Build exact native menu variants without replacing personal data with the generic shim."""
import argparse,base64,json,subprocess
from pathlib import Path
from build_personal_layout_update import ROOT,blob,sha
from key_hint_transforms import transform_menu as transform

FIX='tests/fixtures/personal-paths/key-hints-desktop-20261117/'
PINS={
 '.config/hypr/UserScripts/Fkeyhints.sh':'fd06e2f91c82eab84e2b9d229449dbe002225af7097d64c2f818596cf30dd5ae',
 '.config/hypr/UserScripts/KeyHints.sh':'320de1a7c4eedb5c9bf799666d4f5bca9e125f1bb845edff7ccb9365dc9bf32a',
 '.config/hypr/scripts/KeyHints.sh':'b41f57c2db8163560aa5debc858b4d5b7b01386a8e24adfa2f40172e57727722',
 '.config/hypr/scripts/KeyBinds.sh':'b7a019c9885ea3efb4d96dc629c9cdd0e3069a9f0a773e570c55f97bdb446b6b',
}
MODULE='.config/hypr/scripts/KeyHintActions.py'

PREPARE = '''
def prepare_local_menus(data, home):
    # Menus remain on the receiver. Both input and output have review pins.
    for name, pins in data['metadata']['menu_pins'].items():
        path = home / name
        parents(home, path)
        raw = repair_source(path)
        actual = digest(raw)
        if actual == pins['before']:
            raw = transform_menu(name, raw)
        elif actual != pins['after']:
            raise ValueError('Unreviewed personal destination preserved: ' + str(path))
        if digest(raw) != pins['after']:
            raise ValueError('Transformed menu differs from reviewed output: ' + name)
        encoded = base64.b64encode(raw).decode()
        data['metadata']['files'][name] = {pins['before']: encoded, pins['after']: encoded}
'''

def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=15).strip()
    files, menu_pins = {}, {}
    # Bind the transformation code to the requested Git ref, not a dirty builder import.
    transforms = blob(ref,'scripts/key_hint_transforms.py')
    scope = {}
    exec(compile(transforms,'key_hint_transforms.py','exec'),scope)
    for name,pin in PINS.items():
        rel=name.removeprefix('.config/hypr/');before=blob(ref,FIX+rel)
        if sha(before)!=pin:raise ValueError('Native key-hint baseline changed: '+name)
        after = scope['transform_menu'](name, before)
        menu_pins[name] = {'before': pin, 'after': sha(after)}
        files[name] = {}
    after=blob(ref,'config/hypr/scripts/KeyHintActions.py');files[MODULE]={'absent':base64.b64encode(after).decode(),sha(after):base64.b64encode(after).decode()}
    pins=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    metadata=dict(candidate=ref,hosts=['theworkpc'],loaders=[pins['loader_sha256']],files=files,menu_pins=menu_pins,executable_paths=sorted(PINS),protected=sorted((set(pins['paths'])|{'.config/hypr/configs/TouchpadControl.lua'})-set(files)),receipt_prefix='key-hints-review-',providers=['python3','hyprctl','yad','rofi','swaync-client','gtk-launch','xdg-settings','timeout','wl-copy'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,description='Repair personal key-hint menus and fixed Lua actions; preserve actual menu variants.',help_epilog='Common commands:\n  python3 update.py                  # guarded file-only repair and private receipt\n  python3 update.py --plan           # applicability only\n  python3 update.py --rollback FILE  # guarded restoration from printed journal',scope='Four original key-hint scripts and one new KeyHintActions.py backend only. Preserve actual personal menu variants, accepted shortcuts and399otherknownpaths. Notification entry opens SwayNC as requested; Shift+N remains night light. Installation performs no menu, eval, input/window/clipboard, lock/logout, reload, process, service or package action.')
    data=base64.b64encode(json.dumps(dict(metadata=metadata,config=config),sort_keys=True,separators=(',',':')).encode());raw=b'#!/usr/bin/env python3\n'
    for name in ['user_tools_update_runtime.py','idle_startup_update_runtime.py','file_repair_update_runtime.py']:raw+=blob(ref,'scripts/'+name)+b'\n'
    raw += b'\n' + transforms + PREPARE.encode()
    raw+=b'\nDATA=json.loads(base64.b64decode("'+data+b'"))\nif __name__=="__main__":\n    raise SystemExit(file_repair_main(DATA, prepare_local_menus))\n'
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=ref,path=str(output),bytes=len(raw),sha256=sha(raw))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
