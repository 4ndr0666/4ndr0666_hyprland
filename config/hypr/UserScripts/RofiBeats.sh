#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# RofiBeats - local music, online stations and player controls.

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit
exec python3 -B "$script_dir/../scripts/RofiBeats.py" "$@"
