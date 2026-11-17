#!/usr/bin/env bash
# Toggle the explicitly configured touchpad through the loaded Lua profile.
set -Eeuo pipefail

if (($# > 1)); then printf '%s\n' 'Usage: TouchPad.sh [--toggle|--enable|--disable]' >&2; exit 2; fi
case "${1-}" in
    -h|--help)
        printf '%s\n' 'Usage: TouchPad.sh [--toggle|--enable|--disable]' \
            'Common commands:' \
            '  TouchPad.sh            Toggle the configured touchpad (also used by the hardware key).' \
            '  TouchPad.sh --enable   Request enabling it.' \
            '  TouchPad.sh --disable  Request disabling it.' \
            'Configure Touchpad_Device in UserConfigs/Laptops.lua; an empty device is inactive.' \
            'TOUCHPAD_DEVICE can select an explicit pointer. Legacy device:NAME:enabled overrides remain supported.' \
            'Acknowledgement confirms a request, not measured hardware state.'
        exit 0 ;;
esac

feedback() {
    if command -v notify-send >/dev/null && command -v timeout >/dev/null; then
        local icon=input-touchpad
        [[ ! -f "$HOME/.config/swaync/images/ja.png" ]] || icon="$HOME/.config/swaync/images/ja.png"
        timeout --kill-after=1s 5s notify-send -u low -i "$icon" 'Touchpad' "$1" >/dev/null 2>&1 || true
    fi
}

request_touchpad() {
    local action=$1 result=0
    if ! command -v python3 >/dev/null; then printf '%s\n' 'Touchpad requires python3.' >&2; feedback 'Touchpad requires python3.'; return 127; fi
    python3 - "$action" <<'PY' || result=$?
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

action = sys.argv[1]
name = os.environ.get('TOUCHPAD_DEVICE', '')
keyword = os.environ.get('TOUCHPAD_KEYWORD', '')
failure_code = 1


def lua_string(value):
    return '"' + ''.join('\\%03d' % byte for byte in value.encode()) + '"'


def profile_source():
    path = Path.home() / '.config/hypr/UserConfigs/Laptops.lua'
    try:
        fd = os.open(path.resolve(strict=True), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid() or before.st_size > 16384:
                return 'nil'
            raw = stream.read(16385)
            after = os.fstat(stream.fileno())
        if len(raw) > 16384 or (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            return 'nil'
        return lua_string(raw.decode('utf-8-sig'))
    except (OSError, UnicodeError):
        return 'nil'


try:
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,240}', signature):
        raise ValueError('Current Hyprland instance is not set')
    if keyword:
        if not keyword.startswith('device:') or not keyword.endswith(':enabled'):
            raise ValueError('Legacy override must be device:NAME:enabled')
        legacy_name = keyword[len('device:'):-len(':enabled')]
        if name and name != legacy_name:
            raise ValueError('Conflicting explicit touchpad device overrides')
        name = legacy_name
        if not name:
            raise ValueError('Legacy device override is empty')
    if len(name.encode()) > 240 or any(ord(c) < 32 for c in name):
        raise ValueError('Invalid explicit device name')
    argument = lua_string(name) if name else 'nil'
    module = lua_string(str(Path.home() / '.config/hypr/configs/TouchpadControl.lua'))
    expression = ('local control = _G.__4ndr0666_touchpad_control_v1; '
                  'if type(control) ~= "function" then '
                  'local provider = assert(loadfile(' + module + '))(); '
                  'control = provider.register(); end; '
                  'control(' + lua_string(action) + ', ' + argument + ', ' + profile_source() + ')')
    command = ['hyprctl', '-i', signature, 'eval', expression]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=5)
    if result.returncode:
        failure_code = result.returncode if result.returncode > 0 else 128 - result.returncode
    if result.returncode or result.stdout.strip() != 'ok':
        raise ValueError(json.dumps(dict(exit=result.returncode, reply=result.stdout, stderr=result.stderr)))
    if result.stderr:
        print(json.dumps(dict(provider_warning=result.stderr)), file=sys.stderr)
    print(json.dumps(dict(status='REQUEST_ACCEPTED', action=action)))
except subprocess.TimeoutExpired as error:
    print('Touchpad request timed out; acknowledgement unavailable.', file=sys.stderr)
    raise SystemExit(124)
except FileNotFoundError as error:
    print('Touchpad provider is missing: ' + json.dumps(str(error)), file=sys.stderr)
    raise SystemExit(127)
except (OSError, ValueError, subprocess.SubprocessError) as error:
    print('Touchpad request not acknowledged: ' + json.dumps(str(error)), file=sys.stderr)
    raise SystemExit(failure_code)
PY
    if ((result == 0)); then feedback "Touchpad $action requested."
    else feedback 'Touchpad request was not acknowledged; see terminal output.'; fi
    return "$result"
}

enable_touchpad() { request_touchpad enable; }
disable_touchpad() { request_touchpad disable; }

case "${1-}" in
    ''|--toggle) request_touchpad toggle ;;
    --enable|--on) enable_touchpad ;;
    --disable|--off) disable_touchpad ;;
    *) printf '%s\n' 'Usage: TouchPad.sh [--toggle|--enable|--disable]' >&2; exit 2 ;;
esac
