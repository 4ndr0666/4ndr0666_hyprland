#!/usr/bin/env bash
# Behavioral tests replace the old test that REQUIRED SigLevel=Never.
set -Eeuo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PYTHONDONTWRITEBYTECODE=1 python3 "$ROOT_DIR/gup_runtime_test.py" \
  RuntimeContracts.test_missing_trust_anchors_never_relaxes_signatures \
  RuntimeContracts.test_failed_signed_upgrade_decline_preserves_status \
  RuntimeContracts.test_existing_database_lock_is_preserved
