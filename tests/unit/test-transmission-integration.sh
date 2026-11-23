#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$root/tests/test_transmission_manager.py"
python3 -B "$root/tests/test_transmission_update.py"
