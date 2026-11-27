#!/usr/bin/env bash
# Speaker/microphone controls. Existing bindings and getter formats are retained.
set -Eeuo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
icons="$HOME/.config/swaync/icons"
action=${1:---get}
if [[ $action == --help || $action == -h ]]; then
    printf '%s\n' 'Usage: Volume.sh [ACTION]' \
        'Common commands: --inc / --dec (5%); --inc-precise / --dec-precise (1%); --toggle.' \
        'Microphone: --mic-inc / --mic-dec (5%); --toggle-mic.' \
        'Read only: --get, --get-mic, --get-icon, --get-mic-icon.' \
        'A volume step first unmutes a muted device without applying the step.'
    exit 0
fi
scope=(); label=Volume
case "$action" in --get-mic|--get-mic-icon|--mic-inc|--mic-dec|--toggle-mic) scope=(--default-source); label=Microphone ;; esac
for tool in pamixer timeout; do
    command -v "$tool" >/dev/null || { printf 'Volume control unavailable: %s is missing.\n' "$tool" >&2; exit 127; }
done
read_mute() {
    muted=$(timeout 10 pamixer "${scope[@]}" --get-mute) || { status=$?; printf '%s\n' 'Cannot read mute state; no success claimed.' >&2; return "$status"; }
    [[ $muted == true || $muted == false ]] || { printf '%s\n' 'Invalid mute response.' >&2; return 1; }
}
read_level() {
    level=$(timeout 10 pamixer "${scope[@]}" --get-volume) || { status=$?; printf '%s\n' 'Cannot read volume level.' >&2; return "$status"; }
    [[ $level =~ ^[0-9]+$ && ${#level} -le 10 ]] || { printf '%s\n' 'Invalid volume response.' >&2; return 1; }
    level=$((10#$level))
    ((level<=2147483647)) || { printf '%s\n' 'Out-of-range volume response.' >&2; return 1; }
}
pick_icon() {
    if [[ $label == Microphone ]]; then
        image=microphone.png; icon=audio-input-microphone-symbolic
        if [[ $muted == true || $level == 0 ]]; then image=microphone-mute.png; icon=microphone-sensitivity-muted-symbolic; fi
    else
        if [[ $muted == true ]]; then image=volume-mute.png; icon=audio-volume-muted-symbolic
        elif ((level<=30)); then image=volume-low.png; icon=audio-volume-low-symbolic
        elif ((level<=60)); then image=volume-mid.png; icon=audio-volume-medium-symbolic
        else image=volume-high.png; icon=audio-volume-high-symbolic; fi
    fi
    [[ ! -f "$icons/$image" ]] || icon="$icons/$image"
}
get_volume() {
    read_mute || return
    if [[ $muted == true ]]; then printf '%s\n' Muted; return; fi
    read_level || return
    if ((level==0)); then printf '%s\n' Muted; else printf '%s %%\n' "$level"; fi
}
get_icon() {
    read_mute || return
    level=0; if [[ $muted == false ]]; then read_level || return; fi
    pick_icon; printf '%s\n' "$icon"
}
release_lock() {
    if [[ -n ${volume_lock_fd:-} ]]; then exec {volume_lock_fd}<&-; unset volume_lock_fd; fi
}
lock_volume() {
    command -v flock >/dev/null || { printf '%s\n' 'Volume control unavailable: flock is missing.' >&2; return 127; }
    local directory="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/hypr-volume" mode links
    umask 077; mkdir -p -m 700 -- "$directory"
    [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || { printf '%s\n' 'Untrusted volume lock directory.' >&2; return 1; }
    mode=$(stat -c %a -- "$directory")
    (((8#$mode & 022)==0)) || { printf '%s\n' 'Writable volume lock directory refused.' >&2; return 1; }
    local path="$directory/control.lock"
    (set -C; : > "$path") 2>/dev/null || true
    [[ -f "$path" && ! -L "$path" && -O "$path" ]] || { printf '%s\n' 'Untrusted volume lock file.' >&2; return 1; }
    links=$(stat -c %h -- "$path"); mode=$(stat -c %a -- "$path")
    [[ $links == 1 ]] && (((8#$mode & 022)==0)) || { printf '%s\n' 'Linked or writable volume lock refused.' >&2; return 1; }
    exec {volume_lock_fd}< "$path"
    [[ $(stat -c '%d:%i' -- "$path") == $(stat -Lc '%d:%i' -- "/proc/$$/fd/$volume_lock_fd") ]] || { release_lock; printf '%s\n' 'Volume lock changed; action refused.' >&2; return 1; }
    flock -x -w 2 "$volume_lock_fd" || { release_lock; printf '%s\n' 'Another volume operation is busy.' >&2; return 1; }
}
finish_change() {
    if ! read_mute || ! read_level; then
        release_lock; printf '%s\n' 'Volume command completed; readback unavailable.' >&2; return 3
    fi
    release_lock; pick_icon
    local title=" $label Level:" message=" ${level}%"
    [[ $muted == false && $level != 0 ]] || message=' Muted'
    if command -v notify-send >/dev/null; then
        timeout 5 notify-send -e -h "int:value:$level" -h string:x-canonical-private-synchronous:volume_notif \
            -h boolean:SWAYNC_BYPASS_DND:true -u low -i "$icon" -- "$title" "$message" || printf '%s\n' 'Volume changed; notification unavailable.' >&2
    fi
    if [[ $feedback == true && $label == Volume && $muted == false && $level != 0 ]]; then
        local sound_helper="$script_dir/Sounds.sh"
        # Retain the old canonical helper path for a standalone/symlink launcher.
        [[ -f $sound_helper ]] || sound_helper="$HOME/.config/hypr/scripts/Sounds.sh"
        if [[ -f $sound_helper && -x $sound_helper ]]; then
            timeout 20 "$sound_helper" --volume || printf '%s\n' 'Volume changed; optional feedback sound unavailable.' >&2
        else printf '%s\n' 'Volume changed; optional sound helper unavailable.' >&2; fi
    fi
}
change_volume() {
    local direction=$1 step=$2 status
    lock_volume || return
    read_mute || { status=$?; release_lock; return "$status"; }
    local -a command
    feedback=false
    if [[ $muted == true ]]; then command=(-u)
    else
        command=("$direction" "$step")
        # pamixer otherwise clamps even a decrease from an already boosted
        # level to100. Decreasing must retain its requested relative step.
        [[ $direction != -d ]] || command+=(--allow-boost)
        if [[ $label == Volume ]]; then
            feedback=true
            [[ $direction != -i ]] || command+=(--allow-boost --set-limit 150)
        fi
    fi
    if timeout 10 pamixer "${scope[@]}" "${command[@]}"; then finish_change
    else status=$?; release_lock; printf '%s\n' 'Volume command failed; no success feedback sent.' >&2; return "$status"; fi
}
toggle_mute() {
    local status
    lock_volume || return
    read_mute || { status=$?; release_lock; return "$status"; }
    local flag=-m; [[ $muted != true ]] || flag=-u
    feedback=false
    if timeout 10 pamixer "${scope[@]}" "$flag"; then finish_change
    else status=$?; release_lock; printf '%s\n' 'Mute command failed; no success feedback sent.' >&2; return "$status"; fi
}
case "$action" in
    --get|--get-mic) get_volume ;;
    --get-icon|--get-mic-icon) get_icon ;;
    --inc|--mic-inc) change_volume -i 5 ;;
    --inc-precise) change_volume -i 1 ;;
    --dec|--mic-dec) change_volume -d 5 ;;
    --dec-precise) change_volume -d 1 ;;
    --toggle|--toggle-mic) toggle_mute ;;
    *) get_volume ;;
esac
