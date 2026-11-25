"""Repair reviewed Python helpers while preserving workstation interpreter precedence."""

from zsh_bookmark_transform import replace_one

SYSTEM_PIP = b'''syspip() {
    PIP_REQUIRE_VIRTUALENV="" /usr/bin/python3 -m pip "$@"
}
syspip2() {
    PIP_REQUIRE_VIRTUALENV="" /usr/bin/python2 -m pip "$@"
}
syspip3() {
    syspip "$@"
}

'''

VENV_HELPERS = '''# Activate a named environment under the same root as 4ndr0service.
py() {
    local name="${1:-venv}" dir link="$PWD/env"
    local base="${VENV_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/virtualenv}"
    if [[ "$name" == */* || "$name" == . || "$name" == .. ]]; then
        name=$(builtin cd -- "$name" && print -r -- "${PWD:t}") || return
    fi
    if [[ -z "$name" || "$name" == */* || "$name" == . || "$name" == .. ]]; then
        print -ru2 -- 'Expected a virtualenv name or an existing project directory.'
        return 1
    fi
    dir="$base/$name"
    if [[ ! -e "$dir" && ! -L "$dir" ]]; then
        command mkdir -p -- "$base" || return
        print -r -- "Creating virtualenv: $name"
        command python3 -m venv --system-site-packages "$dir" || return
    fi
    if [[ ! -r "$dir/bin/activate" ]]; then
        print -ru2 -- "Virtualenv activation file unavailable: $dir/bin/activate"
        return 1
    fi
    source "$dir/bin/activate" || return
    [[ ${PS1-} == '💀 '* ]] || PS1="💀 ${PS1-}"
    if [[ ! -e "$link" && ! -L "$link" ]]; then
        command ln -sT -- "$dir" "$link" || print -ru2 -- "Virtualenv active. Could not create: $link"
    fi
}

pycd() {
    py "${1:-venv}" || return
    [[ -n ${VIRTUAL_ENV:-} ]] || return 1
    builtin cd -- "$VIRTUAL_ENV"
}

'''.encode()


def repair_python_profile(raw):
    line = b'export PIP_DOWNLOAD_CACHE="${XDG_CACHE_HOME}/pip/"'
    return replace_one(raw, line, line+b'\nexport PIP_CACHE_DIR="${PIP_CACHE_DIR:-$PIP_DOWNLOAD_CACHE}"')


def repair_python_aliases(raw):
    start = raw.index(b'syspip() {\n')
    end = raw.index(b'# FIGLET BANNER', start)
    raw = raw[:start] + SYSTEM_PIP + VENV_HELPERS + raw[end:]
    start = raw.index(b'chpython() {\n')
    end = raw.index(b'\nchboot() {', start)
    return raw[:start] + b'''chpython() {
    local site_packages_dir
    site_packages_dir=$(/usr/bin/python3 -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))') || return
    site_packages_dir=$(command realpath -e -- "$site_packages_dir") || return
    if [[ "$site_packages_dir" != /usr/lib/python<->.<->/site-packages || ! -d "$site_packages_dir" ]]; then
        print -ru2 -- "Unexpected system site-packages path: $site_packages_dir"
        return 1
    fi
    print -r -- "Setting ownership and permissions for: $site_packages_dir"
    command sudo chown -R root:root -- "$site_packages_dir" || return
    command sudo chmod -R 755 -- "$site_packages_dir"
}
''' + raw[end:]


def repair_recent_directories(raw):
    # Directory history records visits, including return visits to the same path.
    for name in (b'DIR_HISTORY_BACK', b'DIR_HISTORY_FORWARD'):
        raw = replace_one(raw, b'typeset -gUa '+name, b'typeset -ga +U '+name)
    return raw
