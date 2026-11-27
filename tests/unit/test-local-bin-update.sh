#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$root/tests/test_local_bin_tools.py"
python3 -B "$root/tests/test_local_bin_update.py"
