#!/usr/bin/env bash
# Script to update or verify WindowRules.lua for Hyprland >= 0.53

set -Eeuo pipefail

CONFIGS_DIR="$HOME/.config/hypr/configs"
TARGET_FILE="$CONFIGS_DIR/WindowRules.lua"
V3_FILE="$CONFIGS_DIR/WindowRules-config-v3.lua"

# An active native module always wins over an old migration source.
if [[ -f "$TARGET_FILE" ]] && grep -Fq 'hl.window_rule(' "$TARGET_FILE"; then
  echo "WindowRules.lua already uses the native Lua window_rule schema."
  exit 0
fi
if [[ ! -f "$V3_FILE" || -L "$V3_FILE" || -L "$TARGET_FILE" || ( -e "$TARGET_FILE" && ! -f "$TARGET_FILE" ) ]]; then
  printf 'WindowRules update stopped: unsupported or missing source/target; existing files preserved.\n' >&2
  exit 1
fi
if cmp -s -- "$V3_FILE" "$TARGET_FILE"; then
  echo 'WindowRules.lua already matches the supplied migration source.'
  exit 0
fi

get_hyprland_version() {
  local ver="0.0.0"
  local raw_ver=""

  if command -v hyprctl &>/dev/null; then
    raw_ver=$(hyprctl version 2>/dev/null | grep "Tag:" | cut -d 'v' -f2 || true)
  fi

  if [ -z "$raw_ver" ] && command -v Hyprland &>/dev/null; then
    raw_ver=$(Hyprland --version 2>/dev/null | grep "Tag:" | cut -d 'v' -f2 | awk '{print $1}' || true)
  fi

  if [ -n "$raw_ver" ]; then
    ver=$(echo "$raw_ver" | grep -oE '^[0-9]+\.[0-9]+(\.[0-9]+)?' || true)
  fi

  if [ -z "$ver" ]; then
    echo "0.0.0"
  else
    echo "$ver"
  fi
}

VERSION=$(get_hyprland_version)
REQUIRED_VER="0.53"

SMALLEST=$(printf '%s\n' "$REQUIRED_VER" "$VERSION" | sort -V | head -n1)

if [ "$SMALLEST" != "$REQUIRED_VER" ]; then
  echo "Version $VERSION < $REQUIRED_VER. No update needed."
  exit 0
fi

command -v flock >/dev/null 2>&1 || { echo 'flock is required; no changes made.' >&2; exit 127; }
lock_file="$CONFIGS_DIR/.window-rules.lock"
[[ ! -L "$lock_file" && ( ! -e "$lock_file" || -f "$lock_file" ) ]] || { echo 'Unsupported lock path; preserved.' >&2; exit 1; }
umask 077
exec {rules_lock_fd}>>"$lock_file"
flock -n "$rules_lock_fd" || { echo 'Another WindowRules update is running; no changes made.' >&2; exit 1; }

# Recheck after acquiring the lock; another invocation may have completed.
if [[ -f "$TARGET_FILE" ]] && grep -Fq 'hl.window_rule(' "$TARGET_FILE"; then exit 0; fi
source_pin=$(sha256sum -- "$V3_FILE"); source_pin=${source_pin%% *}
before_pin=absent
if [[ -f "$TARGET_FILE" ]]; then before_pin=$(sha256sum -- "$TARGET_FILE"); before_pin=${before_pin%% *}; fi
staged=$(mktemp "$CONFIGS_DIR/.WindowRules.stage.XXXXXX")
trap 'rm -f -- "$staged"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
cp -p -- "$V3_FILE" "$staged"
staged_pin=$(sha256sum -- "$staged"); staged_pin=${staged_pin%% *}
source_now=$(sha256sum -- "$V3_FILE"); source_now=${source_now%% *}
[[ "$staged_pin" == "$source_pin" && "$source_now" == "$source_pin" ]] || { echo 'Migration source changed; active module preserved.' >&2; exit 1; }

backup=""
if [[ "$before_pin" != absent ]]; then
  backup=$(mktemp "$CONFIGS_DIR/WindowRules.lua.backup.XXXXXX")
  cp -p -- "$TARGET_FILE" "$backup"
  backup_pin=$(sha256sum -- "$backup"); backup_pin=${backup_pin%% *}
  chmod --reference="$TARGET_FILE" "$staged"
  [[ "$backup_pin" == "$before_pin" ]] || { echo "Destination changed; preserved. Retained backup: $backup" >&2; exit 1; }
fi
[[ ! -L "$TARGET_FILE" ]] || { echo 'Destination changed to a link; preserved.' >&2; exit 1; }
current_pin=absent
if [[ -f "$TARGET_FILE" ]]; then current_pin=$(sha256sum -- "$TARGET_FILE"); current_pin=${current_pin%% *}; fi
[[ "$current_pin" == "$before_pin" ]] || { echo 'Destination changed; preserved.' >&2; exit 1; }
mv -T -- "$staged" "$TARGET_FILE"
printf 'WindowRules updated. Previous module retained: %s\n' "${backup:-no previous module}"

# Only the caller's actual graphical session can be reloaded. Package/config
# installation outside that session does not imply native acceptance.
if command -v hyprctl >/dev/null 2>&1 && [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
  reply=$(hyprctl reload) && [[ "${reply//$'\n'/}" == ok ]] || { echo "Applied; reload failed. Retain backup: $backup" >&2; exit 1; }
  errors=$(hyprctl configerrors) || { echo "Applied; config verification failed. Retain backup: $backup" >&2; exit 1; }
  [[ -z "${errors//[[:space:]]/}" ]] || { printf 'Applied; configuration errors: %s\nRetain backup: %s\n' "$errors" "$backup" >&2; exit 1; }
else
  echo 'Applied; graphical verification pending. Run hyprctl reload in the intended session.'
fi
