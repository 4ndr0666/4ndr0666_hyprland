#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# source https://wiki.archlinux.org/title/Hyprland#Using_a_script_to_change_wallpaper_every_X_minutes

# This script will randomly go through the files of a directory, setting it
# up as the wallpaper at regular intervals.

set -Eeuo pipefail

wallust_refresh="$HOME/.config/hypr/scripts/RefreshNoWaybar.sh"
wallust_script="$HOME/.config/hypr/scripts/WallustAwww.sh"

focused_monitor=$(hyprctl monitors | awk '/^Monitor/{name=$2} /focused: yes/{print name}')
[[ -n "$focused_monitor" ]] || {
    printf '%s\n' '[ERROR] Unable to determine the focused monitor.' >&2
    exit 1
}

if [[ $# -lt 1 || ! -d "$1" ]]; then
    printf '%s\n' "Usage: $0 <dir containing images>" >&2
    exit 1
fi

# This controls (in seconds) when to switch to the next image.
INTERVAL=1800

# Preserve the native rotation transition defaults, allowing explicit user overrides.
export AWWW_TRANSITION_FPS="${AWWW_TRANSITION_FPS:-60}"
export AWWW_TRANSITION_TYPE="${AWWW_TRANSITION_TYPE:-simple}"

while true; do
    mapfile -d '' wallpapers < <(find "$1" -type f -print0 | shuf -z)
    ((${#wallpapers[@]})) || {
        printf '%s\n' '[ERROR] No wallpaper files found.' >&2
        exit 1
    }

    for img in "${wallpapers[@]}"; do
        timeout --kill-after=1s 5s awww query >/dev/null
        [[ -x "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" ]] || { printf "%s\n" "Wallpaper session controller is unavailable." >&2; exit 1; }
        # A version marker makes mixed-version install/rollback safe: never run an old picker as a controller.
        if grep -Fq "WALLPAPER_PREPARE_IMAGE_V1" "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh"; then
            "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" --prepare-image
        fi
        awww img -o "$focused_monitor" "$img"
        # Generate and validate Wallust outputs once, from the exact image path.
        "$wallust_script" "$img"
        # Refresh only consumers not reloaded by WallustAwww.sh.
        "$wallust_refresh"
        sleep "$INTERVAL"
    done
done
