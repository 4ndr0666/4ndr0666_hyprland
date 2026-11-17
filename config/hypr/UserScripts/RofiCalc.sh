#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */
# /* Calculator (using qalculate) and rofi */
# /* Submitted by: https://github.com/JosephArmas */

main() (
    set -o pipefail
    local rofi_theme="${XDG_CONFIG_HOME:-$HOME/.config}/rofi/config-calc.rasi"
    local result='' calc_result='' message='' display_message status scratch provider
    for provider in rofi qalc wl-copy timeout; do
        command -v "$provider" >/dev/null || { printf 'Calculator: missing %s\n' "$provider" >&2; return 127; }
    done
    [[ -r "$rofi_theme" ]] || { printf 'Calculator: missing theme: %s\n' "$rofi_theme" >&2; return 1; }
    umask 077
    scratch=$(mktemp -d -- "${TMPDIR:-/tmp}/rofi-calc.XXXXXXXX") || return
    trap 'rm -rf -- "$scratch"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    # Rofi owns its own dialog. Never signal unrelated Rofi processes or sessions.
    while true; do
        # -mesg uses Pango markup; expressions/results are plain text.
        display_message=${message//&/\&amp;}
        display_message=${display_message//</\&lt;}
        display_message=${display_message//>/\&gt;}
        result=$(rofi -i -dmenu -config "$rofi_theme" -mesg "$display_message"); status=$?
        if ((status == 1)); then return 0; fi
        if ((status != 0)); then printf 'Calculator: Rofi failed (%s)\n' "$status" >&2; return "$status"; fi
        [[ -n "$result" ]] || continue
        # Keep Qalculate's existing evaluation lifetime, including lengthy calculations.
        calc_result=$(qalc -t -- "$result" 2>"$scratch/error"); status=$?
        if ((status != 0)) || [[ -z "$calc_result" ]]; then
            cat -- "$scratch/error" >&2
            printf 'Calculator: evaluation failed (%s)\n' "$status" >&2
            message='Calculation failed; try another expression'
            continue
        fi
        # Preserve calculator diagnostics instead of silently discarding them.
        cat -- "$scratch/error" >&2
        message="$result      =    $calc_result"
        if printf '%s\n' "$calc_result" | timeout --kill-after=1 5 wl-copy; then :; else
            status=$?; printf 'Calculator: clipboard copy failed (%s)\n' "$status" >&2
            message+=" (clipboard copy failed)"
        fi
    done
)

main
