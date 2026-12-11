#!/usr/bin/env bash
# 4ndr0666
#             === ROFI LAUNCHER === #

# Import Current Theme
UserScripts="$HOME/.config/hypr/UserScripts"
RASI="$UserScripts/rofi/4ndr0666.rasi"

# Kill Rofi if already running before execution
if pgrep -x -u "$(id -u)" -- rofi >/dev/null 2>&1; then
    pkill -x -u "$(id -u)" -- rofi >/dev/null 2>&1 || true
fi

# Run
rofi \
    -show drun \
	-theme "${RASI}"
