#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/home"
mkdir -p "$tmp/bin" "$HOME/.config/hypr/wallpaper_effects" "$HOME/.config/waybar/wallust" "$HOME/.config/rofi/wallust"
printf image > "$HOME/.config/hypr/wallpaper_effects/.wallpaper_current"
for color in {0..15}; do
    printf '@define-color color%s #123456;\n' "$color"
done > "$HOME/.config/waybar/wallust/colors-waybar.css"
for color in {0..15}; do
    printf 'color%s: #123456;\n' "$color"
done > "$HOME/.config/rofi/wallust/colors-rofi.rasi"
printf '#!/bin/sh\nexit 0\n' > "$tmp/bin/wallust"
printf '#!/bin/sh\nexit 0\n' > "$tmp/bin/waybar-msg"
chmod +x "$tmp/bin/"*
export PATH="$tmp/bin:$PATH"
bash "$ROOT/config/hypr/scripts/WallustAwww.sh" "$HOME/.config/hypr/wallpaper_effects/.wallpaper_current"
[[ $(cat "$HOME/.config/hypr/wallpaper_effects/.wallpaper_current") == image ]]
printf replacement > "$tmp/other"
bash "$ROOT/config/hypr/scripts/WallustAwww.sh" "$tmp/other"
[[ $(cat "$HOME/.config/hypr/wallpaper_effects/.wallpaper_current") == replacement ]]
