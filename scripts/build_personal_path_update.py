#!/usr/bin/env python3
"""Build exact-input repairs for the supplied personal Hyprland tree."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE='f940b379e9a1bb5ac6358f6d8c9369a5de073cae'
FIX='tests/fixtures/personal-paths/'

def blob(ref,name):return subprocess.check_output(['git','-C',str(ROOT),'show',ref+':'+name],timeout=30)
def sha(raw):return hashlib.sha256(raw).hexdigest()

def replace_once(raw,before,after):
    if raw.count(before)!=1:raise ValueError('reviewed personal literal no longer matches')
    return raw.replace(before,after)

def current_startup(raw):
    raw=replace_once(raw,b'    hl.exec_cmd("awww-daemon --format xrgb")\n',b'')
    return replace_once(raw,b'hl.exec_cmd("nm-tray")',b'''hl.exec_cmd("sh -c 'if command -v nm-tray >/dev/null 2>&1; then exec nm-tray; fi'")''')

def current_user_bindings(raw):
    # Literal captured input only. Do not replace the rest of the user's module.
    raw=replace_once(raw,b'-- Fkeyhints',b'''local function shell_quote(value)
    return "'" .. value:gsub("'", "'\\\\''") .. "'"
end

-- Fkeyhints''')
    raw=replace_once(raw,b'hl.dsp.exec_cmd("bash 4ndr0pac")',b'hl.dsp.exec_cmd(term .. " -e " .. shell_quote(lbin .. "/4ndr0pac"))')
    raw=replace_once(raw,b'hl.dsp.exec_cmd("bash " .. os.getenv("HOME") .. "/.local/bin/mpvplay")',b'hl.dsp.exec_cmd("mpv --player-operation-mode=pseudo-gui")')
    return replace_once(raw,b'hl.dsp.exec_cmd("bash " .. os.getenv("HOME") .. "/.local/bin/wl-media >/dev/null 2>&1")',b'hl.dsp.exec_cmd(shell_quote(lbin .. "/wofi_media.sh"))')

def current_personal_hints(raw):
    pairs=[
        (b'"File Manager" "(yazi)"',b'"File Manager" "(lf)"'),
        (b'"OOM Killer" "(trigger_oom.sh)"',b'"Package Manager" "(4ndr0pac)"'),
        (b'\t\t"yazi")',b'\t\t"lf")\n\t\t\tkitty -e lf &\n\t\t\t;;\n\t\t"yazi")'),
        (b'\t\t"trigger_oom.sh")',b'\t\t"4ndr0pac")\n\t\t\tkitty -e "$HOME/.local/bin/4ndr0pac" &\n\t\t\t;;\n\t\t"trigger_oom.sh")'),
        (b'nohup mpv --profile=playdir &',b'mpv --player-operation-mode=pseudo-gui &'),
        (b'bash /home/andro/.local/bin/wofi_media.sh >/dev/null 2>&1 &',b'"$HOME/.local/bin/wofi_media.sh" >/dev/null 2>&1 &'),
        (b'/sbin/vidcut &',b'"$HOME/.local/bin/vidcut" &')]
    for before,after in pairs:raw=replace_once(raw,before,after)
    return raw

def current_system_hints(raw):
    pairs=[
        (b'"File Manager" "Yazi"',b'"File Manager" "LF"'),
        (b'"Kill Hanging" "Trigger_oom.sh"',b'"Package Manager" "4ndr0pac"'),
        (b'"Media Player" "MPV Network Profile"',b'"Media Player" "MPV"'),
        (b'"Media Manager" "Wofi_media.sh"',b'"Media Manager" "wofi_media.sh"'),
        (b'\t\t"Yazi")',b'\t\t"LF")\n\t\t\tkitty -e lf &\n\t\t\t;;\n\t\t"Yazi")'),
        (b'\t\t*.sh | *.py)',b'''\t\t"4ndr0pac")
\t\t\tkitty -e "$HOME/.local/bin/4ndr0pac" &
\t\t\t;;
\t\t"MPV")
\t\t\tmpv --player-operation-mode=pseudo-gui &
\t\t\t;;
\t\t"wofi_media.sh")
\t\t\t"$HOME/.local/bin/wofi_media.sh" &
\t\t\t;;
\t\t*.sh | *.py)'''),
        (b'\t\t\tvidcut &',b'\t\t\t"$HOME/.local/bin/vidcut" &')]
    for before,after in pairs:raw=replace_once(raw,before,after)
    return raw

def metadata(ref):
    files={}
    def add(name,candidates,optional=False):
        variants={}
        for before,after in candidates:
            keys=['absent'] if before is None else [sha(before)]
            keys.append(sha(after))
            for key in keys:
                value=base64.b64encode(after).decode()
                if key in variants and variants[key]!=value:raise ValueError('ambiguous personal variant:'+name)
                variants[key]=value
        files['.config/hypr/'+name]={'variants':variants,'optional':optional}
    for name in ['UserScripts/kitty4ndr0666','UserScripts/asroot','UserScripts/rofi_askpass','UserScripts/RofiSearch.sh']:
        after=blob(ref,'config/hypr/'+name)
        candidates=[(blob(ref,FIX+name),after)]
        candidates.append((blob(BASE,'config/hypr/'+name),after))
        add(name,candidates)
    actual='UserScripts/alacritty4ndr0666';after=blob(ref,'config/hypr/'+actual)
    add(actual,[(None,after),(blob(BASE,'config/hypr/'+actual),after)])
    name='configs/Startup_Apps.lua';before=blob(ref,FIX+name)
    duplicate=b'    hl.exec_cmd("awww-daemon --format xrgb")\n'
    if before.count(duplicate)!=1:raise ValueError('unexpected personal startup owner')
    current=blob(ref,FIX+'current-desktop/'+name)
    add(name,[(before,before.replace(duplicate,b'')),(current,current_startup(current)),(blob(BASE,'config/hypr/'+name),blob(ref,'config/hypr/'+name))])
    files['.config/hypr/'+name]['defer_unreviewed']=True
    name='UserScripts/gtkthemes';before=blob(ref,FIX+name);after=blob(ref,'config/hypr/'+name)
    if b"CURSOR='Bibata-Modern_Ice'" not in before:raise ValueError('personal cursor variant no longer matches')
    # All known inputs converge on the maintained helper. Its older corrected
    # cursor hash is also the BASE input and must not map to two payloads.
    add(name,[(before,after),(blob(BASE,'config/hypr/'+name),after)],optional=True)
    for name,transform in [('UserConfigs/UserKeybinds.lua',current_user_bindings),('UserScripts/KeyHints.sh',current_personal_hints),('scripts/KeyHints.sh',current_system_hints)]:
        before=blob(ref,FIX+'current-desktop/'+name)
        add(name,[(before,transform(before)),(blob(BASE,'config/hypr/'+name),blob(ref,'config/hypr/'+name))],optional=True)
    # hyprcat is a separate user-owned provider directory. Its references are
    # intentionally retained; absence from this capture is not a missing target.
    loaders={sha(blob(ref,n)) for n in ['config/hypr/hyprland.lua','tests/fixtures/workspace-pinning/desktop-hyprland.lua','tests/fixtures/workspace-pinning/desktop-current-hyprland.lua']}
    capture=json.loads(blob(ref,FIX+'capture-manifest.json'))
    source_paths=json.loads(blob(ref,FIX+'current-desktop/unresolved-source-paths.json'))
    for name in source_paths:
        path=Path(name)
        if not isinstance(name,str) or path.is_absolute() or '..' in path.parts or path.as_posix()!=name:
            raise ValueError('invalid source capture path')
    source_paths=sorted(set(source_paths)|{'hyprland.lua','configs/Startup_Apps.lua','UserConfigs/Startup_Apps.lua','UserScripts/4ndr0init.sh'})
    owner_hashes={sha(blob(BASE,'config/hypr/UserScripts/4ndr0init.sh')),sha(blob(ref,'config/hypr/UserScripts/4ndr0init.sh')),capture['files']['UserScripts/4ndr0init.sh']}
    return {'candidate':ref,'hosts':['theworkpc','gup-pi4'],'loaders':sorted(loaders),'files':files,'startup_owner_hashes':sorted(owner_hashes),'capture_files':sorted(capture['files']),'source_capture_files':source_paths,
            'external_commands':['kitty','alacritty','rofi','yad','sudo','mpv','lf','vidcut','4ndr0pac','4ndr0service','jdownloader','st','awww','awww-daemon','nm-applet','nm-tray','wofi_media.sh','wl-media','wl-record','play-with-mpv','play-with-mpv.py','mpvplay'],
            'external_files':['$HOME/.config/kitty/kitty.conf','$HOME/.config/alacritty/alacritty.toml','$HOME/.config/hyprcat/scripts/gtkthemes','$HOME/.config/hyprcat/scripts/notifications','$HOME/.config/hyprcat/scripts/statusbar','$HOME/.config/hyprcat/alacritty/colors.toml','$HOME/.config/hyprcat/alacritty/fonts.toml','$HOME/.local/bin/vidcut','$HOME/.local/bin/dmenuhandler','$HOME/.local/bin/torwrap','$HOME/.local/bin/mpvplay','$HOME/.local/bin/wofi_media.sh','$HOME/.local/bin/wl-record','/usr/local/bin/play-with-mpv.py','/usr/local/bin/st','/usr/bin/mem-police','/home/git/clone/4ndr0666/scr/media/dorkmaster/dorkmaster.py']}

def build(ref,output):
    ref=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True,timeout=30).strip();data=metadata(ref)
    config={'candidate':ref,'description':'Repair reviewed personal Hyprland paths and launchers, preserving user settings and recording read-only provider evidence. No packages, applications or graphical reload are invoked.',
            'allow_package_install':False,'required_commands':[],'require_prompt_toolkit':False,'unchanged_status':'ALREADY_REPAIRED',
            'next_session_command':'hyprctl reload && hyprctl configerrors',
            'scope':'Reviewed helper/startup files and selected LF/MPV/media/4ndr0pac bindings/hints; other personal settings, geometry and workspace policy retained.',
            'help_epilog':'Common commands:\n  python3 update.py                  # repair and collect provider evidence\n  python3 update.py --plan           # inspect without active-file changes\n  python3 update.py --rollback FILE  # printed guarded recovery command'}
    encoded=base64.b64encode(json.dumps({'metadata':data,'config':config},sort_keys=True,separators=(',',':')).encode()).decode()
    raw=('#!/usr/bin/env python3\n'+blob(ref,'scripts/user_tools_update_runtime.py').decode()+'\n'+blob(ref,'scripts/personal_path_update_runtime.py').decode()+'\nPERSONAL=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":\n    raise SystemExit(personal_main(PERSONAL["metadata"],PERSONAL["config"]))\n').encode()
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('existing output differs; select a new artifact filename')
    if not output.exists():output.write_bytes(raw);output.chmod(0o700)
    return {'candidate':ref,'sha256':sha(raw),'bytes':len(raw),'path':str(output),'metadata':data}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
