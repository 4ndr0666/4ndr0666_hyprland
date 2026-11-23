#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/UserScripts/RofiBeats.sh"
python3 -B "$ROOT/tests/test_rofibeats.py"
python3 -B "$ROOT/tests/test_rofibeats_update.py"
python3 -B "$ROOT/tests/test_shortcut_preferences.py"
python3 -B "$ROOT/tests/test_rofibeats_shortcuts_update.py"
