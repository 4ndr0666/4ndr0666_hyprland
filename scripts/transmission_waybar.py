"""Lossless edits for the reviewed torrent paths and Waybar module."""
import json
from waybar_idle_migration import Jsonc

MODULE='custom/transmission'
BACKEND='$HOME/.config/4ndr0tools/transmission/manager.py'
DEFINITION={
    'return-type':'json',
    'exec':f'python3 "{BACKEND}" waybar',
    'interval':10,
    'signal':7,
    'format':'{}',
    'tooltip':True,
    'on-click':'"$HOME/.local/bin/torwrap"',
    'on-click-right':'"$HOME/.local/bin/td-toggle"',
    'exec-on-event':True,
}


def transform(name,raw):
    text=raw.decode()
    if name.endswith('UserKeybinds.lua'):
        old='hl.bind(mainMod .. " + F9", hl.dsp.exec_cmd(term .. " -e " .. os.getenv("HOME") .. "/.local/bin/torwrap /dev/null 2>&1"), { description = "Torwrap" })'
        if text.count(old)!=1:
            raise ValueError('Reviewed torrent binding differs')
        new='hl.bind(mainMod .. " + F9", hl.dsp.exec_cmd(term .. " -e " .. string.format("%q", os.getenv("HOME") .. "/.local/bin/torwrap")), { description = "Torwrap" })'
        return text.replace(old,new,1).encode()
    if name.endswith('KeyHints.sh'):
        old='"Torrent Manager" "Torwrap.sh"'
        anchor='\t\t"4ndr0pac")'
        if text.count(old)!=1 or text.count(anchor)!=1:
            raise ValueError('Reviewed torrent menu differs')
        text=text.replace(old,'"Torrent Manager" "torwrap"',1)
        return text.replace(anchor,'\t\t"torwrap")\n\t\t\t"$HOME/.local/bin/torwrap" &\n\t\t\t;;\n'+anchor).encode()
    parsed=Jsonc(text,allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
    if name.endswith('/UserModules'):
        if not isinstance(parsed.root['value'],dict):
            raise ValueError('Expected a Waybar module object')
        if MODULE in parsed.root['value']:
            raise ValueError('Existing Transmission module needs review')
        for node in parsed.nodes:
            if node['path'] and node['path'][-1]=='signal' and node['value']==7:
                raise ValueError('Waybar signal 7 is already allocated')
        at=parsed.root['close']
        comma='' if not parsed.root['value'] or parsed.root['last_comma'] else ','
        text=text[:at]+comma+'\n'+json.dumps(MODULE)+': '+json.dumps(DEFINITION,indent=2)+'\n'+text[at:]
    else:
        arrays=[node for node in parsed.nodes if node['path']==('modules-right',)]
        if len(arrays)!=1 or not isinstance(arrays[0]['value'],list):
            raise ValueError('Expected one right-hand Waybar module list')
        if MODULE in arrays[0]['value']:
            raise ValueError('Transmission module is already present')
        at=arrays[0]['start']+1
        text=text[:at]+'\n    '+json.dumps(MODULE)+','+text[at:]
    Jsonc(text,allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
    return text.encode()
