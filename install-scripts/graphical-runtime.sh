#!/usr/bin/env bash
# Deploy mandatory graphical runtime infrastructure independently of optional styling.
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CONFIG_ROOT="$ROOT/config/hypr"
HYPR_HOME="$HOME/.config/hypr"
ENTRYPOINT="$HYPR_HOME/hyprland.lua"
STARTUP="$HYPR_HOME/configs/Startup_Apps.lua"
INITIALIZER="$HYPR_HOME/UserScripts/4ndr0init.sh"
NETWORK_BACKEND="$HYPR_HOME/UserScripts/NetworkBackend.py"

fail() {
  printf '[ERROR] Graphical runtime deployment: %s\n' "$*" >&2
  exit 1
}

for source in \
  "$CONFIG_ROOT/UserScripts/4ndr0init.sh" \
  "$CONFIG_ROOT/UserScripts/NetworkBackend.py" \
  "$CONFIG_ROOT/configs/Startup_Apps.lua"; do
  [[ -f "$source" && -r "$source" ]] || fail "required repository source is missing or unreadable: $source"
done
[[ -f "$ENTRYPOINT" && -r "$ENTRYPOINT" ]] || fail "Hyprland Lua entrypoint is missing or unreadable: $ENTRYPOINT. Deploy a compatible Hyprland configuration before installing mandatory runtime hooks."

# UserScripts is user-owned. Stop before making any changes when an existing
# initializer differs; a backup does not make overwriting customization safe.
if [[ -e "$INITIALIZER" || -L "$INITIALIZER" ]]; then
  [[ ! -L "$INITIALIZER" && -f "$INITIALIZER" && -x "$INITIALIZER" ]] ||
    fail "existing user initializer is not an executable regular file; preserved: $INITIALIZER"
  if ! cmp -s -- "$CONFIG_ROOT/UserScripts/4ndr0init.sh" "$INITIALIZER"; then
    # Exact reviewed legacy versions may upgrade; unknown personalization stays.
    actual_sha="$(sha256sum -- "$INITIALIZER")"
    case "${actual_sha%% *}" in
      4720b7baa7140a606fa0e3ca7262c7d76afec5002afbfded408d1d003cd078f3|7f4aece2219130f08b05af05553ea2ec67ba4eecce5096cba0694248a2dba900) ;;
      *) fail "existing user initializer differs from the runtime candidate; preserved: $INITIALIZER" ;;
    esac
  fi
fi
if [[ -e "$NETWORK_BACKEND" || -L "$NETWORK_BACKEND" ]]; then
  [[ ! -L "$NETWORK_BACKEND" && -f "$NETWORK_BACKEND" && -x "$NETWORK_BACKEND" ]] ||
    fail "existing network helper is not an executable regular file; preserved: $NETWORK_BACKEND"
  cmp -s -- "$CONFIG_ROOT/UserScripts/NetworkBackend.py" "$NETWORK_BACKEND" ||
    fail "existing user network helper differs from the runtime candidate; preserved: $NETWORK_BACKEND"
fi

source "$SCRIPT_DIR/core/files.sh"

mkdir -p "$HYPR_HOME/configs" "$HYPR_HOME/UserScripts"

# Replace only the owned initializer when its contents differ. Existing
# versions are backed up through the canonical file-state manifest.
if ! cmp -s -- "$CONFIG_ROOT/UserScripts/4ndr0init.sh" "$INITIALIZER"; then
  file_state_atomic_replace "$CONFIG_ROOT/UserScripts/4ndr0init.sh" "$INITIALIZER"
fi
chmod +x -- "$INITIALIZER"
if [[ -L "$NETWORK_BACKEND" ]] || ! cmp -s -- "$CONFIG_ROOT/UserScripts/NetworkBackend.py" "$NETWORK_BACKEND" 2>/dev/null; then
  file_state_atomic_replace "$CONFIG_ROOT/UserScripts/NetworkBackend.py" "$NETWORK_BACKEND"
fi
chmod +x -- "$NETWORK_BACKEND"

# Reconcile the exact captured first-boot consumer with sole daemon ownership.
# Unknown local versions remain user-owned and require separate review.
FIRST_BOOT="$HYPR_HOME/initial-boot.sh"
if [[ -f "$FIRST_BOOT" && ! -L "$FIRST_BOOT" ]]; then
  first_boot_sha="$(sha256sum -- "$FIRST_BOOT")"
  if [[ "${first_boot_sha%% *}" == 555cc5e7ca9380286615e6171c496cacf43e8ab83dab45b9c065b5e727c3d50b ]]; then
    file_state_atomic_replace "$CONFIG_ROOT/initial-boot.sh" "$FIRST_BOOT"
  fi
fi

# Preserve user startup additions. Copy the repository default only when no
# Startup_Apps module exists; otherwise inject just the mandatory initializer
# hook if it is absent.
if [[ ! -f "$STARTUP" ]]; then
  file_state_atomic_replace "$CONFIG_ROOT/configs/Startup_Apps.lua" "$STARTUP"
elif [[ ! -L "$STARTUP" ]]; then
  # Upgrade the exact reviewed desktop module: it launches a second wallpaper
  # daemon and unconditionally starts NM applets on the networkd Pi.
  startup_sha="$(sha256sum -- "$STARTUP")"
  if [[ "${startup_sha%% *}" == 30e72ee267f1c43ee7f416434205777488e73b75a1890eb1f093c264e091c958 ]]; then
    file_state_atomic_replace "$CONFIG_ROOT/configs/Startup_Apps.lua" "$STARTUP"
  fi
