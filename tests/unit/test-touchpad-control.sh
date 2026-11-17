#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/scripts/TouchPad.sh"
texluac -p "$ROOT/config/hypr/UserConfigs/Laptops.lua"
texluac -p "$ROOT/config/hypr/configs/TouchpadControl.lua"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_touchpad_control.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_touchpad_update.py"
