#!/usr/bin/env bash
# /* ----  https://github.com/JaKooLit / 4ndr0666  ---- */
# Rofi wallpaper picker (Super+W), preserving the selected file's exact identity.
# WALLPAPER_PREPARE_IMAGE_V1: compatible noninteractive session controller.
set -Eeuo pipefail

wallDIR="$HOME/Wallpapers"
SCRIPTSDIR="$HOME/.config/hypr/scripts"
rofi_theme="$HOME/.config/rofi/config-wallpaper.rasi"
AWWW_PARAMS=(--transition-fps 60 --transition-type any --transition-duration 2 --transition-bezier .43,1.19,1,.4)
scan_file=''
cleanup() {
    [[ -z "$scan_file" ]] || rm -f -- "$scan_file"
}
trap cleanup EXIT

# Shared by the image callers. PIDfds prevent a reused PID receiving a signal;
# compositor signature, display and UID prevent crossing into another session.
kill_wallpaper_for_video() {
    local owner_result=0
    python3 - <<'PY_OWNER' || owner_result=$?
import contextlib
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import time

NAMES = {'mpvpaper', 'swaybg', 'hyprpaper'}


def current_context():
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    display = os.environ.get('WAYLAND_DISPLAY', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,240}', signature) or not display or any(ord(c) < 32 for c in display):
        raise ValueError('Current Hyprland signature/display is required; no wallpaper clients were signalled')
    return signature.encode(), display.encode()


def matches_player(directory, context):
    try:
        if directory.stat().st_uid != os.getuid() or (directory/'comm').read_bytes().removesuffix(b'\n').decode('ascii', 'replace') not in NAMES:
            return False
        with (directory/'environ').open('rb') as stream:
            raw = stream.read(262145)
        if len(raw) > 262144:
            raise ValueError('Wallpaper client environment exceeds the inspection limit')
        env = {}
        for item in raw.split(b'\0'):
            if b'=' not in item:
                continue
            key, value = item.split(b'=', 1)
            if key not in (b'HYPRLAND_INSTANCE_SIGNATURE', b'WAYLAND_DISPLAY'):
                continue
            if key in env:
                raise ValueError('Wallpaper client has ambiguous session metadata')
            env[key] = value
        return (env.get(b'HYPRLAND_INSTANCE_SIGNATURE'), env.get(b'WAYLAND_DISPLAY')) == context
    except (FileNotFoundError, ProcessLookupError):
        return False


def session_players():
    context = current_context()
    return [int(p.name) for p in Path('/proc').iterdir() if p.name.isdigit() and matches_player(p, context)]


def service_main_pids(pid, cache, root=Path('/proc')):
    # A player launched by a service keeps that service's lifecycle owner.
    # Query both managers because root/user units can share the same short name.
    units = {part for line in (root/str(pid)/'cgroup').read_text().splitlines()
             for part in line.split(':', 2)[-1].split('/') if part.endswith('.service')}
    result = set()
    for unit in units:
        if unit not in cache:
            owners = set()
            verified = False
            for scope in (['--user'], []):
                env = dict(os.environ)
                if not env.get('DBUS_SESSION_BUS_ADDRESS') or 'autolaunch:' in env['DBUS_SESSION_BUS_ADDRESS']:
                    env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + env.get('XDG_RUNTIME_DIR', '/run/user/'+str(os.getuid())) + '/bus'
                p = subprocess.run(['systemctl', *scope, 'show', '--no-pager', '--property=MainPID', '--property=LoadState', '--', unit], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=2, env=env)
                fields = dict(line.split('=', 1) for line in p.stdout.splitlines() if '=' in line)
                if p.returncode == 0 and fields.get('LoadState') == 'loaded' and fields.get('MainPID', '').isdigit():
                    verified = True
                    owners.add(int(fields['MainPID']))
            if not verified:
                raise ValueError('Could not verify the service lifecycle owner; no wallpaper client was signalled')
            cache[unit] = owners
        result.update(cache[unit])
    return result


def stop_players():
    players = session_players()
    if not players:
        return
    if not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise ValueError('This Python/kernel lacks PIDfd support; no wallpaper clients were signalled')
    with contextlib.ExitStack() as stack:
        targets = []
        service_cache = {}
        for pid in players:
            try:
                fd = os.pidfd_open(pid, 0)
            except ProcessLookupError:
                continue
            stack.callback(os.close, fd)
            # Recheck context after pinning the process identity in the kernel.
            if matches_player(Path('/proc')/str(pid), current_context()):
                try:
                    owners = service_main_pids(pid, service_cache)
                except ProcessLookupError:
                    continue
                except FileNotFoundError:
                    if not Path('/proc', str(pid)).exists():
                        continue
                    raise
                if pid in owners:
                    raise ValueError('A service owns this wallpaper player; its lifecycle was preserved')
                targets.append(fd)
        for fd in targets:
            try:
                signal.pidfd_send_signal(fd, signal.SIGTERM, None, 0)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 2
        for fd in targets:
            poll = select.poll(); poll.register(fd, select.POLLIN)
            if not poll.poll(max(0, int((deadline-time.monotonic())*1000))):
                raise ValueError('Wallpaper client did not stop; no replacement was started')
        if session_players():
            raise ValueError('A wallpaper owner restarted its client; no replacement was started')


if __name__ == '__main__':
    try:
        stop_players()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Wallpaper transition stopped: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
PY_OWNER
    if ((owner_result)); then feedback 'Wallpaper transition stopped; the replacement was not started.'; fi
    return "$owner_result"
}
kill_wallpaper_for_image() { kill_wallpaper_for_video; }

