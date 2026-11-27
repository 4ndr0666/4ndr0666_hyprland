"""Keep the supplied Zsh configuration and repair its reviewed startup edges."""
from zsh_bookmark_transform import ZSH, replace_one

ZSHRC = ZSH + '.zshrc'
FUNCTIONS = ZSH + 'functions.zsh'
INPUTRC = ZSH + 'inputrc'
LEGACY_INPUTRC = '.config/shell/inputrc'


def update_profile_environment(data):
    data = replace_one(data, b'eval "$(pyenv init --path)"', b'''if [[ -x "$PYENV_ROOT/bin/pyenv" ]]; then
    _4ndr0666_pyenv_setup=$("$PYENV_ROOT/bin/pyenv" init --path) && eval "$_4ndr0666_pyenv_setup"
elif (( $+commands[pyenv] )); then
    _4ndr0666_pyenv_setup=$(command pyenv init --path) && eval "$_4ndr0666_pyenv_setup"
fi
unset _4ndr0666_pyenv_setup''')
    data = replace_one(data, b'touch "${XDG_CACHE_HOME}/.scr_dirty"',
                       b'command mkdir -p -- "$XDG_CACHE_HOME" && command touch -- "$XDG_CACHE_HOME/.scr_dirty"')
    data = replace_one(data, b'export INPUTRC="$XDG_CONFIG_HOME/shell/inputrc"', b'''if [[ -r "$XDG_CONFIG_HOME/zsh/inputrc" ]]; then
    export INPUTRC="$XDG_CONFIG_HOME/zsh/inputrc"
else
    export INPUTRC="$XDG_CONFIG_HOME/shell/inputrc"
fi''')
    data = replace_one(data, b'export LD_LIBRARY_PATH="$XDG_DATA_HOME/lib:/usr/local/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"', b'''typeset -aU _4ndr0666_library_path
_4ndr0666_library_path=("$XDG_DATA_HOME/lib" /usr/local/lib)
for _4ndr0666_library_dir in "${(@s.:.)LD_LIBRARY_PATH}"; do
    [[ -n "$_4ndr0666_library_dir" ]] && _4ndr0666_library_path+=("$_4ndr0666_library_dir")
done
export LD_LIBRARY_PATH="${(j.:.)_4ndr0666_library_path}"
unset _4ndr0666_library_path _4ndr0666_library_dir''')
    return data + b'\n# Local to this shell so new shells can still initialize their environment.\ntypeset -g _4ndr0666_profile_ready=1\n'


