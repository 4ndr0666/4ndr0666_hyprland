"""Transform reviewed local launchers without including private originals in the kit."""

import re
import shlex


MEDIA_LAUNCHER = b'''#!/bin/bash
# Launch the shared 4ndr0666 media browser with this entry point's menu defaults.
WL_MEDIA_ENTRY=${0##*/} exec bash "$HOME/.config/4ndr0tools/wl-media/wl-media" "$@"
'''


def media_favorites(raw):
    match = re.search(r'(?ms)^MEDIA_DIRS=\(([^)]*)\)', raw.decode())
    if match is None:
        raise ValueError('Reviewed media directory list is missing')
    paths = shlex.split(match[1])
    if any(not p.startswith(('/', '$HOME/')) or any(ord(c) < 32 for c in p) for p in paths):
        raise ValueError('Reviewed media directory list contains an unsupported path')
    return paths


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Reviewed local launcher differs from its migration anchor')
    return text.replace(old, new, 1)


def repair_rssget(raw):
    text = replace_once(raw.decode(), 'tags="$2"\nifinstalled rssadd && rssadd "$chosen_link" "$tags"',
                        '[ -n "$chosen_link" ] || exit 0\n'
                        'tags="${2:-}"\nifinstalled rssadd && rssadd --tags="$tags" -- "$chosen_link" || exit $?')
    return text.encode()


def repair_ytdlp(raw):
    text = replace_once(raw.decode(), '# ~/.local/bin/yt-dlp\n\n#!/bin/bash\n', '#!/bin/bash\n# ~/.local/bin/yt-dlp\n')
    start = text.index('# Array to hold the modified arguments')
    end = text.index('# Execute the actual system yt-dlp', start)
    return (text[:start] + '''# Rewrite only the browser selector, leaving URLs and other arguments literal.
args=()
browser_selector() {
    case "$1" in
        thorium|thorium[:+]*)
            printf '%s' "chromium${1#thorium}" ;;
        *) printf '%s' "$1" ;;
    esac
}
browser_value=false
while (($#)); do
    arg=$1
    shift
    if "$browser_value"; then
        args+=("$(browser_selector "$arg")")
        browser_value=false
    else
        case "$arg" in
            --) args+=("--" "$@"); break ;;
            --cookies-from-browser) args+=("$arg"); browser_value=true ;;
            --cookies-from-browser=*)
                args+=("--cookies-from-browser=$(browser_selector "${arg#*=}")") ;;
            *) args+=("$arg") ;;
        esac
    fi
done

''' + text[end:]).encode()


def repair_dmenuhandler(raw):
    text = raw.decode()
    copy = """    if command -v wl-copy >/dev/null 2>&1; then
        printf '%s' "$feed" | wl-copy
    else
        printf '%s' "$feed" | xclip -selection clipboard -in
    fi"""
    text = replace_once(text, """    printf '%s' "$feed" | command -v wl-copy >/dev/null && wl-copy || xclip -selection clipboard -in""", copy)
    text = replace_once(
        text,
        """    setsid -f "${TERMINAL}" -e zsh -ic "ytf '$feed'; read -r -p $'\\nENTER to close…'" """.rstrip(),
        """    setsid -f "${TERMINAL:-kitty}" -e zsh -ic 'ytf "$1"; read -r "?ENTER to close… "' ytf "$feed" """.rstrip(),
    )
    marker = 'if [ -n "${1:-}" ]; then'
    helper = '''# Give each remote document a private path. Local documents open directly.
document() {
    case "$feed" in
        http://*|https://*)
            temp=$(mktemp -d "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/4ndr0-document.XXXXXX") || return
            target="$temp/$1"
            if curl --fail --silent --show-error --location --max-time 120 --output "$target" -- "$feed"; then
                printf '%s' "$target"
            else
                rm -f -- "$target"
                rmdir -- "$temp"
                return 1
            fi
            ;;
        *)
            if [ -f "$feed" ]; then
                realpath -- "$feed"
            else
                printf '%s\\n' 'Select a document file or HTTP(S) URL.' >&2
                return 1
            fi
            ;;
    esac
}

'''
    text = replace_once(text, marker, helper + marker)
    start = text.index('\nPDF)\n')
    end = text.index('\nsetbg)\n', start)
    text = text[:start] + '''
PDF)
    target_pdf=$(document document.pdf) || exit
    setsid -f zathura "$target_pdf"
    ;;
vim)
    target_edit=$(document document.txt) || exit
    setsid -f "${TERMINAL:-kitty}" -e "${EDITOR:-vim}" "$target_edit"
    ;;''' + text[end:]
    return text.encode()
