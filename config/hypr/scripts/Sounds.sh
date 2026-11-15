#!/usr/bin/env bash
# Short system feedback sounds, with existing theme/mute settings retained.
set -Eeuo pipefail

theme="freedesktop"
mute=false
muteScreenshots=false
muteVolume=false

resolve=false
if [[ ${1:-} == --resolve ]]; then resolve=true; shift; fi
case "${1:-}" in
    --screenshot) soundoption='screen-capture.*'; category_muted=$muteScreenshots ;;
    --volume) soundoption='audio-volume-change.*'; category_muted=$muteVolume ;;
    --error) soundoption='dialog-error.*'; category_muted=$muteScreenshots ;;
    *) printf '%s\n' 'Usage: Sounds.sh [--screenshot|--volume|--error]' \
           'Common commands: --volume feedback; --screenshot capture sound; --error error sound.' \
           'Read only: --resolve --volume prints the selected file without playing it.'; exit 0 ;;
esac
[[ $mute != true && $category_muted != true ]] || exit 0
for tool in find timeout; do
    command -v "$tool" >/dev/null || { printf 'Sound unavailable: %s is missing.\n' "$tool" >&2; exit 127; }
done
if [[ -d /run/current-system/sw/share/sounds ]]; then systemDIR=/run/current-system/sw/share/sounds; else systemDIR=/usr/share/sounds; fi
userDIR="$HOME/.local/share/sounds"
queue=("$theme" freedesktop)
visited=()
sound_file=''; checked=0
while ((${#queue[@]})); do
    current=${queue[0]}; queue=("${queue[@]:1}")
    [[ -n $current && $current != . && $current != .. && $current != */* && $current != *$'\n'* ]] || continue
    seen=false
    for previous in "${visited[@]}"; do [[ $previous != "$current" ]] || { seen=true; break; }; done
    [[ $seen == false ]] || continue
    visited+=("$current"); checked=$((checked+1))
    ((checked<=32)) || { printf '%s\n' 'Sound theme inheritance exceeds 32 themes.' >&2; exit 1; }
    inheritance=''; inherited_found=false
    # A user theme's inheritance must precede a system copy of that theme.
    # Preserve the original user-over-system selection for each named theme.
    directories=()
    if [[ -d "$userDIR/$current" ]]; then directories=("$userDIR/$current")
    elif [[ -d "$systemDIR/$current" ]]; then directories=("$systemDIR/$current"); fi
    for directory in "${directories[@]}"; do
        [[ -d $directory ]] || continue
        if [[ -d $directory/stereo ]]; then
            sound_file=$(timeout 5 find -L "$directory/stereo" -name "$soundoption" -type f -print -quit) || { printf '%s\n' 'Sound lookup failed or timed out.' >&2; exit 1; }
            [[ ! -f $sound_file ]] || break
        fi
        if [[ $inherited_found == false && -f $directory/index.theme ]]; then
            while IFS= read -r line || [[ -n $line ]]; do
                key=${line%%=*}; key=${key,,}; key=${key//[[:space:]]/}
                if [[ $key == inherits ]]; then inheritance=${line#*=}; inherited_found=true; break; fi
            done < "$directory/index.theme"
        fi
    done
    [[ ! -f $sound_file ]] || break
    parents=(); IFS=, read -r -a raw_parents <<< "$inheritance"
    for parent in "${raw_parents[@]}"; do
        parent=${parent#"${parent%%[![:space:]]*}"}; parent=${parent%"${parent##*[![:space:]]}"}
        [[ -z $parent ]] || parents+=("$parent")
    done
    queue=("${parents[@]}" "${queue[@]}")
done
if [[ ! -f $sound_file && -d "$systemDIR/freedesktop/stereo" ]]; then
    sound_file=$(timeout 5 find -L "$systemDIR/freedesktop/stereo" -name "$soundoption" -type f -print -quit) || { printf '%s\n' 'Default sound lookup failed or timed out.' >&2; exit 1; }
fi
[[ -f $sound_file ]] || { printf '%s\n' 'Sound file not found in the selected/inherited/default themes.' >&2; exit 1; }
if [[ $resolve == true ]]; then printf '%s\n' "$sound_file"; exit 0; fi
for player in pw-play paplay aplay; do
    if command -v "$player" >/dev/null; then
        if timeout 10 "$player" "$sound_file"; then exit 0; fi
    fi
done
printf '%s\n' 'No sound player completed successfully (pw-play/paplay/aplay).' >&2
exit 1
