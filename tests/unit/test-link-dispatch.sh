#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 -B "$root/tests/test_link_dispatch.py"
python3 -B "$root/tests/test_link_dispatch_update.py"
python3 -B "$root/tests/test_menu_preferences_update.py"
python3 -B "$root/tests/test_thunar_wayland.py"
python3 -B "$root/tests/test_thunar_playdir.py"
python3 -B "$root/tests/test_thunar_recent.py"
python3 -B "$root/tests/test_lf_bookmarks.py"
python3 -B "$root/tests/test_zsh_bookmarks.py"
python3 -B "$root/tests/test_neovim_bookmark_loader_update.py"
python3 -B "$root/tests/test_thunar_mpv_recovery.py"
python3 -B "$root/tests/test_zsh_python_update.py"
