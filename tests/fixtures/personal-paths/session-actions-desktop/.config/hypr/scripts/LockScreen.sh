#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Request the existing manual session lock before optional network work.
set -Eeuo pipefail

case "${1-}" in
    -h|--help)
        printf '%s\n' 'Usage: LockScreen.sh' 'Request the current session lock, then refresh weather within a deadline.' 'A successful request does not prove the display is locked; hypridle must handle it and launch hyprlock.'
        exit 0 ;;
    '') ;;
    *) printf '%s\n' 'Usage: LockScreen.sh' >&2; exit 2 ;;
esac
if (($# > 0)); then printf '%s\n' 'Usage: LockScreen.sh' >&2; exit 2; fi

active_pid=''
stop_active() {
    if [[ -n "$active_pid" ]]; then
        # GNU timeout owns this child group. Never signal a user-owned daemon.
        kill -TERM -- "-$active_pid" 2>/dev/null || kill -TERM "$active_pid" 2>/dev/null || true
        wait "$active_pid" 2>/dev/null || true
        active_pid=''
    fi
}
trap stop_active EXIT
trap 'stop_active; exit 130' INT
trap 'stop_active; exit 143' TERM

run_bounded() {
    local result=0
    timeout --kill-after=2s "$@" &
    active_pid=$!
    wait "$active_pid" || result=$?
    active_pid=''
    return "$result"
}

if run_bounded 10s loginctl lock-session; then
    : # The session manager accepted the request; physical lock remains unobserved.
else
    result=$?
    printf 'Lock request failed or timed out (exit %d); screen state unconfirmed. Weather skipped.\n' "$result" >&2
    exit "$result"
fi

weather="$HOME/.config/hypr/UserScripts/WeatherWrap.sh"
if [[ -f "$weather" ]]; then
    if run_bounded 15s bash "$weather" >/dev/null 2>&1; then
        :
    else
        result=$?
        printf 'Lock requested; optional weather refresh did not complete (exit %d).\n' "$result" >&2
    fi
fi
exit 0
