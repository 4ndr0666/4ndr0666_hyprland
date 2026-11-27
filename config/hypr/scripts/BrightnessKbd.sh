#!/usr/bin/env bash
# Existing public entrypoint; the shared backend validates the provider response.
set -Eeuo pipefail
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec bash "$script_dir/Backlight.sh" keyboard "$@"
