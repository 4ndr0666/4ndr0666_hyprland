#!/usr/bin/env bash
# Existing public entrypoint; shared backend owns validation and recovery.
set -Eeuo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec python3 "$script_dir/LuaControls.py" animations "$@"
