#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_current_desktop_routes.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_dropterminal.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_active_process.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_clip_manager.py"
