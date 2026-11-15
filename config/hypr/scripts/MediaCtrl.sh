#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Playerctl; one action, no retry, and notifications never mask its result.
set -Eeuo pipefail
usage() {
    printf '%s\n' "Usage: ${0##*/} [--nxt|--prv|--pause|--stop]" \
        'Common commands: --nxt next track; --prv previous track; --pause play/pause; --stop stop.'
}
case "${1:-}" in
    --nxt) action=next ;;
    --prv) action=previous ;;
    --pause) action=play-pause ;;
    --stop) action=stop ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 1 ;;
esac
for tool in playerctl timeout; do
    command -v "$tool" >/dev/null || { printf 'Media control unavailable: %s is missing.\n' "$tool" >&2; exit 127; }
done
timeout 10 playerctl "$action" || { status=$?; printf '%s\n' 'Playback command failed; no success notification sent.' >&2; exit "$status"; }

# Keep the existing short play/pause settling delay. Do not repeat a command if
# its result or an optional metadata/notification read is uncertain.
[[ $action == play-pause ]] && sleep 0.1
if [[ $action == stop ]]; then
    title=' Playback:'; message=' Stopped'
else
    state=$(timeout 10 playerctl status) || { printf '%s\n' 'Playback command completed; status unavailable.' >&2; exit 0; }
    case "$state" in
        Playing)
            song_title=$(timeout 10 playerctl metadata title) || song_title='Unknown title'
            song_artist=$(timeout 10 playerctl metadata artist) || song_artist='Unknown artist'
            title='Now Playing:'; message="$song_title by $song_artist" ;;
        Paused) title=' Playback:'; message=' Paused' ;;
        *) exit 0 ;;
    esac
fi
if command -v notify-send >/dev/null; then
    music_icon=audio-x-generic-symbolic
    for directory in "$HOME/.config/swaync/icons" "$HOME/.config/mako/icons" "$HOME/.config/hypr/UserScripts/mako/icons"; do
        if [[ -f "$directory/music.png" ]]; then music_icon="$directory/music.png"; break; fi
    done
    notify-send -e -u low -i "$music_icon" -- "$title" "$message" || printf '%s\n' 'Playback command completed; notification unavailable.' >&2
fi
