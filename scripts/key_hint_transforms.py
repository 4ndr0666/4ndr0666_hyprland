"""Literal reviewed transforms; retain each native menu's actual data and layout."""
import re

HEADER = '''# Keep other dialogs and sessions intact; only this invocation owns its UI.
hint_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../scripts" && pwd)"
hint_backend="$hint_scripts/KeyHintActions.py"
hint_context=''
if [[ -r "$hint_backend" ]] && grep -Fq 'KEY_HINT_ACTIONS_V1' "$hint_backend"; then
    hint_context=$(python3 "$hint_backend" --capture) || hint_context=''
fi
hint_action() {
    [[ -n "$hint_context" ]] || { printf 'Key hints: original graphical context unavailable\\n' >&2; return 1; }
    printf '%s' "$hint_context" | python3 "$hint_backend" "$1"
}
hint_notify() {
    command -v notify-send >/dev/null || return 0
    timeout --kill-after=1 5 notify-send "$@" || :
}
'''
VALIDATE = '''
hint_status=$?
case "$hint_status" in 0) ;; 1|252) exit 0 ;; *) printf 'Key hints: dialog failed (%s)\\n' "$hint_status" >&2; exit "$hint_status" ;; esac
[[ -n "$yad_output" ]] || exit 0
selection=$yad_output
[[ "$selection" != *$'\\n'* && "$selection" != *$'\\r'* ]] || { printf 'Key hints: invalid multiline selection\\n' >&2; exit 1; }
valid_selection=false
for ((hint_row=0; hint_row<${#KEYBINDS[@]}; hint_row+=3)); do
    expected_row="${KEYBINDS[hint_row]}|${KEYBINDS[hint_row+1]}|${KEYBINDS[hint_row+2]}"
    if [[ "$selection" == "$expected_row" || "$selection" == "$expected_row|" ]]; then valid_selection=true; break; fi
done
"$valid_selection" || { printf 'Key hints: unrecognized selection; no action taken\\n' >&2; exit 1; }
[[ -n "${KEYBINDS[hint_row+1]}" ]] || exit 0
'''


def remove_global_signals(raw):
    text=raw.decode()
    text,n=re.subn(r'# (?:Check if rofi or yad is running and kill them if they are|Process Termination: Clears the operational grid)\nif pidof rofi\s*>\s*/dev/null; then\n\s*pkill rofi\nfi\n\nif pidof yad\s*>\s*/dev/null; then\n\s*pkill yad\nfi\n', '# Dialogs from other invocations and sessions are left intact.\n', text)
    if n!=1:raise ValueError('Unreviewed key-hint process block')
    return text.encode()


def transform_menu(name, raw):
    if name.endswith('KeyBinds.sh'):
        return searchable(raw)
    if name.endswith('Fkeyhints.sh'):
        return reference(raw)
    return menu(raw, personal='/UserScripts/' in name)


def reference(raw):
    text=remove_global_signals(raw).decode().rstrip()
    if text.endswith('\\'):text=text[:-1]
    return (text+'\nhint_status=$?\ncase "$hint_status" in 0|1|252) exit 0 ;; *) exit "$hint_status" ;; esac\n').encode()


def searchable(raw):
    text=raw.decode();start=text.index('# kill yad to not interfere with this binds\n');end=text.index('# define the config files\n',start)
    text=text[:start]+'set -o pipefail\n# Keep other dialogs and sessions intact.\n\n'+text[end:]
    text+='\nhint_status=$?\ncase "$hint_status" in 0|1) exit 0 ;; *) exit "$hint_status" ;; esac\n'
    return text.encode()


