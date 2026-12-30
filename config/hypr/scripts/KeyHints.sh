#!/usr/bin/env bash

# GDK BACKEND. Force wayland for Hyprland compatibility
BACKEND=wayland

# Dialogs from other invocations and sessions are left intact.

# ==============================================================================
# DATA PAYLOAD: Array implementation guarantees syntax integrity and prevents
# line-continuation (\) breaking during copy/paste operations.
# ==============================================================================
# Keep other dialogs and sessions intact; only this invocation owns its UI.
hint_scripts="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../scripts" && pwd)"
hint_backend="$hint_scripts/KeyHintActions.py"
hint_context=''
if [[ -r "$hint_backend" ]] && grep -Fq 'KEY_HINT_ACTIONS_V1' "$hint_backend"; then
    hint_context=$(python3 "$hint_backend" --capture) || hint_context=''
fi
hint_action() {
    [[ -n "$hint_context" ]] || { printf 'Key hints: original graphical context unavailable\n' >&2; return 1; }
    printf '%s' "$hint_context" | python3 "$hint_backend" "$1"
}
hint_notify() {
    command -v notify-send >/dev/null || return 0
    timeout --kill-after=1 5 notify-send "$@" || :
}

declare -a KEYBINDS=(
	" SHIFT K" "Search Keybinds" "(Rofi)"
	"Menu" "Notifications" "(SwayNC)"
	" A" "Desktop Overview" "(Quickshell)"
	" SHIFT A" "Hyprland Animations" "(Rofi)"
	" CTRL R" "Rofi Themes" "(Rofi)"
	" CTRL Shift R" "Rofi Themes v2" "(Rofi)"
	" T" "Global theme switcher" "(Rofi)"
	" W" "Choose wallpaper" "(Wallpaper Menu)"
	" SHIFT W" "Choose wallpaper effects" "(Imagemagick + Awww)"
	"CTRL ALT W" "Random wallpaper" "(Awww)"
	" SHIFT E" "Hyprland Settings Menu" ""
	"" "" ""
	"<span weight='bold'>                        ===⦑     💀Ψ•-⦑  GENERAL  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" B" "Launch Browser" "(Brave-Beta)"
	" D" "Application Launcher" "(Rofi-wayland)"
	" F" "Open File Manager" "(Thunar)"
	" N" "Network Manager" "(RofiNetwork.sh)"
	" S" "Yandex Web Search" "(Rofi)"
	" E" "Text Editor" "(Nvim)"
	" F1" "Clipboard Manager" "(ClipManager.sh)"
	" P" "Color Picker" "(colorpicker)"
	" SHIFT M" "Online Music" "(RofiBeats.sh)"
	" ALT C" "Calculator" "(RofiCalc.sh)"
	" ALT E" "Emoticons" "(Emojis)"
	" SHIFT N" "Night Light" "(Hyprsunset.sh)"
	" ALT_L SHIFT_L" "Keyboard Switch" "(KeyboardLayout.sh)"
	" X" "Power-menu" "(wlogout)"
	"CTRL ALT L" "Screen Lock" "(Hyprlock)"
	"CTRL ALT Del" "Kill Hyprland" "(Immediate Exit)"
	"" "" ""
	"<span weight='bold'>                         ===⦑     💀Ψ•-⦑  WAYBAR  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" CTRL ALT B" "Waybar Toggle" "(On/Off)"
	" CTRL B" "Waybar Styles" "(Menu)"
	" ALT B" "Waybar Layouts" "(Menu)"
	" ALT R" "Waybar Refresh" "(Restart)"
	"" "" ""
	"<span weight='bold'>                      ===⦑     💀Ψ•-⦑  TERMINALS  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" ENTER" "Terminal" "(Kitty)"
	" ALT ENTER" "Terminal" "(St)"
	" CTRL ENTER" "Terminal" "(Alacritty)"
	" SHIFT ENTER" "DropDown Terminal" "(Kitty)"
	"" "" ""
	"<span weight='bold'>                    ===⦑     💀Ψ•-⦑  SCREENSHOTS  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" PRINT" "screenshot" "(grim)"
	" SHIFT PRINT" "screenshot region" "(grim + slurp)"
	" SHIFT S" "Screenshot Menu" "(RofiScreenshot.sh)"
	" CTRL PRINT" "screenshot timer 5 secs " "(grim)"
	" CTRL SHIFT PRINT" "screenshot timer 10 secs " "(grim)"
	"ALT PRINT" "Screenshot active window" "active window only"
	"" "" ""
	"<span weight='bold'>                        ===⦑     💀Ψ•-⦑  WINDOWS  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" CTRL S" "Window Switcher" ""
	"ALT TAB" "Cycle Next Window" "(cyclenext)"
	"ALT TAB" "Active To Top" ""
	" Q" "Close Window" ""
	" SHIFT Q" "Kill Window" ""
	" SHIFT F" "Fullscreen" ""
	" CTRL F" "Fake Fullscreen Pane 1" ""
	" SPACE" "Float Current Window" ""
	" ALT SPACE" "Float All Windows" ""
	" ALT MOUSE_WHEEL" "Desktop Zoom" ""
	" ALT O" "Adjust Window Blur" ""
	" CTRL O" "Make Active Window Opaque" ""
	"" "" ""
	"<span weight='bold'>                        ===⦑     💀Ψ•-⦑  LAYOUTS  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" ALT L" "Change Window Layout" "(Master/Dwindle)"
	" SHIFT I" "Remove Master Window" "-"
	" I" "Add Master (master)" "(layoutmsg addmaster)"
	" CTRL ENTER" "Swap Master Window" ""
	" SHIFT I" "Toggle Split" "Dwindle"
	" I" "Toggle Pseudo (dwindle)" "(pseudo)"
	" M" "Set Split Ratio" "All Layouts"
	"" "" ""
	"<span weight='bold'>                ===⦑     💀Ψ•-⦑  CUSTOM KEYBINDS  ⦒-•Ψ💀      ⦒===</span>" "" ""
	" F2" "File Manager" "LF"
	" F3" "Text Editor" "Micro"
	" SHIFT F3" "Text Editor" "Neovim"
	" F5" "Media Player" "Play With MPV"
	" F6" "Media Editor" "Vidcut"
	" F7" "Downloader" "Jdownloader"
	" SHIFT F7" "Downloader" "Dmenuhandler"
	" F8" "Service Manager" "4ndr0service"
	" SHIFT F8" "Package Manager" "4ndr0pac"
	" F9" "Torrent Manager" "torwrap"
	" SHIFT F9" "Google Dorks" "Dorkmaster.py"
	" F10" "Media Player" "MPV"
	" SHIFT F10" "Media Manager" "wofi_media.sh"
	" F12" "Screenrecorder" "Dmenurecord"
	"" "" ""
)

