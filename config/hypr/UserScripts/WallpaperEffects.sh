#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  #
# Wallpaper Effects using ImageMagick (SUPER SHIFT W)

set -Eeuo pipefail

wallpaper_current="$HOME/.config/hypr/wallpaper_effects/.wallpaper_current"
wallpaper_output="$HOME/.config/hypr/wallpaper_effects/.wallpaper_modified"
SCRIPTSDIR="$HOME/.config/hypr/scripts"
rofi_theme="$HOME/.config/rofi/config-wallpaper-effect.rasi"
iDIR="$HOME/.config/swaync/images"

FPS=60
TYPE="wipe"
DURATION=2
BEZIER=".43,1.19,1,.4"
AWWW_PARAMS=(--transition-fps "$FPS" --transition-type "$TYPE" --transition-duration "$DURATION" --transition-bezier "$BEZIER")

tmp_output=''
cleanup() {
    if [[ -n "$tmp_output" ]]; then
        rm -f -- "$tmp_output"
    fi
}
trap cleanup EXIT

atomic_copy() {
    local source="$1"
    local destination="$2"
    local directory
    directory="$(dirname -- "$destination")"
    tmp_output="$(mktemp "$directory/.wallpaper.XXXXXX")"
    cp -- "$source" "$tmp_output"
    mv -f -- "$tmp_output" "$destination"
    tmp_output=''
}

no-effects() {
    [[ -x "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" ]] || { printf "%s\n" "Wallpaper session controller is unavailable." >&2; exit 1; }
    # A version marker makes mixed-version install/rollback safe: never run an old picker as a controller.
    if grep -Fq "WALLPAPER_PREPARE_IMAGE_V1" "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh"; then
        "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" --prepare-image
    fi
    timeout --kill-after=1s 10s awww img -o "$focused_monitor" "$wallpaper_current" "${AWWW_PARAMS[@]}"
    "$SCRIPTSDIR/WallustAwww.sh" --preserve-original "$wallpaper_current"
    "$SCRIPTSDIR/Refresh.sh"
    notify-send -u low -i "$iDIR/ja.png" "No wallpaper" "effects applied" 2>/dev/null || true
    atomic_copy "$wallpaper_current" "$wallpaper_output"
}

apply_effect() {
    local choice="$1"
    local destination="$2"
    local bevel

    case "$choice" in
        "Black & White")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -colorspace gray -sigmoidal-contrast 10,40% "$destination"
            ;;
        "Blurred")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -blur 0x10 "$destination"
            ;;
        "Charcoal")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -charcoal 0x5 "$destination"
            ;;
        "Edge Detect")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -edge 1 "$destination"
            ;;
        "Emboss")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -emboss 0x5 "$destination"
            ;;
        "Frame Raised")
            bevel="$(timeout --kill-after=2s 120s magick "${wallpaper_current}[0]" -format '%[fx:max(0,min(150,floor((min(w,h)-1)/2)))]' info:)"
            timeout --kill-after=2s 120s magick "$wallpaper_current" +raise "$bevel" "$destination"
            ;;
        "Frame Sunk")
            bevel="$(timeout --kill-after=2s 120s magick "${wallpaper_current}[0]" -format '%[fx:max(0,min(150,floor((min(w,h)-1)/2)))]' info:)"
            timeout --kill-after=2s 120s magick "$wallpaper_current" -raise "$bevel" "$destination"
            ;;
        "Negate")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -negate "$destination"
            ;;
        "Oil Paint")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -paint 4 "$destination"
            ;;
        "Posterize")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -posterize 4 "$destination"
            ;;
        "Polaroid")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -polaroid 0 "$destination"
            ;;
        "Sepia Tone")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -sepia-tone 65% "$destination"
            ;;
        "Solarize")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -solarize 80% "$destination"
            ;;
        "Sharpen")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -sharpen 0x5 "$destination"
            ;;
        "Vignette")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -vignette 0x3 "$destination"
            ;;
        "Vignette-black")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -background black -vignette 0x3 "$destination"
            ;;
        "Zoomed")
            timeout --kill-after=2s 120s magick "$wallpaper_current" -gravity Center -extent 1:1 "$destination"
            ;;
        *)
            printf 'Effect %q not recognized.\n' "$choice" >&2
            return 1
            ;;
    esac
}

