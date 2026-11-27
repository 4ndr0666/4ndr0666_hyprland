#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
bash -n "$ROOT/config/hypr/UserScripts/WallpaperEffects.sh"
bash -n "$ROOT/config/hypr/scripts/WallustAwww.sh"
# Adapter mode keeps CI independent of ImageMagick installation; the source
# acceptance round separately executes the same cases with a pinned real tool.
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wallpaper_effects.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wallpaper_effects_update.py"
