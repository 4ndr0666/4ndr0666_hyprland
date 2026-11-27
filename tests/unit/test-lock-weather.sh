#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/scripts/LockScreen.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_lock_weather.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_lock_weather_update.py"
