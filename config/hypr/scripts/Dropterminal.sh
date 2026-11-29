#!/usr/bin/env bash
# Hyprland Lua dropdown terminal — session-scoped, serialized, recoverable.
# Usage: Dropterminal.sh [--preload] [-d] <terminal command> [args...]
set -Eeuo pipefail
DEBUG=false
PRELOAD=false
while (( $# )); do
  case $1 in
    --preload) PRELOAD=true; shift ;;
    -h|--help)
      printf '%s\n' 'Dropterminal.sh kitty                  Show or hide the dropdown' \
        'Dropterminal.sh --preload kitty        Start hidden, once per session' \
        'Dropterminal.sh -d kitty -e zsh        Toggle with diagnostics'
      exit 0
      ;;
    -d) DEBUG=true; shift ;;
    --) shift; break ;;
    *) break ;;
  esac
done
(( $# )) || { printf 'Usage: %s [--preload] [-d] <terminal command> [args...]\n' "$0" >&2; exit 2; }
if (( $# == 1 )); then CMD=$1; else printf -v CMD '%q ' "$@"; CMD=${CMD% }; fi
[[ -n $CMD ]] || exit 2
SPECIAL_WS='special:scratchpad'
WIDTH_PERCENT=65
HEIGHT_PERCENT=65
Y_PERCENT=10
SLIDE_STEPS=12
ANIMATION_DURATION=240
SPAWN_TIMEOUT=8
log() { [[ $DEBUG == true ]] && printf '[dropdown] %s\n' "$*" >&2 || :; }
die() { printf '[dropdown] ERROR: %s\n' "$*" >&2; exit 1; }
for bin in hyprctl jq flock awk grep mktemp; do command -v "$bin" >/dev/null || die "Missing $bin"; done
SESSION=${HYPRLAND_INSTANCE_SIGNATURE:-}
[[ $SESSION =~ ^[A-Za-z0-9_-]{1,128}$ ]] || die 'Invalid or missing HYPRLAND_INSTANCE_SIGNATURE'
BASE=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
[[ -d $BASE && -O $BASE && ! -L $BASE ]] || die "Unsafe runtime base: $BASE"
DIR="$BASE/dropterminal-$SESSION"
(umask 077; mkdir -p -- "$DIR") || die 'Cannot create state directory'
[[ -d $DIR && -O $DIR && ! -L $DIR ]] || die "Unsafe state directory: $DIR"
OWNER="$DIR/owner"
LOCK="$DIR/lock"
[[ ! -L $LOCK && ( ! -e $LOCK || ( -f $LOCK && -O $LOCK ) ) ]] || die 'Unsafe lock path'
exec 9>>"$LOCK"
flock -x -w "$((SPAWN_TIMEOUT + 3))" 9 || die 'Lock failed'
quote() { local s=$1; s=${s//\\/\\\\}; s=${s//\"/\\\"}; s=${s//$'\n'/\\n}; s=${s//$'\r'/\\r}; s=${s//$'\t'/\\t}; printf '"%s"' "$s"; }
run() {
  local output
  if ! output=$(hyprctl dispatch "$1" 2>&1); then log "$output"; return 1; fi
  if [[ ${output,,} == *'error:'* || ${output,,} == *'invalid dispatcher'* ]]; then log "$output"; return 1; fi
  log "dispatch $1"
}
clients() { hyprctl clients -j; }
client() { clients | jq -ce --arg a "$1" '.[] | select(.address == $a)'; }
workspace() { jq -r '.workspace.name // empty' <<<"$1"; }
# Re-query after every transition. Hyprland may expose pinned as bool or integer.
pinned() { jq -e '(.pinned == true) or (.pinned == 1)' <<<"$1" >/dev/null; }
floating() { jq -e '(.floating == true) or (.floating == 1)' <<<"$1" >/dev/null; }
ensure_pin() {
  local addr=$1 want=$2 info
  info=$(client "$addr") || return 1
  if pinned "$info"; then [[ $want == true ]] && return 0; else [[ $want == false ]] && return 0; fi
  run "hl.dsp.window.pin({ window = $(quote "address:$addr") })" || return 1
  info=$(client "$addr") || return 1
  if pinned "$info"; then [[ $want == true ]]; else [[ $want == false ]]; fi
}
ensure_float() {
  local addr=$1 info
  info=$(client "$addr") || return 1
  floating "$info" && return 0
  run "hl.dsp.window.float({ action = \"set\", window = $(quote "address:$addr") })" || return 1
  info=$(client "$addr") || return 1
  floating "$info"
}
move() { run "hl.dsp.window.move({ x = $2, y = $3, relative = false, window = $(quote "address:$1") })"; }
resize() { run "hl.dsp.window.resize({ x = $2, y = $3, relative = false, window = $(quote "address:$1") })"; }
move_ws() { run "hl.dsp.window.move({ workspace = $(quote "$2"), follow = false, window = $(quote "address:$1") })"; }
focus() { run "hl.dsp.focus({ window = $(quote "address:$1") })"; }
geometry() {
  local raw
  raw=$(hyprctl monitors -j | jq -er '[.[] | select(.focused == true)] | if length == 1 then .[0] | [.x,.y,.width,.height,.scale,.name] | @tsv else error("no focused monitor") end') || return 1
  awk -v wp="$WIDTH_PERCENT" -v hp="$HEIGHT_PERCENT" -v yp="$Y_PERCENT" '
    BEGIN { FS="\t" }
    NF==6 && $3>0 && $4>0 && $5>0 {
      lw=int($3/$5); lh=int($4/$5); w=int(lw*wp/100); h=int(lh*hp/100);
      if (w<1 || h<1) exit 1;
      printf "%d %d %d %d %s\n", int($1+(lw-w)/2), int($2+lh*yp/100), w,h,$6;
      ok=1
    }
    END { if (!ok) exit 1 }
  ' <<<"$raw"
}
# Show stages inside the hidden scratchpad before making the window visible.
# Hide animates out and restores the prior visible position if the move fails.
slide() {
  local addr=$1 x=$2 from=$3 to=$4 i y delay
  delay=$(awk -v n="$SLIDE_STEPS" -v ms="$ANIMATION_DURATION" 'BEGIN {printf "%.3f", ms/(n*1000)}')
  for ((i=1;i<=SLIDE_STEPS;i++)); do
    y=$(awk -v a="$from" -v b="$to" -v i="$i" -v n="$SLIDE_STEPS" '
      BEGIN {t=i/n; e=1-(1-t)^3; printf "%.0f", a+(b-a)*e}')
    move "$addr" "$x" "$y" || return 1
    (( i == SLIDE_STEPS )) || sleep "$delay"
  done
}

# A freshly visible workspace may need one compositor frame before animation.
settle_frame() { sleep 0.02; }

# Match both the client PID and its per-launch marker. A recycled address
# or a process inherited from a previous launch cannot claim ownership.
owns_process() {
  local pid=$1 token=$2
  [[ $pid =~ ^[1-9][0-9]*$ && -O /proc/$pid/environ ]] &&
    grep -zFqx -- "HYPR_DROPTERMINAL_TOKEN=$token" "/proc/$pid/environ" 2>/dev/null
}

read_addr() {
  local addr pid token extra info
  [[ -e $OWNER ]] || return 0
  IFS=' ' read -r addr pid token extra <"$OWNER" || return 1
  [[ $addr =~ ^0x[0-9a-fA-F]+$ && $token =~ ^[0-9a-f-]{36}$ && -z $extra ]] || return 1
  info=$(clients | jq -er --arg addr "$addr" '[.[] | select(.address == $addr)] |
    if length == 0 then "" elif length == 1 then .[0].pid | tostring else error("duplicate address") end') || return 1
  [[ $info == "$pid" ]] && owns_process "$pid" "$token" && printf '%s' "$addr"
  return 0
}

find_spawned() {
  local token=$1 entries addr pid selected=''
  entries=$(clients | jq -er --arg ws "$SPECIAL_WS" '[.[] | select(.workspace.name == $ws and
    (.address | type) == "string" and (.pid | type) == "number") |
    [.address,.pid] | @tsv] | join("\n")') || return 1
  while IFS=$'\t' read -r addr pid; do
    [[ $addr =~ ^0x[0-9a-fA-F]+$ ]] && owns_process "$pid" "$token" || continue
    if [[ -n $selected ]]; then
      printf '%s\n' 'Multiple owned dropdown clients' >&2
      return 1
    fi
    selected="$addr $pid"
  done <<<"$entries"
  printf '%s' "$selected"
}

write_addr() {
  local identity=$1 token=$2 temp
  temp=$(mktemp "$DIR/owner.XXXXXX") || return 1
  if ! printf '%s %s\n' "$identity" "$token" >"$temp" || ! mv -fT -- "$temp" "$OWNER"; then
    rm -f -- "$temp"
    return 1
  fi
}
# Check workspace after asynchronous Hyprland dispatch; do not assume it moved.
await_ws() {
  local addr=$1 target=$2 i info
  for ((i=0;i<30;i++)); do
    info=$(client "$addr") || return 1
    [[ $(workspace "$info") == "$target" ]] && return 0
    sleep 0.05
  done
  return 1
}
show() {
  local addr=$1 geo x y w h mon ws name start_y info
  geo=$(geometry) || die 'Cannot calculate focused monitor geometry'
  read -r x y w h mon <<<"$geo"
  ws=$(hyprctl activeworkspace -j | jq -er '.id') || die 'Cannot identify active workspace'
  name=$(hyprctl activeworkspace -j | jq -er '.name') || die 'Cannot identify active workspace name'
  [[ $ws =~ ^[0-9]+$ && $ws -gt 0 ]] || die "Invalid workspace: $ws"
  start_y=$((y-h-50))
  info=$(client "$addr") || die 'Stored terminal vanished'
  ensure_pin "$addr" false || die 'Cannot unpin before show'
  ensure_float "$addr" || die 'Cannot float terminal'
  # Prepare geometry off-screen *before* entering the visible workspace.
  resize "$addr" "$w" "$h" || die 'Cannot pre-size hidden terminal'
  move "$addr" "$x" "$start_y" || die 'Cannot stage hidden terminal'
  move_ws "$addr" "$ws" || die 'Cannot move terminal to current workspace'
  await_ws "$addr" "$name" || die 'Terminal did not enter active workspace'
  settle_frame
  if ! slide "$addr" "$x" "$start_y" "$y"; then
    move "$addr" "$x" "$y" || :
    die 'Show animation failed; attempted onscreen recovery'
  fi
  ensure_pin "$addr" true || die 'Cannot pin terminal'
  # Only correct geometry if the compositor actually changed it.
  info=$(client "$addr") || die 'Terminal vanished after pinning'
  if ! jq -e --argjson w "$w" --argjson h "$h" '.size == [$w,$h]' <<<"$info" >/dev/null; then
    resize "$addr" "$w" "$h" || die 'Cannot restore terminal size after pinning'
  fi
  focus "$addr" || die 'Cannot focus terminal'
  log "shown $addr ${w}x${h} on $mon"
}
hide() {
  local addr=$1 info ws geo x y w h mon sx sy sw sh end_y
  info=$(client "$addr") || die 'Terminal vanished before hide'
  ws=$(workspace "$info")
  [[ $ws != "$SPECIAL_WS" ]] || return 0
  geo=$(geometry) || die 'Cannot calculate hide geometry'
  read -r x y w h mon <<<"$geo"
  # Use the window's current geometry to avoid an initial position jump.
  read -r sx sy sw sh < <(jq -r '[.at[0],.at[1],.size[0],.size[1]] | @tsv' <<<"$info")
  [[ $sx =~ ^-?[0-9]+$ && $sy =~ ^-?[0-9]+$ && $sh =~ ^[0-9]+$ ]] || die 'Invalid window geometry'
  end_y=$((sy-sh-50))
  ensure_pin "$addr" false || die 'Cannot unpin terminal'
  # Slide out while visible, then hide; no invisible repositioning flash.
  if ! slide "$addr" "$sx" "$sy" "$end_y"; then
    move "$addr" "$sx" "$sy" || :
    ensure_pin "$addr" true || :
    die 'Hide animation failed; restored visible position'
  fi
  if ! move_ws "$addr" "$SPECIAL_WS" || ! await_ws "$addr" "$SPECIAL_WS"; then
    move "$addr" "$sx" "$sy" || :
    ensure_pin "$addr" true || :
    die 'Hide transition failed; attempted onscreen recovery'
  fi
  log "hidden $addr in $SPECIAL_WS"
}

spawn() {
  local identity='' token geo x y w h mon i
  geo=$(geometry) || die 'Cannot calculate spawn geometry'
  read -r x y w h mon <<<"$geo"
  read -r token </proc/sys/kernel/random/uuid || die 'Cannot generate terminal identity'
  [[ $token =~ ^[0-9a-f-]{36}$ ]] || die 'Invalid launch marker'
  local command="export HYPR_DROPTERMINAL_TOKEN=$token; $CMD"
  run "hl.dsp.exec_cmd($(quote "$command"), { float = true, size = { $w, $h }, workspace = $(quote "$SPECIAL_WS silent") })" || die 'Spawn dispatcher failed'
  for ((i=0;i<SPAWN_TIMEOUT*20;i++)); do
    sleep 0.05
    identity=$(find_spawned "$token") || die 'Cannot establish terminal ownership'
    [[ -n $identity ]] || continue
    write_addr "$identity" "$token" || die 'Cannot save terminal ownership'
    printf '%s' "${identity%% *}"
    return 0
  done
  die 'Timed out waiting for owned scratchpad terminal'
}

[[ ! -L $OWNER && ( ! -e $OWNER || ( -f $OWNER && -O $OWNER ) ) ]] || die 'Unsafe owner path'
addr=$(read_addr) || die 'Cannot read terminal ownership'
if [[ -z $addr ]]; then
  addr=$(spawn) || exit 1
fi
if [[ $PRELOAD == true ]]; then
  exit 0
fi
info=$(client "$addr") || die 'Owned terminal vanished'
if [[ $(workspace "$info") == "$SPECIAL_WS" ]]; then
  show "$addr"
else
  hide "$addr"
fi
