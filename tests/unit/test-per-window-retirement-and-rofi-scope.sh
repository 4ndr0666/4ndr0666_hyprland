#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

TAK0="$ROOT/config/hypr/scripts/Tak0-Per-Window-Switch.sh"
KEYBINDS="$ROOT/config/hypr/configs/Keybinds.lua"
LAYOUT_INIT="$ROOT/config/hypr/scripts/KeybindsLayoutInit.sh"
WAYBAR_LAYOUT="$ROOT/config/hypr/scripts/WaybarLayout.sh"

# 1. Tak0-Per-Window-Switch.sh is an executable inert compatibility notice with zero side effects
[[ -x "$TAK0" ]] || fail "Tak0-Per-Window-Switch.sh must remain executable"
bash -n "$TAK0"

tmp_home="$(mktemp -d)"
trap 'rm -rf -- "$tmp_home"' EXIT
mkdir -p "$tmp_home/bin" "$tmp_home/.config/waybar/configs"
cat > "$tmp_home/bin/hyprctl" <<'EOF'
#!/usr/bin/env bash
printf 'FORBIDDEN hyprctl %s\n' "$*" >> "$HOME/hyprctl.calls"
exit 90
EOF
chmod +x "$tmp_home/bin/hyprctl"

for arg in "" "--init" "toggle"; do
  if [[ -n "$arg" ]]; then
    err_out="$(HOME="$tmp_home" PATH="$tmp_home/bin:/usr/bin:/bin" "$TAK0" "$arg" 2>&1 >/dev/null)"
  else
    err_out="$(HOME="$tmp_home" PATH="$tmp_home/bin:/usr/bin:/bin" "$TAK0" 2>&1 >/dev/null)"
  fi
  grep -Fq 'Tak0-Per-Window-Switch is retired' <<<"$err_out" || fail "Missing retirement notice for arg='$arg'"
done
[[ ! -e "$tmp_home/hyprctl.calls" ]] || fail "Retired Tak0-Per-Window-Switch.sh invoked hyprctl"
[[ ! -e "$tmp_home/.cache/kb_layout_per_window" ]] || fail "Retired Tak0-Per-Window-Switch.sh created cache file"

# 2. Keybinds.lua and KeybindsLayoutInit.sh no longer reference Tak0-Per-Window-Switch or SHIFT_L + ALT_L
! grep -Fq 'Tak0-Per-Window-Switch.sh' "$KEYBINDS" || fail "Keybinds.lua still references Tak0-Per-Window-Switch.sh"
! grep -Fq 'SHIFT_L + ALT_L' "$KEYBINDS" || fail "Keybinds.lua still binds SHIFT_L + ALT_L"
grep -Fq 'hl.bind("ALT_L + SHIFT_L"' "$KEYBINDS" || fail "Keybinds.lua lost global ALT_L + SHIFT_L binding"

bash -n "$LAYOUT_INIT"
! grep -Fq 'Tak0-Per-Window-Switch.sh' "$LAYOUT_INIT" || fail "KeybindsLayoutInit.sh still launches Tak0-Per-Window-Switch.sh"
grep -Fq 'KeyboardLayout.sh switch' "$LAYOUT_INIT" || fail "KeybindsLayoutInit.sh lost global KeyboardLayout.sh binding"

# 3. WaybarLayout.sh has set -Eeuo pipefail, survives rofi cancel (exit 1), and uses user-scoped pkill
bash -n "$WAYBAR_LAYOUT"
grep -Fq 'set -Eeuo pipefail' "$WAYBAR_LAYOUT" || fail "WaybarLayout.sh missing set -Eeuo pipefail"

touch "$tmp_home/.config/waybar/configs/default"
ln -sf "$tmp_home/.config/waybar/configs/default" "$tmp_home/.config/waybar/config"
cat > "$tmp_home/bin/pgrep" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$HOME/pgrep.calls"
exit 0
EOF
cat > "$tmp_home/bin/pkill" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$HOME/pkill.calls"
exit 0
EOF
cat > "$tmp_home/bin/rofi" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
chmod +x "$tmp_home/bin/pgrep" "$tmp_home/bin/pkill" "$tmp_home/bin/rofi"

HOME="$tmp_home" PATH="$tmp_home/bin:/usr/bin:/bin" "$WAYBAR_LAYOUT" >/dev/null
grep -Fq -- "-x -u $(id -u) -- rofi" "$tmp_home/pkill.calls" || fail "WaybarLayout.sh did not invoke user-scoped pkill rofi"

# 4. Zero unscoped 'pkill rofi' across all config/hypr shell scripts
for script in \
  config/hypr/scripts/WaybarLayout.sh \
  config/hypr/scripts/4ndr0666_Quick_Settings.sh \
  config/hypr/scripts/WaybarStyles.sh \
  config/hypr/scripts/RofiEmoji.sh \
  config/hypr/scripts/RofiSearch.sh \
  config/hypr/UserScripts/ZshChangeTheme.sh \
  config/hypr/UserScripts/rofi_lancher.sh; do
  bash -n "$ROOT/$script"
  ! grep -Eq 'pkill[[:space:]]+rofi' "$ROOT/$script" || fail "Unscoped 'pkill rofi' remains in $script"
  grep -Fq 'pkill -x -u "$(id -u)" -- rofi' "$ROOT/$script" || fail "Missing user-scoped pkill rofi in $script"
done

printf 'PASS: per-window keyboard retirement and user-scoped pkill rofi verified\n'
