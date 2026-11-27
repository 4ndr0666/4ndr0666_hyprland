#!/usr/bin/env bash
# Non-destructive frontend and backend regression tests.
set -Eeuo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT_DIR/gup_runtime_test.py"
