#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$root/tests/test_newsboat_downloads.py"
python3 -B "$root/tests/test_newsboat_update.py"
