#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
for name in WallpaperSelect WallpaperEffects WallpaperRandom WallpaperAutoChange; do bash -n "$ROOT/config/hypr/UserScripts/$name.sh"; done
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wallpaper_picker.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wallpaper_picker_update.py"
PYTHONDONTWRITEBYTECODE=1 python3 -B "$ROOT/tests/test_wallpaper_owner_update.py"
