#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/scripts/LockScreen.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_manual_lock_client.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_session_actions_update.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wlogout_scope.py"