def update_zshrc(data):
    data = replace_one(data, b"""alias reload='source "${ZDOTDIR:-$HOME/.config/zsh}/.zshrc"'""",
                       b"""alias reload='unset _4ndr0666_profile_ready; source "${ZDOTDIR:-$HOME/.config/zsh}/.zshrc"'""")
    start = data.index(b'# ZPROFILE\n', data.index(b'# === HISTORY === #'))
    end = data.index(b'\n\n#           # === FUNCTIONS', start)
    data = data[:start] + b'''# Login Zsh already reads .zprofile. Non-login shells initialize it here.
typeset _4ndr0666_config_root="${XDG_CONFIG_HOME:-$HOME/.config}/zsh"
typeset -gA _4ndr0666_bookmark_aliases
for _4ndr0666_alias in ${(k)_4ndr0666_bookmark_aliases}; do
    if [[ ${aliases[$_4ndr0666_alias]} == "${_4ndr0666_bookmark_aliases[$_4ndr0666_alias]}" ]]; then
        unalias -- "$_4ndr0666_alias"
    fi
done
unset _4ndr0666_alias
if [[ -z ${_4ndr0666_profile_ready:-} && -r "$_4ndr0666_config_root/.zprofile" ]]; then
    source "$_4ndr0666_config_root/.zprofile" 2>/dev/null
fi

for _4ndr0666_module in aliasrc functions.zsh; do
    if [[ -r "$_4ndr0666_config_root/$_4ndr0666_module" ]]; then
        source "$_4ndr0666_config_root/$_4ndr0666_module" 2>/dev/null
    fi
done
typeset _4ndr0666_zdotdir="${ZDOTDIR:-$_4ndr0666_config_root}"
for _4ndr0666_module in 4ndr0copy.function.zsh ytdl.zsh clean.zsh; do
    if [[ -r "$_4ndr0666_zdotdir/$_4ndr0666_module" ]]; then
        source "$_4ndr0666_zdotdir/$_4ndr0666_module" 2>/dev/null
    fi
done
source /usr/share/zsh/plugins/zsh-extract/extract.plugin.zsh 2>/dev/null
if [[ -r "$_4ndr0666_zdotdir/systemd_aliases.zsh" ]]; then
    source "$_4ndr0666_zdotdir/systemd_aliases.zsh" 2>/dev/null
fi
unset _4ndr0666_module _4ndr0666_config_root _4ndr0666_zdotdir
''' + data[end:]
    data = replace_one(data, b'        update_scr_path\n        rm "${XDG_CACHE_HOME}/.scr_dirty"',
                       b'        update_scr_path && command rm -f -- "$XDG_CACHE_HOME/.scr_dirty"')
    start = data.index(b'update_scr_path() {\n')
    end = data.index(b'\n# 4NDR0SERVICE PLUGIN', start)
    data = data[:start] + b'''update_scr_path() {
  local cache_dir="${XDG_CACHE_HOME:-$HOME/.cache}"
  local cache_file="$cache_dir/dynamic_scr_dirs.list"
  local scr_root="${SCR_ROOT:-/home/git/clone/4ndr0666/scr}"
  local stage
  if [[ ! -d "$scr_root" ]]; then
    print -ru2 -- "Script root directory not found: $scr_root"
    return 1
  fi
  command mkdir -p -- "$cache_dir" || return
  stage=$(command mktemp "$cache_dir/.dynamic_scr_dirs.XXXXXX") || return
  if ! command find "$scr_root" -type d \\( -name .git -prune -o -print \\) > "$stage" ||
     [[ ! -s "$stage" ]] || ! command mv -fT -- "$stage" "$cache_file"; then
    command rm -f -- "$stage"
    print -ru2 -- "Script path cache rebuild failed: $cache_file"
    return 1
  fi
  local -a script_dirs
  script_dirs=("${(@f)$(<"$cache_file")}")
  path+=("${script_dirs[@]}")
  print -r -- "Script path cache updated and PATH applied."
}
''' + data[end:]
    data = replace_one(data, b'[[ -f "/home/andro/.cache/4ndr0service/tool_aliases.zsh" ]] && source "/home/andro/.cache/4ndr0service/tool_aliases.zsh"',
                       b'''if [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/4ndr0service/tool_aliases.zsh" ]]; then
    source "${XDG_CACHE_HOME:-$HOME/.cache}/4ndr0service/tool_aliases.zsh"
fi''')
    data = replace_one(data, b'source <(fzf --zsh)', b'if [[ -o zle && -t 0 ]] && (( $+commands[fzf] )); then source <(command fzf --zsh); fi')
    return replace_one(data, b'\n# bun completions\n[ -s "/home/andro/.bun/_bun" ] && source "/home/andro/.bun/_bun"',
                       b'\n# Load bookmarks after all personal functions and aliases are defined.\n'
                       b'(( $+functions[_4ndr0666_load_shortcuts] )) && _4ndr0666_load_shortcuts || true')


def update_directory_history(data):
    data = replace_one(data, b'    if [[ "$PWD" == "$OLDPWD" ]]; then',
                       b'    local previous="${OLDPWD:-}"\n    if [[ "$PWD" == "$previous" ]]; then')
    data = replace_one(data, b'    if [[ -z "$_DIR_HISTORY_NAVIGATING" ]]; then',
                       b'    if [[ -z "${_DIR_HISTORY_NAVIGATING:-}" ]]; then')
    return replace_one(data, b'        if [[ -d "$OLDPWD" ]]; then\n            DIR_HISTORY_BACK+=("$OLDPWD")',
                       b'        if [[ -d "$previous" ]]; then\n            DIR_HISTORY_BACK+=("$previous")')


