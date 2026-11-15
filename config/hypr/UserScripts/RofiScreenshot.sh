#!/usr/bin/env bash
# Author: 4ndr0666

# === // RofiScreenshot.sh // === #

## Directories
DIR="${XDG_CONFIG_HOME:-$HOME/.config}"
RASI_COLORS="$DIR/rofi/wallust/colors-rofi.rasi"
RASI_THEME="$DIR/rofi/screenshot.rasi"

## Get Colors
# Uses 'normal-background' for base and 'selected-normal-background' for accent
background="$(grep -E '^\s*normal-background:' "$RASI_COLORS" | cut -d':' -f2 | tr -d ' ;')"
accent="$(grep -E '^\s*selected-normal-background:' "$RASI_COLORS" | cut -d':' -f2 | tr -d ' ;')"

## Theme Elements
prompt='Screenshot'
pictures="$(xdg-user-dir PICTURES 2>/dev/null || true)"
pictures="${pictures:-$HOME/Pictures}"
mesg="Directory :: $pictures/Screenshots"

## Options
layout=$(grep 'USE_ICON' "$RASI_THEME" | cut -d'=' -f2)
if [[ "$layout" == 'NO' ]]; then
	option_1=' Capture Desktop'
	option_2=' Capture Area'
	option_3=' Capture Window'
	option_4=' Capture in 5s'
	option_5=' Capture in 10s'
	option_6=' Cancel'
else
	option_1=''
	option_2=''
	option_3=''
	option_4=''
	option_5=''
	option_6=''
fi

## Rofi CMD
rofi_cmd() {
    rofi -dmenu \
        -p "$prompt" \
        -mesg "$mesg" \
        -markup-rows \
        -theme "$RASI_THEME"
}

## Pass variables to rofi dmenu
run_rofi() {
    echo -e "$option_1\n$option_2\n$option_3\n$option_4\n$option_5\n$option_6" | rofi_cmd
}

## Screenshot Geometry & File
time=$(date +%Y-%m-%d-%H-%M-%S)
dir="$pictures/Screenshots"
geometry=""
if command -v hyprctl >/dev/null 2>&1 && command -v jq >/dev/null 2>&1; then
    geometry="$(hyprctl monitors -j 2>/dev/null | jq -r '.[0] | select(.width != null and .height != null) | "\(.width)x\(.height)"' 2>/dev/null || true)"
fi
file="Screenshot_${time}${geometry:+_${geometry}}.png"

## Notify and View
iDIR="${XDG_CONFIG_HOME:-$HOME/.config}/swaync/icons"
notify_shot() {
    command -v notify-send >/dev/null 2>&1 || return 0
    notify-send -h string:x-canonical-private-synchronous:sys-notify-shot -u low -i "$iDIR/picture.png" "$1"
}

# Publish a complete capture without overwriting an existing screenshot.  Cancel
# and capture failures never touch the clipboard or announce a successful shot.
capture() {
    local temporary destination clipboard_ok=0
    mkdir -p -- "$dir" || return 1
    temporary=$(mktemp "$dir/.screenshot.XXXXXX") || return 1
    if ! grim "$@" "$temporary" || [[ ! -s "$temporary" ]]; then
        rm -f -- "$temporary"
        notify_shot 'Screenshot failed.'
        return 1
    fi
    destination="$dir/$file"
    if ! ln -- "$temporary" "$destination"; then
        destination="${temporary}.png"
        ln -- "$temporary" "$destination" || { rm -f -- "$temporary"; return 1; }
    fi
    rm -f -- "$temporary"
    if wl-copy < "$destination"; then
        clipboard_ok=1
        notify_shot 'Copied to clipboard.'
    else
        notify_shot "Screenshot saved; clipboard copy failed: $destination"
    fi
    if command -v viewnior >/dev/null 2>&1; then viewnior "$destination"; fi
    if [[ -e "$destination" ]]; then
        notify_shot 'Screenshot Saved.'
    else
        notify_shot 'Screenshot Deleted.'
    fi
    ((clipboard_ok))
}

# countdown
countdown () {
	for sec in $(seq "$1" -1 1); do
		notify-send -h string:x-canonical-private-synchronous:sys-notify-count -t 1000 -i "$iDIR"/timer.png "Taking shot in : $sec"
		sleep 1
	done
}

# take shots
shotnow () { sleep 0.5; capture; }
shot5 () { countdown 5; sleep 1; capture; }
shot10 () { countdown 10; sleep 1; capture; }

shotwin () {
    local window geometry
    window=$(hyprctl activewindow) || return 1
    w_pos=$(printf '%s\n' "$window" | awk '/^[[:space:]]*at:/{gsub(/ /,"",$2);print $2;exit}')
    w_size=$(printf '%s\n' "$window" | awk '/^[[:space:]]*size:/{gsub(/,/,"x",$2);print $2;exit}')
    geometry="$w_pos $w_size"
    [[ "$geometry" =~ ^-?[0-9]+,-?[0-9]+\ [1-9][0-9]*x[1-9][0-9]*$ ]] || { notify_shot 'No captureable active window.'; return 1; }
    sleep 0.3
    capture -g "$geometry"
}

shotarea () {
    local area
    area=$(slurp -b "${background:1}CC" -c "${accent:1}ff" -s "${accent:1}0D" -w 2) || return 0
    [[ -n "$area" ]] || return 0
    sleep 0.3
    capture -g "$area"
}

## Execute Command
run_cmd() {
	if [[ "$1" == '--opt1' ]]; then
		shotnow
	elif [[ "$1" == '--opt2' ]]; then
		shotarea
	elif [[ "$1" == '--opt3' ]]; then
		shotwin
	elif [[ "$1" == '--opt4' ]]; then
		shot5
	elif [[ "$1" == '--opt5' ]]; then
		shot10
	fi
}

## Actions
chosen="$(run_rofi)" || exit 0
case ${chosen} in
    "$option_1")
		run_cmd --opt1
        ;;
    "$option_2")
		run_cmd --opt2
        ;;
    "$option_3")
		run_cmd --opt3
        ;;
    "$option_4")
		run_cmd --opt4
        ;;
    "$option_5")
		run_cmd --opt5
        ;;
    "$option_6")
        run_cmd --opt6
        ;;
esac
