"""Replace only LF's three reviewed bookmark chooser entry points."""
import re


def transform_lf_bookmarks(raw):
    command = b'"$HOME/.local/bin/bm-route"'
    for name, verb in ((b'moveto', b'move'), (b'copyto', b'copy')):
        pattern = rb'(?m)^cmd '+name+rb' \$\{\{\n.*?^\}\}'
        replacement = b'cmd '+name+b' ${{\n    '+command+b' '+verb+b' --lf-selection --confirm\n}}'
        raw, count = re.subn(pattern, lambda _: replacement, raw, flags=re.S)
        if count != 1:
            raise ValueError('Expected exactly one reviewed LF '+name.decode()+' command')
    raw, count = re.subn(rb'(?m)^map J \$lf -remote [^\n]+$', b'map J $'+command+b' jump', raw)
    if count != 1:
        raise ValueError('Expected one reviewed LF bookmark jump')
    return raw
