#!/usr/bin/env python3
"""Build a guarded update for the accepted theworkpc Zsh files."""

import argparse
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render
from build_zsh_bookmark_update import ALIAS, FUNCTIONS, PINS, PROFILE

AFTER = {
    PROFILE: 'ca451b54d207ced317c78d9b830f778ac5956338bf87476c956f40d078f4e5f3',
    ALIAS: 'da9eb065ff8cf0bc73358b478ed78e587acbeea46807c18859395aca4ce4a7e4',
    FUNCTIONS: '1b94fea8d012470a35402062d1efa33b0901c9dd67f45265295144f106d06fcf',
}
PREPARE = '''
def prepare_zsh_python(data, home):
    meta = data['metadata']
    cfg = home / '.config'
    if Path(os.environ.get('XDG_CONFIG_HOME') or cfg) != cfg:
        raise ValueError('Update targets the reviewed ~/.config/zsh layout')
    transforms = {PROFILE: repair_python_profile, ALIAS: repair_python_aliases,
                  meta['functions_path']: repair_recent_directories}
    for name, transform in transforms.items():
        before, after = meta['pins'][name]
        parents(home, home/name)
        raw = repair_source(home/name)
        original = digest(raw)
        if original == before:
            raw = transform(raw)
        elif original != after:
            raise ValueError('Unreviewed Zsh file preserved: ' + name)
        if digest(raw) != after:
            raise ValueError('Unexpected Zsh output: ' + name)
        encoded = base64.b64encode(raw).decode()
        meta['files'][name] = dict.fromkeys((original, after), encoded)
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    meta.update(files=dict.fromkeys(AFTER), functions_path=FUNCTIONS, pins={p: [PINS[p][1], AFTER[p]] for p in AFTER},
                executable_paths=[], providers=['zsh', 'python3', 'pipx', 'pyenv'],
                receipt_hash_only=list(AFTER), receipt_prefix='zsh-python-review-')
    meta['protected'] = sorted((set(meta['protected']) | {
        '.config/zsh/.zshrc', '.config/zsh/bm-dirs', '.config/zsh/bm-files',
        '.config/4ndr0service/config.json', '.config/lf/lfrc', '.config/nsxiv/exec/key-handler',
        '.config/nvim/init.vim', '.local/bin/shortcuts', '.local/bin/4ndr0service',
    }) - AFTER.keys())
    config.update(required_commands=['python3','bash','zsh'],
                  description='Repair Zsh Python helpers and directory history.',
                  scope='Only the reviewed Zsh .zprofile, aliasrc and functions.zsh.')
    transform = blob(ref,'scripts/zsh_python_transform.py')
    transform = transform.replace(b'from zsh_bookmark_transform import replace_one\n',b'',1)
    return render(ref, output, meta, config,
                  extra=b'\n'+blob(ref,'scripts/zsh_bookmark_transform.py')+transform+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_zsh_python)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
