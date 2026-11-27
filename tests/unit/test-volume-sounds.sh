#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_volume_sounds.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_volume_sounds_update.py"