feedback() {
    if command -v notify-send >/dev/null; then
        timeout --kill-after=1s 5s notify-send -u low 'Wallpaper' "$1" >/dev/null 2>&1 || true
    fi
}

# Cache keys include the full path and file identity, avoiding duplicate-basename
# collisions and stale thumbnails. Failed/missing preview tools remain optional.
preview() (
    local path="$1" budget="$2" key extension cache preview_tmp=''
    trap '[[ -z "$preview_tmp" ]] || rm -f -- "$preview_tmp"' EXIT
    extension=${path##*.};extension=${extension,,}
    case "$extension" in
        gif|mp4|mkv|mov|webm)
            key="$( { printf '%s\0' "$path"; stat -Lc '%d:%i:%s:%Y:%y' -- "$path"; } | sha256sum)";key=${key%% *}
            cache="$HOME/.cache/4ndr0666-wallpaper/$key.png"
            mkdir -p -- "$(dirname -- "$cache")"
            if [[ ! -s "$cache" ]] && ((budget > 0)); then
                preview_tmp="$(mktemp "$(dirname -- "$cache")/.preview.XXXXXX.png")"
                if [[ "$extension" == gif ]] && command -v magick >/dev/null; then
                    if timeout --kill-after=1s "${budget}s" magick "${path}[0]" -thumbnail 320x180 "$preview_tmp" 2>/dev/null && [[ -s "$preview_tmp" ]]; then mv -f -- "$preview_tmp" "$cache"; fi
                elif [[ "$extension" != gif ]] && command -v ffmpeg >/dev/null; then
                    if timeout --kill-after=1s "${budget}s" ffmpeg -nostdin -v error -y -ss 00:00:01.000 -i "$path" -frames:v 1 "$preview_tmp" 2>/dev/null && [[ -s "$preview_tmp" ]]; then mv -f -- "$preview_tmp" "$cache"; fi
                fi
                rm -f -- "$preview_tmp";preview_tmp=''
            fi
            if [[ -s "$cache" ]]; then printf '%s' "$cache"; else printf '%s' 'image-x-generic'; fi ;;
        *) printf '%s' "$path" ;;
    esac
)

