#!/usr/bin/env bash
set -euo pipefail

# Hyprsunset 0.4+ manual toggle and Waybar JSON status.
TARGET_TEMP=${HYPRSUNSET_TEMP:-4500}
ICON_MODE=${HYPRSUNSET_ICON_MODE:-sunset}
STATE_FILE="$HOME/.cache/.hyprsunset_state"
SIGNATURE=${HYPRLAND_INSTANCE_SIGNATURE:-}
SESSION_DIR="${XDG_RUNTIME_DIR:-/run/user/$UID}/hypr/$SIGNATURE"
PROVIDER_SOCKET="$SESSION_DIR/.hyprsunset.sock"

fail() {
  printf 'Hyprsunset: %s\n' "$*" >&2
  exit 1
}

in_session() {
  [[ "$SIGNATURE" =~ ^[[:alnum:]_-]+$ && -n ${WAYLAND_DISPLAY:-} &&
    -S "$SESSION_DIR/.socket.sock" ]]
}

valid_temperature() {
  [[ "$1" =~ ^[1-9][0-9]{3,4}$ ]] && (( $1 <= 20000 ))
}

ipc() {
  timeout 2s hyprctl hyprsunset "$@"
}

read_identity() {
  local reply
  reply=$(ipc identity get) || return 1
  [[ "$reply" == true || "$reply" == false ]] || return 1
  printf '%s\n' "$reply"
}

status() {
  local identity temperature icon=☀ class=off tip='Night light off' size=16
  if ! in_session; then
    class=unavailable tip='Night light unavailable outside Hyprland'
  elif [[ -S "$PROVIDER_SOCKET" ]]; then
    if ! identity=$(read_identity 2>/dev/null); then
      class=unavailable tip='Night light provider did not answer'
    elif [[ "$identity" == false ]]; then
      if temperature=$(ipc temperature 2>/dev/null) && valid_temperature "$temperature"; then
        class=on tip="Night light on @ ${temperature}K" size=18
        [[ "$ICON_MODE" != sunset ]] || icon=🌇
      else
        class=unavailable tip='Night light provider did not report a temperature'
      fi
    fi
  fi
  printf '{"text":"<span size=\x27%spt\x27>%s</span>","class":"%s","tooltip":"%s"}\n' "$size" "$icon" "$class" "$tip"
}

start_provider() {
  local provider_pid attempt rc manual_dir
  command -v hyprsunset >/dev/null || fail 'hyprsunset is missing'
  if pgrep -u "$UID" -x hyprsunset >/dev/null; then
    fail 'a provider is already running without IPC for this session'
  else
    rc=$?
    [[ $rc == 1 ]] || fail 'could not check for an existing provider'
  fi

  # v0.4.0 does not consume the argument to --config. Give the
  # provider a private XDG config root containing no scheduled profiles.
  manual_dir=$(mktemp -d "$SESSION_DIR/.hyprsunset-manual.XXXXXX") ||
    fail 'could not create a private config directory'
  mkdir -- "$manual_dir/hypr" &&
    printf '%s\n' '# Manual mode. No scheduled profiles.' > "$manual_dir/hypr/hyprsunset.conf" ||
    fail 'could not write the manual config'
  XDG_CONFIG_HOME="$manual_dir" nohup hyprsunset --identity </dev/null >"$manual_dir/startup.log" 2>&1 9>&- &
  provider_pid=$!
  for ((attempt = 0; attempt < 30; attempt++)); do
    [[ ! -S "$PROVIDER_SOCKET" ]] || return 0
    kill -0 "$provider_pid" 2>/dev/null || break
    sleep 0.1
  done
  if ! kill -0 "$provider_pid" 2>/dev/null; then
    rc=0
    wait "$provider_pid" || rc=$?
    printf 'Hyprsunset: provider exited with status %s\n' "$rc" >&2
  fi
  tail -n 12 -- "$manual_dir/startup.log" >&2
  fail "provider did not open its current-session socket; log: $manual_dir/startup.log"
}

save_preference() (
  local pending
  umask 077
  mkdir -p -- "${STATE_FILE%/*}" || exit 1
  pending=$(mktemp -- "$STATE_FILE.XXXXXX") || exit 1
  trap 'rm -f -- "$pending"' EXIT
  printf '%s\n' "$1" > "$pending" || exit 1
  mv -fT -- "$pending" "$STATE_FILE"
)

wants_restore() {
  [[ -f "$STATE_FILE" && $(<"$STATE_FILE") == on ]]
}

change() {
  local action=$1 identity reply temperature next
  if [[ "$action" == init ]] && ! wants_restore; then
    return 0
  fi
  in_session || fail 'run this from the current Hyprland session'
  command -v hyprctl >/dev/null || fail 'hyprctl is missing'
  exec 9>"$SESSION_DIR/.hyprsunset-toggle.lock"
  flock -w 4 9 || fail 'another night light change is still running'

  if [[ "$action" == init ]] && ! wants_restore; then
    return 0
  fi
  if [[ ! -S "$PROVIDER_SOCKET" ]]; then
    valid_temperature "$TARGET_TEMP" || fail 'temperature must be an integer from 1000 to 20000 K'
    start_provider
  fi
  identity=$(read_identity) || fail 'could not read provider identity'
  if [[ "$action" == toggle && "$identity" == false ]]; then
    reply=$(ipc identity) && [[ "$reply" == ok && $(read_identity) == true ]] ||
      fail 'identity reset could not be verified'
    next=off
  else
    valid_temperature "$TARGET_TEMP" || fail 'temperature must be an integer from 1000 to 20000 K'
    reply=$(ipc temperature "$TARGET_TEMP") && [[ "$reply" == ok && $(read_identity) == false ]] &&
      temperature=$(ipc temperature) && [[ "$temperature" == "$TARGET_TEMP" ]] ||
      fail 'temperature change could not be verified'
    next=on
  fi
  save_preference "$next" || fail 'live change verified, but the login preference could not be saved'
  if [[ "$action" == toggle ]] && command -v notify-send >/dev/null; then
    if [[ "$next" == on ]]; then
      timeout 2s notify-send -u low 'Hyprsunset: Enabled' "${TARGET_TEMP}K" || true
    else
      timeout 2s notify-send -u low 'Hyprsunset: Disabled' || true
    fi
  fi
}

case "${1:-}" in
  status) status ;;
  toggle|init) change "$1" ;;
  *) printf 'Usage: %s [toggle|status|init]\n' "$0" >&2; exit 2 ;;
esac
