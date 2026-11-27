#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_personal_layout_routes.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_personal_layout_update.py"
