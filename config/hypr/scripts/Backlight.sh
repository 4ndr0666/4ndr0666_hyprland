#!/usr/bin/env bash
# Shared screen/keyboard brightness implementation; existing entrypoints stay public.
set -Eeuo pipefail

kind=${1:-}; shift || true
action=${1:---get}
case "$kind" in screen|keyboard) ;; *) printf '%s\n' 'Expected screen or keyboard backlight.' >&2; exit 2 ;; esac
case "$action" in
    --help|-h)
        printf '%s\n' "Usage: Brightness$([[ $kind == keyboard ]] && printf Kbd).sh [--get|--inc|--dec]" \
            'Common commands: --get reads the level; --inc raises it; --dec lowers it.' \
            'Screen: 10% steps, bounded to 5–100%. Keyboard: 30% steps.'
        exit 0 ;;
esac
for tool in brightnessctl timeout; do
    command -v "$tool" >/dev/null || { printf 'Backlight unavailable: %s is missing.\n' "$tool" >&2; exit 127; }
done

fail() { printf 'Backlight stopped: %s\n' "$*" >&2; exit 1; }
read_sample() {
    local sample=$1 extra
    [[ -n "$sample" && "$sample" != *$'\n'* ]] || fail 'Expected one backlight device; no device selected.'
    IFS=, read -r device class current percentage maximum extra <<< "$sample"
    [[ -n "$device" && -z "$extra" && "$current" =~ ^[0-9]+$ && "$maximum" =~ ^[0-9]+$ && "$percentage" =~ ^[0-9]+%$ ]] || fail 'Invalid device response.'
    # Bound digit counts before arithmetic; kernel backlight values fit uint32.
    [[ ${#current} -le 10 && ${#maximum} -le 10 && ${#percentage} -le 4 ]] || fail 'Out-of-range device response.'
    level=$((10#${percentage%\%}))
    [[ $level -le 100 && $((10#$maximum)) -gt 0 && $((10#$current)) -le $((10#$maximum)) ]] || fail 'Out-of-range device response.'
    if [[ $kind == screen ]]; then
        [[ $class == backlight ]] || fail 'Provider did not select a screen backlight.'
    else
        [[ $class == leds && $device == *::kbd_backlight ]] || fail 'Provider did not select a keyboard backlight.'
    fi
}
if [[ $kind == screen ]]; then
    sample=$(timeout 10 brightnessctl -c backlight -m) || { status=$?; printf '%s\n' 'Screen backlight unavailable; no change.' >&2; exit "$status"; }
else
    sample=$(timeout 10 brightnessctl -d '*::kbd_backlight' -m) || { status=$?; printf '%s\n' 'Keyboard backlight unavailable; no change.' >&2; exit "$status"; }
fi
read_sample "$sample"
selected=$device
case "$action" in
    --inc|--dec) ;;
    *) # Preserve the legacy default/status behavior and stdout units.
        if [[ $kind == keyboard ]]; then printf '%s%%\n' "$level"; else printf '%s\n' "$level"; fi
        exit 0 ;;
esac
if [[ $kind == screen ]]; then
    delta=10; [[ $action == --dec ]] && delta=-10
    next=$((level+delta)); ((next<5)) && next=5; ((next>100)) && next=100
    value="$next%"
else
    value='+30%'; [[ $action == --dec ]] && value='30%-'
fi
sample=$(timeout 10 brightnessctl -d "$selected" -m set "$value") || { status=$?; printf '%s\n' 'Brightness command failed; no success notification sent.' >&2; exit "$status"; }
read_sample "$sample"
[[ $device == "$selected" ]] || fail 'Provider returned a different device after setting brightness.'

# Report actual provider output, including coarse hardware rounding. Optional
# notification failure must not change a successfully completed hardware action.
if command -v notify-send >/dev/null; then
    bucket=$(((level+19)/20*20)); ((bucket<20)) && bucket=20
    icon=display-brightness-symbolic
    for directory in "$HOME/.config/swaync/icons" "$HOME/.config/mako/icons" "$HOME/.config/hypr/UserScripts/mako/icons"; do
        if [[ -f "$directory/brightness-$bucket.png" ]]; then icon="$directory/brightness-$bucket.png"; break; fi
    done
    title=Screen; [[ $kind == keyboard ]] && title=Keyboard
    hints=(-h string:x-canonical-private-synchronous:brightness_notif -h "int:value:$level")
    [[ $kind == keyboard ]] && hints+=(-h boolean:SWAYNC_BYPASS_DND:true)
    notify-send -e "${hints[@]}" -u low -i "$icon" -- "$title" "Brightness: ${level}%" || printf '%s\n' 'Brightness changed; notification unavailable.' >&2
fi
