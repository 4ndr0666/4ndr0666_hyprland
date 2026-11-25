"""Transform only the reviewed bookmark callers and four self-references."""
import re

ZSH = '.config/zsh/'
PROFILE = ZSH+'.zprofile'
ALIAS = ZSH+'aliasrc'
LF_RC = '.config/lf/lfrc'
NSXIV = '.config/nsxiv/exec/key-handler'
TABLES = ('bm-dirs', 'bm-files')
OUTPUTS = ('shortcutrc','shortcutenvrc','zshnameddirrc','lf-shortcutrc','vim-shortcuts.vim')


def replace_one(data, old, new):
    if data.count(old)!=1:
        raise ValueError('Bookmark migration anchor missing or ambiguous')
    return data.replace(old,new,1)


def move_file_bookmarks(data):
    for key, before, after in [
        (b'bf', b'shell/bm-files', b'zsh/bm-files'),
        (b'bd', b'shell/bm-dirs', b'zsh/bm-dirs'),
        (b'cfa', b'shell/aliasrc', b'zsh/aliasrc'),
        (b'cfp', b'shell/profile', b'zsh/.zprofile'),
    ]:
        pattern = rb'(?m)^('+key+rb'\s+[^\n]*?)/'+before+rb'(?=\s|$)'
        data, count = re.subn(pattern, lambda match: match[1]+b'/'+after, data)
        if count!=1:
            raise ValueError('Expected one reviewed '+key.decode()+' self-reference')
    return data


REFRESH = b'''# The bookmark generator and all interactive shell consumers share this root.
_4ndr0666_load_shortcuts() {
    local bookmark_root="${XDG_CONFIG_HOME:-$HOME/.config}/zsh" bookmark_output
    for bookmark_output in shortcutrc shortcutenvrc zshnameddirrc; do
        [[ -r "$bookmark_root/$bookmark_output" ]] || return 1
    done
    for bookmark_output in shortcutrc shortcutenvrc zshnameddirrc; do
        source "$bookmark_root/$bookmark_output" || return
    done
}
unalias ref 2>/dev/null || true
ref() {
    "$HOME/.local/bin/shortcuts" && _4ndr0666_load_shortcuts
}
_4ndr0666_load_shortcuts || true'''


def update_aliases(data):
    old = [line for line in data.splitlines() if line.startswith(b"alias ref='shortcuts ") and b'/shellz/shortcutrc' in line]
    if len(old)!=1:
        raise ValueError('Expected the reviewed bookmark refresh alias')
    data = replace_one(data, old[0], REFRESH)
    return replace_one(data, b'        cd "$dir" || exit\n    else\n        echo "Directory not found: $dir"', b'''        builtin cd -- "$dir"
    else
        print -ru2 -- "Directory not found: $dir"
        return 1''')


def update_profile(data):
    return replace_one(data, b'[ ! -f "$XDG_CONFIG_HOME/shell/shortcutrc" ] && setsid -f shortcuts >/dev/null 2>&1',
        b'''if [[ ! -f "$ZDOTDIR/shortcutrc" || ! -f "$ZDOTDIR/shortcutenvrc" ||
      ! -f "$ZDOTDIR/zshnameddirrc" || ! -f "$ZDOTDIR/lf-shortcutrc" ||
      ! -f "$ZDOTDIR/vim-shortcuts.vim" ]]; then
    "$HOME/.local/bin/shortcuts"
fi''')


def update_lfrc(data):
    return replace_one(data, b'source "~/.config/lf/shortcutrc"', b'source "~/.config/zsh/lf-shortcutrc"')


def update_nsxiv(data):
    start = b'''#!/bin/sh
case "${1:-}" in
    1) exec "$HOME/.local/bin/bm-route" copy --graphical ;;
    2) exec "$HOME/.local/bin/bm-route" move --graphical ;;
esac
'''
    data = replace_one(data, b'#!/bin/sh\n', start)
    data, count = re.subn(rb'(?ms)^\t"[12]"\)\n.*?^\t\t;;\n', b'', data)
    if count!=2:
        raise ValueError('Expected two reviewed nsxiv bookmark routes')
    return data
