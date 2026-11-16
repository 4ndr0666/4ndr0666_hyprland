#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$ROOT/tests/test_screenshot_cli.py"
python3 -B "$ROOT/tests/test_screenshot_cli_update.py"