main() {
    local options choice
    options=(
        "No Effects"
        "Black & White"
        "Blurred"
        "Charcoal"
        "Edge Detect"
        "Emboss"
        "Frame Raised"
        "Frame Sunk"
        "Negate"
        "Oil Paint"
        "Posterize"
        "Polaroid"
        "Sepia Tone"
        "Solarize"
        "Sharpen"
        "Vignette"
        "Vignette-black"
        "Zoomed"
    )

    if (($# == 2)) && [[ "$1" == --effect ]]; then
        choice=$2
    elif (($# == 0)); then
        [[ -f "$rofi_theme" ]] || { printf 'Wallpaper effect Rofi theme is missing: %s\n' "$rofi_theme" >&2; return 1; }
        local menu_status=0
        choice="$(printf '%s\n' "${options[@]}" | LC_COLLATE=C sort | rofi -dmenu -i -config "$rofi_theme")" || menu_status=$?
        ((menu_status == 0 || menu_status == 1)) || return "$menu_status"
        ((menu_status == 0)) || return 0
        [[ -n "$choice" ]] || return 0
    else
        printf '%s\n' 'Usage: WallpaperEffects.sh [--effect NAME]' >&2; return 2
    fi
    local valid=0 option
    for option in "${options[@]}"; do [[ "$choice" != "$option" ]] || valid=1; done
    ((valid)) || { printf 'Effect %q not recognized.\n' "$choice" >&2; return 2; }
    [[ -f "$wallpaper_current" ]] || { printf 'Current wallpaper is missing: %s\n' "$wallpaper_current" >&2; return 1; }
    [[ -x "$SCRIPTSDIR/WallustAwww.sh" && -x "$SCRIPTSDIR/Refresh.sh" ]] || {
        printf '%s\n' 'Wallpaper palette/refresh helper is unavailable.' >&2; return 1;
    }
    focused_monitor="$(timeout --kill-after=1s 5s hyprctl monitors -j | jq -er '[.[] | select(.focused == true and .disabled != true) | .name] | if length == 1 then .[0] else error("Expected one focused output") end')"
    timeout --kill-after=1s 5s awww query >/dev/null


    if [[ "$choice" == "No Effects" ]]; then
        no-effects
        return 0
    fi

    notify-send -u normal -i "$iDIR/ja.png" "Applying:" "$choice effects" 2>/dev/null || true
    # Keep animated formats; converting every frame to PNG creates numbered
    # outputs and can leave the staged file empty instead of preserving animation.
    local format suffix=png
    format="$(timeout --kill-after=2s 120s magick "${wallpaper_current}[0]" -format '%m' info:)"
    case "$format" in GIF) suffix=gif ;; WEBP) suffix=webp ;; esac
    tmp_output="$(mktemp "$(dirname -- "$wallpaper_output")/.wallpaper.XXXXXX.$suffix")"
    apply_effect "$choice" "$tmp_output"
    mv -f -- "$tmp_output" "$wallpaper_output"
    tmp_output=''

    [[ -x "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" ]] || { printf "%s\n" "Wallpaper session controller is unavailable." >&2; exit 1; }
    # A version marker makes mixed-version install/rollback safe: never run an old picker as a controller.
    if grep -Fq "WALLPAPER_PREPARE_IMAGE_V1" "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh"; then
        "$HOME/.config/hypr/UserScripts/WallpaperSelect.sh" --prepare-image
    fi
    timeout --kill-after=1s 10s awww img -o "$focused_monitor" "$wallpaper_output" "${AWWW_PARAMS[@]}"
    "$SCRIPTSDIR/WallustAwww.sh" --preserve-original "$wallpaper_output"
    "$SCRIPTSDIR/Refresh.sh"
    notify-send -u low -i "$iDIR/ja.png" "$choice" "effects applied" 2>/dev/null || true
}

if [[ "${1-}" == --help || "${1-}" == -h ]]; then
    printf '%s\n' 'Usage: WallpaperEffects.sh [--effect NAME]' 'Common commands:' \
        '  WallpaperEffects.sh                        Open the effect chooser.' \
        '  WallpaperEffects.sh --effect "Blurred"      Apply blur to the saved original.' \
        '  WallpaperEffects.sh --effect "No Effects"   Restore the saved original.'
    exit 0
fi
main "$@"
