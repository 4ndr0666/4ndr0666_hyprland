#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOL="$ROOT/config/4ndr0tools/4ndr0pac"
bash "$TOOL/gup_gap_scan.sh"
bash "$TOOL/gup_4ndr0pac.sh"
bash "$TOOL/gup_installer_test.sh"
