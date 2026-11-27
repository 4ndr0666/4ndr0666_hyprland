#!/usr/bin/env bash
# /* ----  https://github.com/4ndr0666  ---- */  ##
# weather info from wttr. https://github.com/chubin/wttr.in
# Remember to add city 
# Function to get current city from IP address with fallback

# Get your current location with your IP adress 
get_current_city() {
    local city
    
    # First try: ipinfo.io
    local location_data=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://ipinfo.io/json" 2>/dev/null)
    if [ $? -eq 0 ] && [ -n "$location_data" ]; then
        city=$(echo "$location_data" | grep -o '\"city\"[[:space:]]*:[[:space:]]*\"[^\"]*\"' | cut -d'\"' -f4)
        if [ -n "$city" ]; then
            echo "$city"
            return 0
        fi
    fi
    
    # Fallback: ipapi.co
    city=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://ipapi.co/json" 2>/dev/null | grep -o '\"city\"[[:space:]]*:[[:space:]]*\"[^\"]*\"' | cut -d'\"' -f4)
    if [ -n "$city" ]; then
        echo "$city"
        return 0
    fi
    
    # Last resort: ipwho.is
    city=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://ipwho.is/" 2>/dev/null | grep -o '\"city\"[[:space:]]*:[[:space:]]*\"[^\"]*\"' | cut -d'\"' -f4)
    if [ -n "$city" ]; then
        echo "$city"
        return 0
    fi
    
    # If all fail
    return 1
}

