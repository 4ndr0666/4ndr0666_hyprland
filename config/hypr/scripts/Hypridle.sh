#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# Retained for existing user paths; the native Waybar module owns inhibition.
# Never stop hypridle: its manual-lock and sleep handlers must remain available.
case "${1-}" in
    status)
        printf '%s\n' '{"text":"RETIRED","class":"retired","tooltip":"Use the native Waybar idle button. hypridle is left running for manual locking."}' ;;
    toggle)
        printf '%s\n' 'Use the native Waybar idle button to pause/resume idle timeouts. This retired helper does not control daemons.' >&2
        exit 2 ;;
    -h|--help)
        printf '%s\n' 'Hypridle.sh: retired daemon toggle.' 'Use Waybar idle_inhibitor (left click: pause/resume; right click: lock).' 'status reports retirement only; it does not report the native inhibition state.' ;;
    *) printf '%s\n' 'Usage: Hypridle.sh {status|toggle|--help}' >&2; exit 2 ;;
esac
