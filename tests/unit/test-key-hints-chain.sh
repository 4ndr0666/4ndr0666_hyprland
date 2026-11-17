#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/UserScripts/Fkeyhints.sh"
bash -n "$ROOT/config/hypr/scripts/KeyHints.sh"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_key_hints_chain.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_key_hints_update.py"
