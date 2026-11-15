#!/usr/bin/env bash
set -Eeuo pipefail

# SPDX-FileCopyrightText: 2025-present Ahum Maitra theahummaitra@gmail.com
#
# SPDX-License-Identifier: GPL-3.0-or-later

# Repository url : https://github.com/TheAhumMaitra/cautious-waddle

rofi_tmp=''
cleanup() {
  if [[ -n "$rofi_tmp" ]]; then
    rm -f -- "$rofi_tmp"
  fi
}
trap cleanup EXIT

have_notify() {
  command -v notify-send >/dev/null 2>&1
}

# Enumeration failure is not user cancellation.
if themes="$(wallust theme list)"; then
  :
else
  rc=$?
  printf 'Unable to list Wallust themes (exit %s).\n' "$rc" >&2
  exit "$rc"
fi
prompt_status=0
choice=''
choices="$(printf '%s\n' "$themes" | sed -e '1d' -e 's/^- //')"
if choice="$(rofi -dmenu -i -p 'Select Global Theme' <<<"$choices")"; then
  :
else
  prompt_status=$?
fi

case "$prompt_status" in
  0) ;;
  1) exit 0 ;;
  *) printf 'Theme selection failed with status %d.\n' "$prompt_status" >&2; exit "$prompt_status" ;;
esac

[[ -n "$choice" ]] || exit 0

# Prepare the output directory before Wallust opens any configured target.
mkdir -p -- "$HOME/.config/ghostty"
if ! wallust theme -- "$choice"; then
  if have_notify; then
    notify-send -u critical -a ThemeChanger -h string:x-dunst-stack-tag:themechanger "Failed to apply theme" "$choice" || printf 'Theme failure notification could not be delivered.\n' >&2
  fi
  printf 'Failed to apply theme: %s\n' "$choice" >&2
  exit 1
fi

# Wallust writes these targets synchronously; treat missing or empty outputs as an incomplete transaction.
mkdir -p "$HOME/.config/ghostty"
targets=(
  "$HOME/.config/waybar/wallust/colors-waybar.css"
  "$HOME/.config/rofi/wallust/colors-rofi.rasi"
  "$HOME/.config/kitty/kitty-themes/01-Wallust.conf"
  "$HOME/.config/hypr/wallust/wallust-hyprland.conf"
  "$HOME/.config/ghostty/wallust.conf"
)

for target in "${targets[@]}"; do
  [[ -s "$target" ]] || {
    printf 'Theme transaction incomplete; missing or empty target: %s\n' "$target" >&2
    exit 1
  }
done

# Normalize Ghostty palette syntax in case upstream templates or older targets used ':'.
ghostty_conf="$HOME/.config/ghostty/wallust.conf"
sed -i -E 's/^(\s*palette\s*=\s*)([0-9]{1,2}):/\1\2=/' "$ghostty_conf"

# Normalize Rofi selection colors to use the palette accent (color12, falling back to color13).
rofi_colors="$HOME/.config/rofi/wallust/colors-rofi.rasi"
accent_hex=''
accent_hex="$(sed -n 's/^\s*color12:\s*\(#[0-9A-Fa-f]\{6\}\).*/\1/p' "$rofi_colors" | head -n1)"
if [[ -z "$accent_hex" ]]; then
  accent_hex="$(sed -n 's/^\s*color13:\s*\(#[0-9A-Fa-f]\{6\}\).*/\1/p' "$rofi_colors" | head -n1)"
fi

if [[ -n "$accent_hex" ]]; then
  rofi_tmp="$(mktemp "$(dirname -- "$rofi_colors")/.colors-rofi.XXXXXX")"
  sed -E \
    -e "s|^(\s*selected-normal-background:\s*).*$|\1$accent_hex;|" \
    -e "s|^(\s*selected-active-background:\s*).*$|\1$accent_hex;|" \
    -e "s|^(\s*selected-urgent-background:\s*).*$|\1$accent_hex;|" \
    -e 's|^(\s*selected-normal-foreground:\s*).*$|\1#000000;|' \
    -e 's|^(\s*selected-active-foreground:\s*).*$|\1#000000;|' \
    -e 's|^(\s*selected-urgent-foreground:\s*).*$|\1#000000;|' \
    "$rofi_colors" >"$rofi_tmp"
  mv -f -- "$rofi_tmp" "$rofi_colors"
  rofi_tmp=''
fi

# Reload Hyprland so new border colors take effect.
if command -v hyprctl >/dev/null 2>&1; then
  hyprctl reload
fi

# Refresh bars/menus after generated files are ready.
if [[ -x "$HOME/.config/hypr/scripts/Refresh.sh" ]]; then
  "$HOME/.config/hypr/scripts/Refresh.sh"
elif command -v waybar-msg >/dev/null 2>&1; then
  waybar-msg cmd reload
else
  if pkill -SIGUSR2 -x -u "$(id -u)" -- waybar 2>/dev/null; then
    :
  else
    rc=$?
    ((rc == 1)) || exit "$rc"
  fi
fi

# Ask running terminals to reload their generated configuration; absence is not an error.
if pkill -SIGUSR1 -x -u "$(id -u)" -- kitty 2>/dev/null; then
  :
else
  rc=$?
  ((rc == 1)) || exit "$rc"
fi

if pkill -SIGUSR2 -x -u "$(id -u)" -- ghostty 2>/dev/null; then
  :
else
  rc=$?
  ((rc == 1)) || exit "$rc"
fi

# A notification failure does not undo an otherwise successful theme update.
if have_notify; then
  notify-send -a ThemeChanger -h string:x-dunst-stack-tag:themechanger "Global theme changed" "Selected: $choice" || printf 'Theme applied; notification delivery failed.\n' >&2
fi
