#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/UserScripts/colorpicker"
bash -n "$ROOT/config/hypr/UserScripts/RofiCalc.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_personal_picker_calc.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_personal_picker_calc_update.py"