fi

if ! grep -Fq 'hl.exec_cmd(UserScripts .. "/4ndr0init.sh")' "$STARTUP"; then
  startup_tmp="$(mktemp --tmpdir="$(dirname "$STARTUP")" ".Startup_Apps.lua.XXXXXX")"
  hook_tmp="$(mktemp)"
  cleanup_startup_temps() {
    rm -f -- "$startup_tmp" "$hook_tmp"
  }
  trap cleanup_startup_temps EXIT
  cat > "$hook_tmp" <<'LUA'
hl.on("hyprland.start", function ()
    local UserScripts = os.getenv("HOME") .. "/.config/hypr/UserScripts"
    hl.exec_cmd(UserScripts .. "/4ndr0init.sh")
end)
LUA
  awk -v hookfile="$hook_tmp" '
    /^[[:space:]]*return[[:space:]]+true[[:space:]]*$/ && !inserted {
      while ((getline line < hookfile) > 0) print line
      close(hookfile)
      print ""
      inserted=1
    }
    { print }
    END {
      if (!inserted) {
        while ((getline line < hookfile) > 0) print line
        close(hookfile)
      }
    }
  ' "$STARTUP" > "$startup_tmp" || fail "could not prepare Startup_Apps.lua initializer hook"
  chmod --reference="$STARTUP" "$startup_tmp" || fail "could not preserve Startup_Apps.lua permissions"
  file_state_atomic_replace "$startup_tmp" "$STARTUP"
  rm -f -- "$startup_tmp" "$hook_tmp"
  trap - EXIT
fi

# Preserve the repository's source(module_name) loader when present. For
# autogenerated Hyprland Lua configs that use the hl API directly and have no
# project loader, use Lua's absolute-path dofile entrypoint instead.
if ! grep -Fq 'source("configs.Startup_Apps")' "$ENTRYPOINT" &&
   ! grep -Fq 'dofile(os.getenv("HOME") .. "/.config/hypr/configs/Startup_Apps.lua")' "$ENTRYPOINT"; then
  if grep -Eq '^[[:space:]]*local function source\(module_name\)' "$ENTRYPOINT"; then
    anchor='source("configs.Keybinds")'
    grep -Fq "$anchor" "$ENTRYPOINT" ||
      anchor='source("UserConfigs.01-UserDefaults")'
    grep -Fq "$anchor" "$ENTRYPOINT" ||
      fail "entrypoint has no safe insertion point for the mandatory Startup_Apps loader: $ENTRYPOINT"

    entry_tmp="$(mktemp --tmpdir="$(dirname "$ENTRYPOINT")" ".hyprland.lua.XXXXXX")"
    awk -v anchor="$anchor" '
      !inserted && index($0, anchor) { print "source(\"configs.Startup_Apps\")"; inserted=1 }
      { print }
      END { if (!inserted) exit 42 }
    ' "$ENTRYPOINT" > "$entry_tmp" || {
      rm -f -- "$entry_tmp"
      fail "could not prepare the mandatory Startup_Apps loader"
    }
  elif grep -Eq '^[[:space:]]*hl\.config\(' "$ENTRYPOINT"; then
    # This is a direct hl.* Lua config, not the project's source()-based tree.
    # Append the absolute module path; do not rewrite or reorder user settings.
    entry_tmp="$(mktemp --tmpdir="$(dirname "$ENTRYPOINT")" ".hyprland.lua.XXXXXX")"
    {
      cat -- "$ENTRYPOINT"
      printf '\n\n-- GUP mandatory graphical startup module.\n'
      printf 'dofile(os.getenv("HOME") .. "/.config/hypr/configs/Startup_Apps.lua")\n'
    } > "$entry_tmp" || {
      rm -f -- "$entry_tmp"
      fail "could not prepare the mandatory Startup_Apps dofile loader"
    }
  else
    fail "entrypoint is neither a recognized source(module_name) config nor a direct hl.* Lua config: $ENTRYPOINT"
  fi
  chmod --reference="$ENTRYPOINT" "$entry_tmp" || {
    rm -f -- "$entry_tmp"
    fail "could not preserve Hyprland entrypoint permissions"
  }
  file_state_atomic_replace "$entry_tmp" "$ENTRYPOINT"
  rm -f -- "$entry_tmp"
fi

grep -Fq 'hl.on("hyprland.start"' "$STARTUP" ||
  fail "Startup_Apps.lua does not register the Hyprland start hook after deployment"
grep -Fq 'hl.exec_cmd(UserScripts .. "/4ndr0init.sh")' "$STARTUP" ||
  fail "Startup_Apps.lua does not contain the mandatory initializer command after deployment"
if ! grep -Fq 'source("configs.Startup_Apps")' "$ENTRYPOINT" &&
   ! grep -Fq 'dofile(os.getenv("HOME") .. "/.config/hypr/configs/Startup_Apps.lua")' "$ENTRYPOINT"; then
  fail "Hyprland entrypoint does not load Startup_Apps after deployment"
fi
[[ -x "$INITIALIZER" ]] || fail "deployed initializer is not executable"

printf '%s\n' '[PASS] Mandatory graphical runtime files and startup connection are deployed.'
