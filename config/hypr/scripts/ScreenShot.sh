#!/usr/bin/env bash
# 4ndr0666 — screenshots, clipboard and notification actions.
set -euo pipefail

usage() {
    cat <<'HELP'
Usage: ScreenShot.sh MODE
  --now       Capture the desktop and copy it
  --in5       Capture after a five-second countdown
  --in10      Capture after a ten-second countdown
  --win       Capture the focused window
  --active    Save the focused window, named for its application (no clipboard change)
  --area      Select an area; Esc cancels
  --swappy    Select/copy an area; notification Open edits it in Swappy
  -h, --help  Show this help

Common commands:
  ScreenShot.sh --area
  ScreenShot.sh --active
  ScreenShot.sh --in5

Screenshots are saved in ~/Pictures/screenshots. Swappy mode remains clipboard-only
unless clipboard copying fails, when the capture is saved there for recovery.
HELP
}

if (( $# != 1 )); then usage >&2; exit 2; fi
case "$1" in
    -h|--help) usage; exit 0 ;;
    --now|--in5|--in10|--win|--active|--area|--swappy) mode="$1" ;;
    *) usage >&2; exit 2 ;;
esac

require() {
    command -v "$1" >/dev/null 2>&1 || { printf 'Screenshot: required command missing: %s\n' "$1" >&2; return 127; }
}
require grim
if [[ "$mode" != --active ]]; then require wl-copy; fi
case "$mode" in --win|--active) require hyprctl; require jq ;; --area|--swappy) require slurp ;; esac

scripts="$HOME/.config/hypr/scripts"
icons="$HOME/.config/swaync/icons"
images="$HOME/.config/swaync/images"
dir="$HOME/Pictures/screenshots"
temporary=''
cleanup() { if [[ -n "$temporary" ]]; then rm -f -- "$temporary"; fi; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

sound() {
    if [[ -x "$scripts/Sounds.sh" ]]; then "$scripts/Sounds.sh" "$1" || true; fi
}
notice() {
    if command -v notify-send >/dev/null 2>&1; then
        notify-send -u low -i "$images/note.png" 'Screenshot' "$1" || true
    fi
}
countdown() {
    local seconds="$1"
    while (( seconds > 0 )); do
        if command -v notify-send >/dev/null 2>&1; then
            notify-send -h string:x-canonical-private-synchronous:shot-notify -t 1000 -i "$icons/timer.png" 'Taking shot' "in: $seconds secs" || true
        fi
        sleep 1
        ((seconds-=1)) || true
    done
}

geometry=''
application=''
case "$mode" in
    --in5) countdown 5 ;;
    --in10) countdown 10 ;;
    --win|--active)
        window=$(hyprctl -j activewindow) || { notice 'Cannot read the focused window.'; exit 1; }
        geometry=$(jq -er '
            select((.at|type)=="array" and (.size|type)=="array") |
            select((.at|length)==2 and (.size|length)==2) |
            select(all(.at[]; type=="number" and floor==.) and all(.size[]; type=="number" and floor==. and .>0)) |
            "\(.at[0]),\(.at[1]) \(.size[0])x\(.size[1])"' <<<"$window") || { notice 'No valid focused window to capture.'; exit 1; }
        if [[ "$mode" == --active ]]; then
            application=$(jq -r '(.class // "window") | tostring' <<<"$window")
            application=$(LC_ALL=C printf '%s' "$application" | LC_ALL=C tr -cs 'A-Za-z0-9._-' '_' | cut -c1-80)
        fi
        ;;
    --area|--swappy)
        if ! geometry=$(slurp) || [[ -z "$geometry" ]]; then exit 0; fi
        ;;
esac

mkdir -p -- "$dir"
temporary=$(mktemp "$dir/.screenshot.XXXXXX")
args=()
if [[ -n "$geometry" ]]; then args+=(-g "$geometry"); fi
if ! grim "${args[@]}" "$temporary" || [[ ! -s "$temporary" ]]; then
    notice 'Capture failed; clipboard was preserved.'
    sound --error
    exit 1
fi

# Retain the private temporary hard link until notification actions complete,
# so a user replacement at the published name cannot be mistaken for our image.
destination=''
publish() {
    local stamp token
    stamp=$(LC_ALL=C date '+%d-%b_%H-%M-%S')
    token=${temporary##*.}
    destination="$dir/Screenshot_${stamp}${application:+_${application}}_${token}.png"
    ln -- "$temporary" "$destination" || { printf 'Screenshot: could not publish image; clipboard was preserved.\n' >&2; return 1; }
}
if [[ "$mode" != --swappy ]]; then publish; fi

copy_status=0
if [[ "$mode" == --active ]]; then
    notice "Saved to $destination."
elif ! wl-copy --type image/png <"$temporary"; then
    copy_status=1
    if [[ -z "$destination" ]]; then publish; fi
    notice "Saved to $destination; clipboard copy failed."
    printf 'Screenshot saved; clipboard copy failed: %s\n' "$destination" >&2
else
    notice 'Copied to clipboard.'
fi
sound --screenshot

response=''
if command -v notify-send >/dev/null 2>&1 && command -v timeout >/dev/null 2>&1; then
    caption='Saved'
    if [[ "$mode" == --swappy && -z "$destination" ]]; then caption='Copied; Open to edit in Swappy'; fi
    response=$(timeout 5 notify-send -t 10000 -A action1=Open -A action2=Delete -h string:x-canonical-private-synchronous:shot-notify -i "$icons/picture.png" 'Screenshot' "$caption") || response=''
fi
case "$response" in
    action1)
        if [[ "$mode" == --swappy ]]; then
            require swappy
            swappy -f "$temporary" || { printf 'Screenshot: Swappy failed.\n' >&2; exit 1; }
        elif [[ -f "$destination" && ! -L "$destination" && "$destination" -ef "$temporary" ]]; then
            require xdg-open
            xdg-open "$destination" >/dev/null 2>&1 &
        fi
        ;;
    action2)
        if [[ -n "$destination" && -f "$destination" && ! -L "$destination" && "$destination" -ef "$temporary" ]]; then rm -- "$destination"; fi
        ;;
esac
exit "$copy_status"
