#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Prefer Python/Open-Meteo, retain Bash/wttr fallback. Let the backend use cache
# before any request; ping success is not an HTTP or weather availability oracle.
set -uo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || exit 1
work=$(mktemp -d /tmp/hypr-weather.XXXXXX) || exit 1
active_pid=''
requested_mode="${1-}"
stop_active() {
    if [[ -n "$active_pid" ]]; then
        kill -TERM -- "-$active_pid" 2>/dev/null || kill -TERM "$active_pid" 2>/dev/null || true
        wait "$active_pid" 2>/dev/null || true
        active_pid=''
    fi
}
cleanup() {
    stop_active
    rm -f -- "$work/out" "$work/err"
    rmdir -- "$work" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_backend() {
    local result=0
    # This is owned temporary output, never a user cache. Publish only after
    # successful completion so a failed Python run cannot prepend partial JSON
    # to the fallback's result. Bound output and the whole backend process group.
    (ulimit -f 1024; exec timeout --kill-after=2s "$@") >"$work/out" 2>"$work/err" &
    active_pid=$!
    wait "$active_pid" || result=$?
    active_pid=''
    cat -- "$work/err" >&2
    if ((result == 0)) && { [[ -s "$work/out" ]] || [[ "$requested_mode" == --test ]]; }; then
        cat -- "$work/out"
        return 0
    fi
    return 1
}

if command -v python3 >/dev/null 2>&1 && [[ -f "$SCRIPT_DIR/Weather.py" ]]; then
    if run_backend 60s python3 "$SCRIPT_DIR/Weather.py" "$@"; then exit 0; fi
    printf '%s\n' 'Python weather unavailable; trying Bash weather.' >&2
fi
if [[ -f "$SCRIPT_DIR/Weather.sh" ]]; then
    if run_backend 30s bash "$SCRIPT_DIR/Weather.sh" "$@"; then exit 0; fi
fi
printf '%s\n' '{"text":"󰖪","alt":"Unavailable","tooltip":"Weather unavailable","class":"unavailable"}'
exit 1
