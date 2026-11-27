#!/usr/bin/env bash
# Thann's browser-extension bridge, distinct from the interactive MPV player.
set -euo pipefail
if provider=$(command -v play-with-mpv); then
    exec "$provider" "$@"
fi
message='Play with MPV is missing. Install play-with-mpv-git from the AUR, then press Super+F5. The package provides play-with-mpv, not /usr/local/bin/play-with-mpv.py.'
printf '%s\n' "$message" >&2
if command -v notify-send >/dev/null 2>&1; then
    notify-send 'Play with MPV' "$message" || true
fi
exit 127
