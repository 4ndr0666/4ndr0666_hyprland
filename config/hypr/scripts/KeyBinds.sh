#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# searchable enabled keybinds using rofi (supports bindd descriptions)

set -o pipefail
# Keep other dialogs and sessions intact.

# define the config files
keybinds_conf="$HOME/.config/hypr/configs/Keybinds.lua"
user_keybinds_conf="$HOME/.config/hypr/UserConfigs/UserKeybinds.lua"
laptop_conf="$HOME/.config/hypr/UserConfigs/Laptops.lua"
rofi_theme="$HOME/.config/rofi/config-keybinds.rasi"
msg='☣️ NOTE ☣️: Clicking with Mouse or Pressing ENTER will have NO function'

# Keep personal overrides last for offline source fallback.
files=("$keybinds_conf")
[[ -f "$laptop_conf" ]] && files+=("$laptop_conf")
files+=("$user_keybinds_conf")

# Parse binds using the python script for speed
# The last argument must be the user config for override logic to work correctly
display_keybinds=$(python3 "$HOME/.config/hypr/scripts/keybinds_parser.py" --runtime "${files[@]}") || exit $?

# use rofi to display the keybinds
printf '%s\n' "$display_keybinds" | rofi -dmenu -i -config "$rofi_theme" -mesg "$msg"

hint_status=$?
case "$hint_status" in 0|1) exit 0 ;; *) exit "$hint_status" ;; esac
