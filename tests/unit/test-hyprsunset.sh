#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 - "$root/config/hypr/scripts/Hyprsunset.sh" <<'PY'
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

script = sys.argv[1]
with tempfile.TemporaryDirectory(prefix="hyprsunset-test.") as tmp:
    home = Path(tmp)
    session = home / "hypr" / "fixture"
    session.mkdir(parents=True)
    provider_socket = session / ".hyprsunset.sock"
    state = home / ".cache" / ".hyprsunset_state"
    env = dict(os.environ, HOME=tmp, XDG_RUNTIME_DIR=tmp, PATH=f"{tmp}:{os.environ['PATH']}",
               HYPRLAND_INSTANCE_SIGNATURE="fixture", WAYLAND_DISPLAY="wayland-0",
               HYPRSUNSET_TEMP="4500", HYPRSUNSET_ICON_MODE="sunset")

    def stub(name, body):
        path = home / name
        path.write_text("#!/usr/bin/env bash\nset -eu\n" + body + "\n")
        path.chmod(0o700)

    def run(action, expected=0, error_text=None, **settings):
        result = subprocess.run(["bash", script, action], env={**env, **settings},
                                capture_output=True, text=True, timeout=12)
        assert result.returncode == expected, result
        if error_text is not None:
            assert error_text in result.stderr, result
        return result.stdout

    def status(**settings):
        return json.loads(run("status", **settings))

    stub("notify-send", 'printf "%s\\n" "$*" >> "$HOME/notifications"')
    stub("pgrep", '[[ -f "$HOME/other-provider" ]]')
    stub("hyprctl", '''
printf '%s\n' "$*" >> "$HOME/ipc"
[[ $1 == hyprsunset ]]
case "$2 ${3:-}" in
    'identity get') cat "$HOME/identity" ;;
    'identity ') echo true > "$HOME/identity"; echo ok ;;
    'temperature ') cat "$HOME/temperature" ;;
    'temperature 4500')
        if [[ ! -f "$HOME/reject" ]]; then
            echo false > "$HOME/identity"
            echo "$3" > "$HOME/temperature"
        fi
        echo ok ;;
    *) exit 3 ;;
esac
''')
    stub("hyprsunset", '''
[[ "$*" == '--identity' ]]
[[ "$XDG_CONFIG_HOME" == "$XDG_RUNTIME_DIR/hypr/fixture/.hyprsunset-manual."* ]]
[[ $(<"$XDG_CONFIG_HOME/hypr/hyprsunset.conf") == '# Manual mode. No scheduled profiles.' ]]
if [[ -f "$HOME/reject-start" ]]; then
    echo 'fixture provider argument failure' >&2
    exit 7
fi
echo started >> "$HOME/starts"
echo true > "$HOME/identity"
exec python3 -c 'import os, socket, time
sock = socket.socket(socket.AF_UNIX)
sock.bind(os.environ["XDG_RUNTIME_DIR"] + "/hypr/fixture/.hyprsunset.sock")
time.sleep(0.6)'
''')

    assert status()["class"] == "unavailable"
    with socket.socket(socket.AF_UNIX) as compositor:
        compositor.bind(str(session / ".socket.sock"))
        assert status()["class"] == "off" and not state.exists()
        run("init")
        assert not (home / "starts").exists()
        run("toggle", 1, HYPRSUNSET_TEMP="999")
        assert not (home / "starts").exists()
        (home / "other-provider").touch()
        run("toggle", 1)
        assert not state.exists()
        (home / "other-provider").unlink()
        (home / "reject-start").touch()
        run("toggle", 1, "fixture provider argument failure")
        assert not state.exists() and not provider_socket.exists()
        (home / "reject-start").unlink()

        run("toggle")
        active = status()
        assert active["class"] == "on" and "4500K" in active["tooltip"]
        assert "☀" in status(HYPRSUNSET_ICON_MODE="blue")["text"]
        assert state.read_text() == "on\n"
        run("toggle")
        assert state.read_text() == "off\n" and status()["class"] == "off"
        assert (home / "starts").read_text() == "started\n"

        (home / "reject").touch()
        run("toggle", 1)
        assert state.read_text() == "off\n" and status()["class"] == "off"
        (home / "reject").unlink()
        state.write_text("on\n")
        run("init")
        assert status()["class"] == "on"
        (home / "identity").write_text("nonsense\n")
        assert status()["class"] == "unavailable"
        run("toggle", 1)
        assert state.read_text() == "on\n"
        assert (home / "notifications").read_text().splitlines() == [
            "-u low Hyprsunset: Enabled 4500K", "-u low Hyprsunset: Disabled",
        ]
        assert provider_socket.is_socket()
print("PASS: inactive and unavailable status, existing-provider guard, owned start, IPC readback, OFF, failed write, init, icons and notification scope")
PY