# Both backends share this optional user preference; no Lua/Python source parsing.
preference="$HOME/.config/hypr/UserConfigs/Weather.json"
configured_place=''
if [[ -e "$preference" || -L "$preference" ]]; then
    if [[ -L "$preference" || ! -f "$preference" || $(stat -c %u -- "$preference") != "$UID" || $(stat -c %h -- "$preference") != 1 || $(stat -c %s -- "$preference") -gt 4096 ]]; then
        printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather preferences unavailable"}'
        exit 1
    fi
    if command -v python3 >/dev/null 2>&1; then
        configured_place=$(python3 - "$preference" <<'PLACE_JSON'
import json,sys
with open(sys.argv[1],encoding='utf-8') as stream:value=json.load(stream)
assert isinstance(value,dict) and isinstance(value.get('place',''),str)
place=value.get('place','')
assert len(place)<=200 and not any(ord(c)<32 or ord(c)==127 for c in place)
print(place.strip())
PLACE_JSON
) || { printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather preferences invalid"}'; exit 1; }
    elif command -v jq >/dev/null 2>&1; then
        configured_place=$(jq -er 'if type=="object" then (if has("place") then .place else "" end) else error("invalid place") end | if type=="string" and length<=200 and (explode|all(.>=32 and .!=127)) then gsub("^\\s+|\\s+$"; "") else error("invalid place") end' "$preference") || { printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather preferences invalid"}'; exit 1; }
    else
        printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather preferences need Python or jq"}'
        exit 1
    fi
fi
city="${WEATHER_PLACE:-${WEATHER_CITY:-$configured_place}}"
if [[ -n "${WEATHER_LAT+x}${WEATHER_LON+x}" ]]; then
    city=$(awk -v lat="${WEATHER_LAT:-}" -v lon="${WEATHER_LON:-}" 'BEGIN {
        number="^[-+]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][-+]?[0-9]+)?$"
        if (lat !~ number || lon !~ number || lat+0 < -90 || lat+0 > 90 || lon+0 < -180 || lon+0 > 180) exit 1
        printf "%.10g,%.10g",lat,lon
    }') || { printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather coordinates invalid"}'; exit 1; }
fi
if [[ -z "${city//[[:space:]]/}" ]]; then city=$(get_current_city); fi

# If IP lookup fails, require an explicit city rather than silently using an invalid placeholder.
if [ -z "$city" ]; then
    if [[ -n "${WEATHER_CITY//[[:space:]]/}" ]]; then
        city="$WEATHER_CITY"
        echo "Using configured weather city: $city" >&2
    else
        echo "Unable to determine weather city; set WEATHER_CITY to a valid city." >&2
        printf '{"text":"\\uf06a", "alt":"", "tooltip":"Weather location unavailable"}\n'
        exit 1
    fi
fi

wttr_units=m
weather_units=$(printf '%s' "${WEATHER_UNITS:-metric}" | tr '[:upper:]' '[:lower:]' | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
[[ "$weather_units" == imperial ]] && wttr_units=u
expected_unit=C
[[ "$wttr_units" == u ]] && expected_unit=F

# Encode UTF-8 bytes without requiring Python or jq in the Bash fallback.
urlencode() {
    local value=$1 char code i
    local LC_ALL=C
    for ((i=0; i<${#value}; i++)); do
        char=${value:i:1}
        case "$char" in
            [a-zA-Z0-9.~_-]) printf '%s' "$char" ;;
            *) printf -v code '%d' "'$char"; printf '%%%02X' "$code" ;;
        esac
    done
}
encoded_city=$(urlencode "$city")

weather_tmp=''
cleanup_weather_tmp() {
    [[ -z "$weather_tmp" ]] || rm -f -- "$weather_tmp"
}
trap cleanup_weather_tmp EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
write_cache() {
    local target=$1 temporary
    shift
    if (($# == 3)); then
        [[ -n "$1" && -n "$2" && "$3" =~ [-+0-9].*°${expected_unit} ]] || return 1
    fi
    [[ ! -L "$target" ]] || return 1
    if [[ -e "$target" ]]; then
        [[ -f "$target" && $(stat -c %u -- "$target") == "$UID" && $(stat -c %h -- "$target") == 1 ]] || return 1
    fi
    temporary=$(mktemp "${target}.XXXXXX") || return 1
    weather_tmp="$temporary"
    if printf '%s\n' "$@" > "$temporary" && mv -f -- "$temporary" "$target"; then
        weather_tmp=''
        return 0
    fi
    rm -f -- "$temporary"
    weather_tmp=''
    return 1
}

cachedir="$HOME/.cache/rbn"
# Include city and arg in cache key so changing city invalidates old cache
cache_key="${city}_${1-}"
# Sanitize cache key to avoid problematic characters in filename
safe_key=$(printf '%s' "$cache_key" | tr -c '[:alnum:]_-' '_')
legacy_cachefile=${0##*/}-$safe_key
request_hash=$(printf '%s\0%s\0%s' "$city" "${1-}" "$weather_units" | sha256sum)
request_hash=${request_hash%% *}
cachefile=${legacy_cachefile}-${request_hash}

if [ ! -d "$cachedir" ]; then
    mkdir -p "$cachedir"
fi

if [[ -L "$cachedir/$cachefile" ]] || { [[ -e "$cachedir/$cachefile" ]] && [[ ! -f "$cachedir/$cachefile" || $(stat -c %u -- "$cachedir/$cachefile") != "$UID" || $(stat -c %h -- "$cachedir/$cachefile") != 1 ]]; }; then
    printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather cache path unavailable"}'
    exit 1
fi

# Save current IFS
SAVEIFS=$IFS
# Change IFS to new line.
IFS=$'\n'

file="$cachedir/$cachefile"
legacy="$cachedir/$legacy_cachefile"
if [[ ! -e "$file" && ! -L "$legacy" && -f "$legacy" && $(stat -c %u -- "$legacy") == "$UID" && $(stat -c %h -- "$legacy") == 1 ]]; then
    mapfile -t legacy_weather < "$legacy"
    if ((${#legacy_weather[@]} == 3)) && [[ "${legacy_weather[0]}" == "$city" && "${legacy_weather[2]}" =~ [-+0-9].*°${expected_unit} ]]; then
        file="$legacy"
    fi
fi
# Portable file mtime retrieval (GNU/BSD):
# - GNU: stat -c %Y <file>
# - BSD: stat -f %m <file>
mtime=$(stat -c %Y "$file" 2>/dev/null || stat -f %m "$file" 2>/dev/null || echo 0)
now=$(date +%s)
cacheage=$(( now - mtime ))
if [ $cacheage -gt 1740 ] || [ ! -s "$file" ] || ! tail -n 1 -- "$file" 2>/dev/null | grep -qE "[-+0-9].*°${expected_unit}"; then
    # Prefer structured format for reliable parsing (3 lines: location, condition, temperature)
    mapfile -t sdata < <(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25l%0A%25C%0A%25t&lang=en&${wttr_units}" 2>/dev/null || true)
    if [ ${#sdata[@]} -ge 3 ]; then
        write_cache "$cachedir/$cachefile" "${sdata[0]}" "${sdata[1]}" "${sdata[2]}"
    else
        # Try fetching each field separately if combined format is flaky
        loc=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25l&lang=en&${wttr_units}" 2>/dev/null || true)
        cond_only=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25C&lang=en&${wttr_units}" 2>/dev/null || true)
        temp_only=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25t&${wttr_units}" 2>/dev/null || true)
        if [ -n "$loc" ] && [ -n "$cond_only" ] && [ -n "$temp_only" ]; then
            write_cache "$cachedir/$cachefile" "$loc" "$cond_only" "$temp_only"
        else
        # Fallback: try ASCII output and extract best-effort fields
        url="https://en.wttr.in/${encoded_city}?1&${wttr_units}"
        mapfile -t data < <(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "$url" 2>/dev/null || true)
        if [ ${#data[@]} -ge 3 ] && ! echo "${data[0]}" | grep -qi 'not found\|unknown location'; then
            loc=$(echo "${data[0]}" | sed -E 's/^.*: *//')
            # Attempt to pull condition and temperature hints from nearby lines
            cond=$(echo "${data[2]}" | sed -E 's/^.{0,15}//; s/^\s+//')
            temp=$(printf "%s\n" "${data[@]}" | grep -Eo '\+?-?[0-9]+(\([^)]+\))? ?°?[CF]' | head -n1)
            # Only write if we have at least location and something else meaningful
            if [ -n "$loc" ] && { [ -n "$cond" ] || [ -n "$temp" ]; }; then
                write_cache "$cachedir/$cachefile" "$loc" "${cond:-Unknown}" "${temp:-N/A}"
            fi
        fi
        fi
    fi
fi

# Read cache robustly (line-wise)
[[ ! -f "$cachedir/$cachefile" ]] || file="$cachedir/$cachefile"
weather=()
[[ ! -f "$file" ]] || mapfile -t weather < "$file"

# If cache is still empty or invalid, emit a single error JSON and exit to avoid double-prints
if [ ${#weather[@]} -lt 3 ] || ! echo "${weather[2]}" | grep -qE "[-+0-9].*°${expected_unit}"; then
    # Last-chance: try live structured fetch and populate cache and runtime weather
    mapfile -t sdata < <(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25l%0A%25C%0A%25t&lang=en&${wttr_units}" 2>/dev/null || true)
    if [ ${#sdata[@]} -ge 3 ]; then
        weather=("${sdata[@]}")
        write_cache "$cachedir/$cachefile" "${sdata[0]}" "${sdata[1]}" "${sdata[2]}"
    else
        loc=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25l&lang=en&${wttr_units}" 2>/dev/null || true)
        cond_only=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25C&lang=en&${wttr_units}" 2>/dev/null || true)
        temp_only=$(curl --connect-timeout 3 --max-time 8 --max-filesize 1048576 -fsS "https://wttr.in/${encoded_city}?format=%25t&${wttr_units}" 2>/dev/null || true)
        if [ -n "$loc" ] && [ -n "$cond_only" ] && [ -n "$temp_only" ]; then
            weather=("$loc" "$cond_only" "$temp_only")
            write_cache "$cachedir/$cachefile" "$loc" "$cond_only" "$temp_only"
        else
            printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather unavailable"}' 
            exit 1
        fi
    fi
fi

# Restore IFSClear
IFS=$SAVEIFS

if ((${#weather[@]} < 3)) || ! printf '%s' "${weather[2]}" | grep -qE "[-+0-9].*°${expected_unit}"; then
    printf '%s\n' '{"text":"","alt":"Unavailable","tooltip":"Weather data unavailable"}'
    exit 1
fi

temperature=$(echo "${weather[2]}" | sed -E 's/([[:digit:]]+)\.\./\1 to /g')

# https://fontawesome.com/icons?s=solid&c=weather
# Normalize condition string for matching
cond_key=$(echo "${weather[1]##*,}" | tr '[:upper:]' '[:lower:]' | sed -E 's/^\s+//; s/\s+$//')
case "$cond_key" in
"clear" | "sunny")
    condition=""
    ;;
"partly cloudy")
    condition="󰖕"
    ;;
"cloudy")
    condition=""
    ;;
"overcast")
    condition=""
    ;;
"fog" | "freezing fog")
    condition=""
    ;;
"patchy rain possible" | "patchy light drizzle" | "light drizzle" | "patchy light rain" | "light rain" | "light rain shower" | "mist" | "rain" | "patchy rain nearby")
    condition="󰼳"
    ;;
"moderate rain at times" | "moderate rain" | "heavy rain at times" | "heavy rain" | "moderate or heavy rain shower" | "torrential rain shower" | "rain shower")
    condition=""
    ;;
"patchy snow possible" | "patchy sleet possible" | "patchy freezing drizzle possible" | "freezing drizzle" | "heavy freezing drizzle" | "light freezing rain" | "moderate or heavy freezing rain" | "light sleet" | "ice pellets" | "light sleet showers" | "moderate or heavy sleet showers")
    condition="󰼴"
    ;;
"blowing snow" | "moderate or heavy sleet" | "patchy light snow" | "light snow" | "light snow showers")
    condition="󰙿"
    ;;
"blizzard" | "patchy moderate snow" | "moderate snow" | "patchy heavy snow" | "heavy snow" | "moderate or heavy snow with thunder" | "moderate or heavy snow showers")
    condition=""
    ;;
"thundery outbreaks possible" | "patchy light rain with thunder" | "moderate or heavy rain with thunder" | "patchy light snow with thunder")
    condition=""
    ;;
*)
    condition=""
    ;;
esac

# If still unknown, try substring heuristics to pick a reasonable icon
if [ "$condition" = "" ]; then
    if echo "$cond_key" | grep -q "rain\|drizzle\|shower"; then
        condition="󰼳"
    elif echo "$cond_key" | grep -q "heavy rain\|torrential"; then
        condition=""
    elif echo "$cond_key" | grep -q "snow"; then
        condition="󰙿"
    elif echo "$cond_key" | grep -q "sleet\|freezing\|ice"; then
        condition="󰼴"
    elif echo "$cond_key" | grep -q "thunder"; then
        condition=""
    elif echo "$cond_key" | grep -q "overcast"; then
        condition=""
    elif echo "$cond_key" | grep -q "cloud"; then
        condition=""
    elif echo "$cond_key" | grep -q "sunny\|clear"; then
        condition=""
    fi
fi

# Ensure temperature has a value; if empty, keep whatever is in weather[2] or N/A
if [ -z "$temperature" ]; then
    temperature="${weather[2]:-N/A}"
fi

cond_disp=$(echo "${weather[1]}" | sed -E 's/^\s+//; s/\s+$//')

# Escape strings for safe JSON embedding (escape backslashes and double quotes)
json_escape() {
    local value=$1 char code i
    local LC_ALL=C
    for ((i=0; i<${#value}; i++)); do
        char=${value:i:1}
        case "$char" in
            '\') printf '%s' '\\' ;;
            '"') printf '%s' '\"' ;;
            *) printf -v code '%d' "'$char"
               if ((code < 32)); then printf '\\u%04x' "$code"; else printf '%s' "$char"; fi ;;
        esac
    done
}

text_json=$(json_escape "$temperature $condition")
alt_json=$(json_escape "${weather[0]}")
tooltip_json=$(json_escape "${weather[0]}: $temperature $cond_disp")

printf '{"text":"%s", "alt":"%s", "tooltip":"%s"}\n' "$text_json" "$alt_json" "$tooltip_json"

# Write a two-line cache with an actual newline between lines
write_cache "$HOME/.cache/.weather_cache" " $temperature  " "$condition ${weather[1]}" || true
