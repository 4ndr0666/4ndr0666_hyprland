#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# The user explicitly retired Game Mode. Its wallpaper boundary is now that a
# stale launcher cannot touch wallpaper state or invoke any desktop provider.
python3 -B - "$ROOT" <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
with tempfile.TemporaryDirectory(prefix='retired-game-mode-') as temporary:
    home = Path(temporary) / "home user's"; binary = home/'bin'; binary.mkdir(parents=True)
    wallpaper = home/'.config/rofi/.current_wallpaper'; wallpaper.parent.mkdir(parents=True)
    wallpaper.write_bytes(b'personal wallpaper bytes\n')
    for name in ['hyprctl', 'awww', 'awww-daemon', 'wallust', 'notify-send', 'sleep', 'pkill', 'killall']:
        tool = binary/name
        tool.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$HOME/provider-calls"\nexit 89\n')
        tool.chmod(0o755)
    environment = dict(os.environ, HOME=str(home), PATH=str(binary)+':/usr/bin:/bin')
    result = subprocess.run(['bash', str(root/'config/hypr/scripts/GameMode.sh')],
                            env=environment, capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert 'retired' in result.stderr.lower(), result.stderr
    assert not (home/'provider-calls').exists()
    assert wallpaper.read_bytes() == b'personal wallpaper bytes\n'
print('GameMode Wallust boundary: PASS (authorized retirement; no providers invoked)')
PY