def update_functions(data):
    data = update_directory_history(data)
    data = replace_one(data, b'braveh() {\n', b'braveh() (\n')
    data = replace_one(data, b'local tmp_db="/tmp/brave_history_${UID}.db"', b'local tmp_dir')
    data = replace_one(data, b'for cmd in sqlite3 awk fzf sed xargs; do', b'for cmd in sqlite3 awk fzf cut grep xargs mktemp; do')
    data = replace_one(data, b'''  # Copy the locked SQLite DB for safe querying
  cp -f -- "$history_db" "$tmp_db"
  # Ensure tmp file is cleaned up on exit/interrupt.
  trap 'rm -f -- "$tmp_db"' EXIT

  # Query title and URL, preview and allow selection
  sqlite3 -separator "$sep" "$tmp_db" \\
''', b'''  [[ -f "$history_db" ]] || { print -ru2 -- "Brave history unavailable."; return 1; }
  tmp_dir=$(command mktemp -d "${TMPDIR:-/tmp}/brave-history.XXXXXXXX") || return
  trap 'command rm -f -- "$tmp_dir"/history.db{,-wal,-shm,-journal}; command rmdir -- "$tmp_dir"' EXIT
  (builtin cd -- "$tmp_dir" && sqlite3 -readonly "$history_db" '.backup history.db') || return

  # Query the consistent snapshot, including committed browser WAL entries.
  sqlite3 -readonly -separator "$sep" "$tmp_dir/history.db" \\
''')
    data = replace_one(data, b'''  | xargs -r -d '\\n' "$open_cmd" >/dev/null 2>&1
}''', b'''  | xargs -r -d '\\n' "$open_cmd" >/dev/null 2>&1
)''')
    history_start = data.index(b'  | awk -F "$sep"')
    history_end = data.index(b'  | xargs', history_start)
    history = rb"""  | awk -F "$sep" -v cols="$cols" '{gsub(/[\r\t]/, " ", $1); printf "%-*s\t\x1b[36m%s\x1b[m\n", cols, $1, $2}' \
  | fzf --ansi --multi --delimiter '\t' \
        --prompt="Brave History> " \
        --preview-window=right:50% \
        --preview 'printf "%s\n" {2..}' \
  | cut -f2- | grep -E '^https?://' \
"""
    data = data[:history_start] + history + data[history_end:]
    start = data.index(b'cpath() {\n')
    end = data.index(b'\n\n\n################################', start)
    data = data[:start] + b'''cpath() {
    local file="${1:-.}"
    [[ $file = /* ]] || file="$PWD/$file"
    local -a providers
    if [[ -n ${WAYLAND_DISPLAY:-} ]] && (( $+commands[wl-copy] )); then
        providers=(wl-copy)
    elif [[ -n ${DISPLAY:-} ]] && (( $+commands[xclip] )); then
        providers=(xclip -selection clipboard)
    else
        print -ru2 -- 'No clipboard provider for this session.'
        return 1
    fi
    if print -rn -- "${file:a}" | command "${providers[@]}"; then
        print -r -- "${file:a} copied to clipboard."
    else
        print -ru2 -- 'Failed to copy the path to the clipboard.'
        return 1
    fi
}''' + data[end:]
    start = data.index(b'cleanlist() {\n')
    end = data.index(b'\n\n\n################################', start)
    data = data[:start] + b'''cleanlist() {
    emulate -L zsh
    setopt pipe_fail extended_glob
    local -a clipboard_read clipboard_write packages
    local raw package pkg_manager log_dir
    if [[ -n ${WAYLAND_DISPLAY:-} ]] && (( $+commands[wl-paste] && $+commands[wl-copy] )); then
        clipboard_read=(wl-paste)
        clipboard_write=(wl-copy)
    elif [[ -n ${DISPLAY:-} ]] && (( $+commands[xclip] )); then
        clipboard_read=(xclip -selection clipboard -o)
        clipboard_write=(xclip -selection clipboard)
    else
        print -ru2 -- 'No clipboard provider for this session.'
        return 1
    fi
    raw=$(command "${clipboard_read[@]}" | tr ',' '\\n' | sed -E 's/=.*//') || return
    packages=(${=raw})
    if (( ! ${#packages} )); then
        print -ru2 -- 'No package names were found in the clipboard.'
        return 1
    fi
    for package in "${packages[@]}"; do
        if [[ $package != [[:alnum:]@._+][[:alnum:]@._+/-]# ]]; then
            print -ru2 -- "Invalid package name: $package"
            return 1
        fi
    done
    print -r -- "Cleaned package list: ${(j: :)packages}"
    print -rn -- "${(j: :)packages}" | command "${clipboard_write[@]}" || return
    log_dir="${XDG_DATA_HOME:-$HOME/.local/share}"
    command mkdir -p -- "$log_dir" || return
    print -r -- "$(date '+%Y-%m-%d %H:%M:%S') - ${(j: :)packages}" >> "$log_dir/cleanlist.log" || return
    print -r -- 'Select the package manager to use:'
    select pkg_manager in paru yay pacman; do
        case $pkg_manager in
            paru|yay) command "$pkg_manager" -S --needed -- "${packages[@]}"; return $? ;;
            pacman) command sudo pacman -S --needed -- "${packages[@]}"; return $? ;;
            *) print -ru2 -- 'Choose a listed package manager.' ;;
        esac
    done
}''' + data[end:]
    start = data.index(b'function yy() {\n')
    end = data.index(b'\n}', start) + 2
    return data[:start] + b'''function yy() {
    local tmp cwd
    local -i status_code
    tmp=$(command mktemp -t 'yazi-cwd.XXXXXX') || return
    {
        command yazi "$@" --cwd-file="$tmp"
        status_code=$?
        (( status_code == 0 )) || return "$status_code"
        cwd=$(<"$tmp")
        if [[ -n "$cwd" && "$cwd" != "$PWD" ]]; then
            builtin cd -- "$cwd"
        fi
    } always {
        command rm -f -- "$tmp"
    }
}''' + data[end:]
