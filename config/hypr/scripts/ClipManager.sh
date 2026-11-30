#!/usr/bin/env bash
# Manage cliphist entries without disturbing other Rofi menus.
set -euo pipefail

theme="${XDG_CONFIG_HOME:-$HOME/.config}/rofi/config-clipboard.rasi"
message='Ctrl+Delete removes the selected entry. Alt+Delete clears clipboard history.'
payload=
cleanup() {
    if [[ -n "$payload" ]]; then rm -f -- "$payload"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

while true; do
    history=$(cliphist list)
    status=0
    selection=$(rofi -i -dmenu -no-custom -format s \
        -kb-custom-1 Control-Delete -kb-custom-2 Alt-Delete \
        -config "$theme" -mesg "$message" <<< "$history") || status=$?
    case "$status" in
        1) exit 0 ;;
        0|10)
            [[ -n "$selection" ]] || exit 0
            if [[ "$selection" == *$'\n'* ]] || ! grep -Fxq -- "$selection" <<< "$history"; then
                printf '%s\n' 'Clipboard history selection did not match a listed entry.' >&2
                exit 1
            fi
            if ((status == 10)); then
                cliphist delete <<< "$selection"
                continue
            fi
            # Complete decoding before wl-copy can replace the current selection.
            payload=$(mktemp "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/hypr-clipboard.XXXXXX")
            cliphist decode <<< "$selection" > "$payload"
            wl-copy < "$payload"
            exit 0
            ;;
        11) cliphist wipe ;;
        *)
            printf 'Clipboard history menu failed (exit %s).\n' "$status" >&2
            exit "$status"
            ;;
    esac
done
