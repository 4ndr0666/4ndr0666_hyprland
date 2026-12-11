#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Script for waybar layout or configs

set -Eeuo pipefail
IFS=$'\n\t'

# Define directories
waybar_layouts="$HOME/.config/waybar/configs"
waybar_config="$HOME/.config/waybar/config"
SCRIPTSDIR="$HOME/.config/hypr/scripts"
rofi_config="$HOME/.config/rofi/config-waybar-layout.rasi"
msg=' 🎌 NOTE: Some waybar LAYOUT NOT fully compatible with some STYLES'

# Apply selected configuration
apply_config() {
    ln -sf "$waybar_layouts/$1" "$waybar_config"
    "${SCRIPTSDIR}/Refresh.sh" &
}

main() {
    # Resolve current symlink target and basename
    local current_target="" current_name="" default_row=0 choice=""
    local -a options=()
    current_target=$(readlink -f "$waybar_config" 2>/dev/null || true)
    if [[ -n "$current_target" ]]; then
        current_name=$(basename "$current_target")
    fi

    # Build sorted list of available layouts
    if [[ -d "$waybar_layouts" ]]; then
        mapfile -t options < <(
            find -L "$waybar_layouts" -maxdepth 1 -type f -printf '%f\n' | sort
        )
    fi

    # Mark and locate the active layout
    local MARKER="👉"
    local i
    for i in "${!options[@]}"; do
        if [[ "${options[i]}" == "$current_name" ]]; then
            options[i]="$MARKER ${options[i]}"
            default_row=$i
            break
        fi
    done

    # Launch rofi with the annotated list, pre-selecting the active row
    choice=$(printf '%s\n' "${options[@]}" \
        | rofi -i -dmenu \
               -config "$rofi_config" \
               -mesg "$msg" \
               -selected-row "$default_row"
    ) || choice=""

    # Exit if nothing chosen
    [[ -z "$choice" ]] && { echo "No option selected. Exiting."; exit 0; }

    # Strip marker before applying
    choice=${choice#"$MARKER "}

    case "$choice" in
        "no panel")
            if pgrep -x -u "$(id -u)" -- waybar >/dev/null 2>&1; then
                pkill -x -u "$(id -u)" -- waybar || {
                    rc=$?
                    if ((rc != 1)); then
                        printf '%s\n' "[ERROR] Failed to stop waybar (exit $rc)." >&2
                        return "$rc"
                    fi
                }
            fi
            ;;
        *)
            apply_config "$choice"
            ;;
    esac
}

# Kill Rofi if already running before execution (scoped to current user)
if pgrep -x -u "$(id -u)" -- rofi >/dev/null 2>&1; then
    pkill -x -u "$(id -u)" -- rofi >/dev/null 2>&1 || true
fi

main