menu() {
    local path label icon preview_end=$((SECONDS+5))
    printf '. random\0icon\x1f%s\n' "$(preview "$RANDOM_PIC" "$((preview_end-SECONDS))")"
    for path in "${PICS[@]}"; do
        label=${path#"$wallDIR/"}
        icon="$(preview "$path" "$((preview_end-SECONDS))")"
        printf '%s\0icon\x1f%s\n' "$label" "$icon"
    done
}

apply_image_wallpaper() {
    local image_path="$1"
    shift
    # Confirm the established awww owner before changing any competing client.
    timeout --kill-after=1s 5s awww query >/dev/null
    kill_wallpaper_for_image
    timeout --kill-after=1s 10s awww img "$@" "$image_path" "${AWWW_PARAMS[@]}"
    "$SCRIPTSDIR/WallustAwww.sh" "$image_path"
    "$SCRIPTSDIR/Refresh.sh"
}

apply_video_wallpaper() {
    local video_path="$1" pid rc=0 video_log
    command -v mpvpaper >/dev/null || { printf '%s\n' 'mpvpaper is unavailable; no wallpaper owner was stopped.' >&2; return 127; }
    [[ -n "${XDG_RUNTIME_DIR-}" && -d "$XDG_RUNTIME_DIR" && ! -L "$XDG_RUNTIME_DIR" && "$(stat -c '%u:%a' -- "$XDG_RUNTIME_DIR")" == "$(id -u):700" ]] || {
        printf '%s\n' 'A private owned XDG_RUNTIME_DIR is required for video diagnostics.' >&2; return 1;
    }
    video_log="$(mktemp "$XDG_RUNTIME_DIR/4ndr0666-wallpaper-video.XXXXXX.log")"
    kill_wallpaper_for_video
    # Retain the existing all-display, muted looping video behavior.
    mpvpaper '*' -o 'load-scripts=no no-audio --loop' "$video_path" </dev/null >"$video_log" 2>&1 &
    pid=$!
    sleep 0.15
    if ! jobs -pr | grep -Fxq "$pid"; then
        wait "$pid" || rc=$?
        printf 'Video wallpaper player exited during startup (status %s); log: %s\n' "$rc" "$video_log" >&2
        feedback 'Video wallpaper player did not start.'
        return 1
    fi
    printf 'Video wallpaper client started (pid %s); log: %s. Rendering is not measured by this startup check.\n' "$pid" "$video_log"
}

main() {
    local monitor choice rc=0 path
    [[ -d "$wallDIR" ]] || { printf 'Wallpaper directory is missing: %s\n' "$wallDIR" >&2; return 1; }
    [[ -f "$rofi_theme" ]] || { printf 'Wallpaper Rofi theme is missing: %s\n' "$rofi_theme" >&2; return 1; }
    scan_file="$(mktemp)"
    find -L "$wallDIR" -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.gif' -o -iname '*.bmp' -o -iname '*.tiff' -o -iname '*.webp' -o -iname '*.mp4' -o -iname '*.mkv' -o -iname '*.mov' -o -iname '*.webm' \) -print0 >"$scan_file"
    LC_ALL=C sort -z -o "$scan_file" -- "$scan_file"
    mapfile -d '' -t PICS < "$scan_file"
    local valid=()
    for path in "${PICS[@]}"; do
        # Rofi's row protocol reserves these bytes; never map an injected row.
        if [[ "$path" != *$'\n'* ]] && ! LC_ALL=C grep -q '[[:cntrl:]]' <<<"$path"; then valid+=("$path"); else printf 'Skipped unsupported control characters in wallpaper filename.\n' >&2; fi
    done
    PICS=("${valid[@]}")
    ((${#PICS[@]})) || { feedback 'No supported wallpapers found.'; printf '%s\n' 'No supported wallpapers found.' >&2; return 1; }
    RANDOM_PIC=${PICS[RANDOM % ${#PICS[@]}]}
    monitor="$(timeout --kill-after=1s 5s hyprctl monitors -j | jq -er '[.[] | select(.focused == true and .disabled != true)] | if length == 1 and .[0].height > 0 and .[0].scale > 0 then .[0] else error("Expected one focused output with valid geometry") end')"
    focused_monitor="$(jq -er '.name | select(type == "string" and length > 0)' <<<"$monitor")"
    local adjusted_icon_size rofi_override
    adjusted_icon_size="$(jq -er '(.height*3/(.scale*150)*10|floor)/10 | if . < 15 then 20 elif . > 25 then 25 else . end' <<<"$monitor")"
    rofi_override="element-icon{size:${adjusted_icon_size}%;}"
    choice="$(menu | rofi -i -dmenu -no-custom -format i -config "$rofi_theme" -theme-str "$rofi_override")" || rc=$?
    ((rc == 0 || rc == 1)) || return "$rc"
    ((rc == 0)) || return 0
    [[ -n "$choice" ]] || return 0
    [[ "$choice" =~ ^(0|[1-9][0-9]{0,8})$ ]] && ((choice <= ${#PICS[@]})) || { printf '%s\n' 'Invalid wallpaper row index.' >&2; return 1; }
    if ((choice == 0)); then path=$RANDOM_PIC; else path=${PICS[choice-1]}; fi
    [[ -f "$path" ]] || { printf '%s\n' 'Selected wallpaper disappeared; nothing was applied.' >&2; return 1; }
    case "${path,,}" in *.mp4|*.mkv|*.mov|*.webm) apply_video_wallpaper "$path" ;; *) apply_image_wallpaper "$path" -o "$focused_monitor" ;; esac
}

set_external_image() {
    local image_path mime link="$wallDIR/bg"
    image_path="$(realpath -e -- "$1")"
    [[ -f "$image_path" ]] || { printf '%s\n' 'Expected an existing image file.' >&2; return 1; }
    mime="$(file --brief --mime-type -- "$image_path")"
    [[ "$mime" == image/* ]] || { printf '%s\n' 'Expected an image file.' >&2; return 1; }
    if [[ "$2" == --remember-image && -e "$link" && ! -L "$link" ]]; then
        printf 'Preserved wallpaper link destination: %s\n' "$link" >&2
        return 1
    fi
    apply_image_wallpaper "$image_path"
    if [[ "$2" == --remember-image ]]; then
        mkdir -p -- "$wallDIR"
        if [[ -L "$link" ]]; then
            ln -sfnT -- "$image_path" "$link"
        else
            ln -sT -- "$image_path" "$link"
        fi
    fi
}

case "${1-}" in
    -h|--help) printf '%s\n' 'Usage: WallpaperSelect.sh' 'Common command:' '  WallpaperSelect.sh   Open the image/video wallpaper chooser (Super+W).' '  WallpaperSelect.sh --set-image PATH   Apply an image on all outputs and refresh Wallust.' 'Other image helpers use --prepare-image internally to share current-session ownership checks.' ;;
    --set-image|--remember-image) (($# == 2)) || exit 2; set_external_image "$2" "$1" ;;
    --prepare-image) (($# == 1)) || exit 2; kill_wallpaper_for_image ;;
    '') main ;;
    *) printf '%s\n' 'Usage: WallpaperSelect.sh' >&2; exit 2 ;;
esac