def menu(raw, personal=False):
    text=remove_global_signals(raw).decode()
    text=text.replace('declare -a KEYBINDS=(',HEADER+'\ndeclare -a KEYBINDS=(',1)
    anchor='"${KEYBINDS[@]}")'
    if text.count(anchor)!=1:raise ValueError('Unreviewed hint dialog')
    text=text.replace(anchor,anchor+VALIDATE,1)
    old='clean_cmd=$(echo "$selected_raw_cmd" | tr -d \'()\' | xargs)'
    if text.count(old)!=1:raise ValueError('Unreviewed hint target parser')
    text=text.replace(old,'clean_cmd=${selected_raw_cmd//[()]/}\n\tread -r clean_cmd <<< "$clean_cmd"',1)
    text=re.sub(r'(?m)^(\s*)notify-send\b', r'\1hint_notify', text)
    text=text.replace('echo -n "$selected_key" | wl-copy','printf \'%s\' "$selected_key" | timeout --kill-after=1 5 wl-copy || exit $?')
    text=text.replace('hyprlock &','"$hint_scripts/LockScreen.sh" &')
    text=text.replace('wlogout -b 5 -c 0 -r 0 -m 400 &','"$hint_scripts/Wlogout.sh" &')
    text=text.replace("hyprctl dispatch 'hl.dsp.exit()'",'hint_action "hyprctl exit"')
    text=text.replace('" SHIFT N" "Notifications" "(SwayNC)"','"Menu" "Notifications" "(SwayNC)"')
    if personal:
        text=text.replace('" SHIFT N" "Notifications Panel" "(makoctl)"','"Menu" "Notifications Panel" "(swaync-client)"')
        text=text.replace('"makoctl")\n\t\t\tmakoctl mode -t dnd &','"swaync-client")\n\t\t\tswaync-client -t -sw &')
        text=text.replace('xdg-open "https://" &','''desktop=$(xdg-settings get default-web-browser) || exit $?
\t\t\t[[ "$desktop" =~ ^[a-zA-Z0-9_.@-]+\\.desktop$ ]] || { printf 'Key hints: no valid default browser desktop entry\\n' >&2; exit 1; }
\t\t\tgtk-launch "$desktop" &''')
        actions=['killactive','fullscreen','fake fullscreen','togglefloating','workspaceopt allfloat','setprop active opaque toggle','cyclenext','layoutmsg removemaster','layoutmsg addmaster','pseudo','layoutmsg swapwithmaster','splitratio 0.3']
        for action in actions:
            command='fullscreen 1' if action=='fake fullscreen' else action
            before='sleep 0.1 && hyprctl dispatch '+command+' &'
            if text.count(before)!=1:raise ValueError('Unreviewed legacy hint action: '+action)
            text=text.replace(before,'hint_action "'+action+'"')
        text=text.replace('hyprctl dispatch exit 0','hint_action "hyprctl exit"')
        target='\t\t*.sh | *.py)\n\t\t\tkitty -e "$clean_cmd" &'
        replacement='''\t\t"Kool_Quick_Settings.sh")
\t\t\t"$hint_scripts/4ndr0666_Quick_Settings.sh" &
\t\t\t;;
\t\t"ChangeLayout.sh")
\t\t\thint_action toggle_layout
\t\t\t;;
\t\t"KeyboardLayout.sh")
\t\t\t"$hint_scripts/KeyboardLayout.sh" switch &
\t\t\t;;
\t\t"Tak0-Per-Window-Switch.sh")
\t\t\t"$hint_scripts/Tak0-Per-Window-Switch.sh" toggle &
\t\t\t;;
\t\t"Dropterminal.sh")
\t\t\t"$hint_scripts/Dropterminal.sh" kitty &
\t\t\t;;
\t\t*.sh | *.py)
\t\t\tif [[ -x "$hint_scripts/$clean_cmd" ]]; then
\t\t\t\t"$hint_scripts/$clean_cmd" &
\t\t\telif [[ -x "$HOME/.config/hypr/UserScripts/$clean_cmd" ]]; then
\t\t\t\t"$HOME/.config/hypr/UserScripts/$clean_cmd" &
\t\t\telse
\t\t\t\tkitty -e "$clean_cmd" &
\t\t\tfi'''
        if text.count(target)!=1:raise ValueError('Unreviewed personal hint fallback')
        text=text.replace(target,replacement)
        text=text.replace('bash $HOME/.local/bin/dmenuhandler &','bash "$HOME/.local/bin/dmenuhandler" &').replace('bash $HOME/.local/bin/dmenurecord &','bash "$HOME/.local/bin/dmenurecord" &').replace('bash 4ndr0service &','kitty -e 4ndr0service &').replace('kitty -e $HOME/.local/bin/torwrap /dev/null 2>&1 &','kitty -e "$HOME/.local/bin/torwrap" >/dev/null 2>&1 &').replace('yazi --cwd-file $HOME/.cache/yazi/cwd_file &','yazi --cwd-file "$HOME/.cache/yazi/cwd_file" &')
    return text.encode()
