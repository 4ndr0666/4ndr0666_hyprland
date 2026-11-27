#!/usr/bin/env bash
set -Eeuo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT="$ROOT_DIR/config/hypr/UserScripts/4ndr0init.sh"
STARTUP="$ROOT_DIR/config/hypr/configs/Startup_Apps.lua"
# Behavior oracles replace the retired Bash-function spelling assertions.
# Actual owned-process, bus/import, readiness, error and cancellation cases live here.
bash -n "$SCRIPT"
python3 -B "$ROOT_DIR/tests/test_graphical_session.py"
grep -Fq 'hl.exec_cmd(UserScripts .. "/4ndr0init.sh")' "$STARTUP"
grep -Fq 'hl.on("hyprland.start"' "$STARTUP"
! grep -Fq 'hl.exec_cmd("waybar")' "$STARTUP"
! grep -Fq 'hl.exec_cmd("awww-daemon --format xrgb")' "$STARTUP"
printf '%s\n' 'PASS: graphical startup, provider ownership, failure status and owned-child lifecycle'
