#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$root/tests/test_bashmount_integration.py"
python3 -B "$root/tests/test_bashmount_update.py"
