#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/scripts/TouchPad.sh"
compiler=$(command -v luac5.4 || command -v luac || command -v texluac) || {
    printf '%s\n' 'Real Lua compiler required' >&2
    exit 1
}
"$compiler" -p "$ROOT/config/hypr/UserConfigs/Laptops.lua"
"$compiler" -p "$ROOT/config/hypr/configs/TouchpadControl.lua"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_touchpad_control.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_touchpad_update.py"