# ==============================================================================
# UI INITIALIZATION & EXECUTION
# ==============================================================================
# Launch yad, expand geometry to absolute fullscreen via --fullscreen
yad_output=$(GDK_BACKEND=$BACKEND yad \
	--fullscreen \
	--borders=15 \
	--title="4NDR0666OS Core Directives" \
	--window-icon="system-run" \
	--no-buttons \
	--list \
	--search-column=2 \
	--separator='|' \
	--column="<span foreground='#e06c75' weight='bold'>Keybind</span>" \
	--column="<span foreground='#61afef' weight='bold'>Operation</span>" \
	--column="<span foreground='#98c379' weight='bold'>Target / Tool</span>" \
	--timeout-indicator=bottom \
	"${KEYBINDS[@]}")
hint_status=$?
case "$hint_status" in 0) ;; 1|252) exit 0 ;; *) printf 'Key hints: dialog failed (%s)\n' "$hint_status" >&2; exit "$hint_status" ;; esac
[[ -n "$yad_output" ]] || exit 0
selection=$yad_output
[[ "$selection" != *$'\n'* && "$selection" != *$'\r'* ]] || { printf 'Key hints: invalid multiline selection\n' >&2; exit 1; }
valid_selection=false
for ((hint_row=0; hint_row<${#KEYBINDS[@]}; hint_row+=3)); do
    expected_row="${KEYBINDS[hint_row]}|${KEYBINDS[hint_row+1]}|${KEYBINDS[hint_row+2]}"
    if [[ "$selection" == "$expected_row" || "$selection" == "$expected_row|" ]]; then valid_selection=true; break; fi
done
"$valid_selection" || { printf 'Key hints: unrecognized selection; no action taken\n' >&2; exit 1; }
[[ -n "${KEYBINDS[hint_row+1]}" ]] || exit 0


# ==============================================================================
# ACTIVE EXECUTION ROUTER (C2 LINK)
# ==============================================================================
# Intercepts the pipe and executes target binaries/scripts
if [ -n "$yad_output" ]; then
	# Parse the exact node selected by the operator.
	# The sed command strips HTML Pango markup from headers if accidentally clicked.
	selected_key=$(echo "$yad_output" | awk -F'|' '{print $1}' | sed 's/<[^>]*>//g')
	selected_op=$(echo "$yad_output" | awk -F'|' '{print $2}')
	selected_raw_cmd=$(echo "$yad_output" | awk -F'|' '{print $3}')

	# Strip parentheses and excess whitespace from the target column to create a clean execution string
	clean_cmd=${selected_raw_cmd//[()]/}
	read -r clean_cmd <<< "$clean_cmd"

	# Nullify empty selections or aesthetic spacer rows
	if [[ -n "$selected_key" && ! "$selected_key" =~ "---" && "$selected_key" != " " ]]; then

		# Log the operation initiation
		hint_notify -u normal -a "4NDR0666OS" "Execution Sequence" "Target: $clean_cmd\nInitiated via: $selected_key"

		# Execution Switch: Map the sanitized command string to actual system operations
		case "$clean_cmd" in
		"cyclenext" | "layoutmsg addmaster" | "pseudo")
			hint_action "$clean_cmd"
			;;
		"Rofi" | "Rofi-wayland")
			rofi -show drun &
			;;
		"SwayNC" | "Mako")
			swaync-client -t -sw &
			;;
		"Quickshell")
			"$HOME/.config/hypr/scripts/OverviewToggle.sh" &
			;;
		"Wallpaper Menu")
			"$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" &
			;;
		"colorpicker" | "Colorpicker.sh")
			"$HOME/.config/hypr/UserScripts/colorpicker" &
			;;
		"Hyprsunset.sh" | "Hypersunset.sh")
			"$HOME/.config/hypr/scripts/Hyprsunset.sh" toggle &
			;;
		"Kitty")
			kitty &
			;;
		"St")
			st &
			;;
		"Alacritty")
			alacritty &
			;;
		"Brave-Beta")
			brave-browser-beta &
			;;
		"Thunar")
			thunar &
			;;
		"Nvim" | "Neovim")
			kitty -e nvim &
			;;
		"Micro")
			kitty -e micro &
			;;
		"LF")
			kitty -e lf &
			;;
		"Yazi")
			kitty -e yazi &
			;;
		"grim")
			grim ~/Pictures/Screenshots/$(date +'%Y-%m-%d+%H:%M:%S').png &
			;;
		"grim + slurp")
			grim -g "$(slurp)" ~/Pictures/Screenshots/$(date +'%Y-%m-%d+%H:%M:%S').png &
			;;
		"wlogout")
			"$hint_scripts/Wlogout.sh" &
			;;
		"Hyprlock")
			"$hint_scripts/LockScreen.sh" &
			;;
		"Immediate Exit")
			hint_action "hyprctl exit"
			;;
		"Play With MPV")
			"$HOME/.config/hypr/scripts/PlayWithMPV.sh" &
			;;
		"MPV Network Profile")
			kitty -e mpv --player-operation-mode=pseudo-gui &
			;;
		"Vidcut")
			"$HOME/.local/bin/vidcut" &
			;;
		"Jdownloader")
			jdownloader &
			;;
		"torwrap")
			"$HOME/.local/bin/torwrap" &
			;;
		"4ndr0pac")
			kitty -e "$HOME/.local/bin/4ndr0pac" &
			;;
		"MPV")
			mpv --player-operation-mode=pseudo-gui &
			;;
		"wofi_media.sh")
			"$HOME/.local/bin/wofi_media.sh" &
			;;
		*.sh | *.py)
			if [[ -x "$HOME/.config/hypr/scripts/$clean_cmd" ]]; then
				"$HOME/.config/hypr/scripts/$clean_cmd" &
			elif [[ -x "$HOME/.config/hypr/UserScripts/$clean_cmd" ]]; then
				"$HOME/.config/hypr/UserScripts/$clean_cmd" &
			elif [[ -x "$HOME/.local/bin/$clean_cmd" ]]; then
				kitty -e "$HOME/.local/bin/$clean_cmd" &
			else
				kitty -e "$clean_cmd" &
			fi
			;;
		"")
			# Handle layout/WM actions that have no explicit tool listed by copying keybind
			printf '%s' "$selected_key" | timeout --kill-after=1 5 wl-copy || exit $?
			hint_notify -u low -a "4NDR0666OS" "Clipboard Injected" "Keybind $selected_key copied (No direct exec mapped)."
			;;
		*)
			# Fallback for complex unmapped targets - Inject to clipboard
			printf '%s' "$selected_key" | timeout --kill-after=1 5 wl-copy || exit $?
			hint_notify -u low -a "4NDR0666OS" "Clipboard Injected" "Target '$clean_cmd' lacks direct launch mapping."
			;;
		esac
	fi
fi
