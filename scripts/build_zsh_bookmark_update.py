#!/usr/bin/env python3
"""Build the guarded cutover for theworkpc's bookmarks and their consumers."""
import argparse
import base64
import json
from pathlib import Path

from build_link_dispatch_update import configuration
from build_rofibeats_update import blob, render, sha
from build_lf_bookmark_update import HELPER, LF_RESULT, ROUTE
from zsh_bookmark_transform import ALIAS, LF_RC, NSXIV, OUTPUTS, PROFILE, TABLES, ZSH

from zsh_startup_transform import FUNCTIONS, INPUTRC, LEGACY_INPUTRC, ZSHRC

BASE = '009f67a1fd9d22b49bb9368bcb400a114d1d9f99'
PREVIOUS_RELEASE = '25cf36a1d8f604edf73400434fd6a8b9eec2323d'
GENERATOR = '.config/4ndr0tools/lf/shortcuts.py'
SHORTCUTS = '.local/bin/shortcuts'
PINS = {
    PROFILE: ('d25bd44d71b3c9e6e1cd6be7f872d5fe2f669ec29b2bde2ed9775c3b4ef47506','4a7505e8260fac3c5c31cd44ada2988976660cb055854da4cd5927bacc5d9b50'),
    ZSHRC: ('baa1f6458d7991d1aac80f71358de534c933e67f21d78f2eaa6f39bc4048888b','b64a3f310c82744d346898b5354794cff3db8adcbeb19acfc1aef466432c22d0'),
    FUNCTIONS: ('39ca0e4ef0e9f53a82ed083731095abcac7eb68422bd7fdb713ef58faa4ec1e9','a00f7953e202ef21f94a27e63de283de3f7b69b5924cab22468d81cbb935045f'),
    ALIAS: ('1fd2e4962488a7e0340bdb8d3a43356dea421df212110a9363dec259520175cb','0d83e6ba9d3fbdefad2065bb42dd2b3d3ccec14f4091aeadea82335683ac0fc9'),
    NSXIV: ('ab7753e7b68e85fdea2be6dacf1a2d1fa4718e054b1a23d5e08ca5e3efe9060b','aefe325750787c25fe48ed89c5c68b0bc2a1497babec1d1bb3d19042e970ba0d'),
    LF_RC: (LF_RESULT,'f6b2c6fa736d29a0b4224715b394eaf620c05cf8e7c59163b030a6e20df9b2db'),
}
PRIOR_FUNCTIONS = '651d9fd9a5a509367d23ae5b050f1d1efd8bb8868c89377a70c13cc0e575337e'
OLD_TABLES = {
    'bm-dirs':'d3e23193aaa66d2702820c1f054f27d6ab5762ed3941f19cb265e7333e703eb4',
    'bm-files':'c541d50f43fe9dfbed630dc84d8d7d45db23655d8c766e8209e892a876efdf80',
}
BM_FILES_RESULT = 'ba6e9310fda4dcf586b71447577a355b5ea4b5dab524b9a4815fc4733b86e0b6'
PREPARE = '''
def prepare_zsh_bookmarks(data, home):
    meta = data['metadata']
    cfg = home/'.config'
    if Path(os.environ.get('XDG_CONFIG_HOME') or cfg) != cfg:
        raise ValueError('Update targets the reviewed ~/.config layout')
    def read(path):
        parents(home, home/path)
        return repair_source(home/path)
    def payload(path, body, *pins):
        encoded = base64.b64encode(body).decode()
        meta['files'][path] = dict.fromkeys((*pins, digest(body)), encoded)
    consumers = {
        PROFILE:lambda raw: update_profile_environment(update_profile(raw)),
        ZSHRC:update_zshrc, FUNCTIONS:update_functions,
        ALIAS:update_aliases, LF_RC:update_lfrc, NSXIV:update_nsxiv,
    }
    route = home/meta['route_path']
    if digest(read(meta['route_path'])) != meta['route_pin'] or not route.stat().st_mode & 0o100:
        raise ValueError('Reviewed executable bm-route required; preserved: ' + str(route))
    for name, transform in consumers.items():
        raw = read(name)
        pin = digest(raw)
        before, after = meta['consumer_pins'][name]
        if pin == before:
            raw = transform(raw)
        elif name == FUNCTIONS and pin == meta['prior_functions']:
            raw = update_directory_history(raw)
        elif pin != after:
            raise ValueError('Unreviewed configuration preserved: ' + name)
        if digest(raw) != after:
            raise ValueError('Unexpected transformed content: ' + name)
        payload(name, raw, pin)
    try:
        legacy_input = read(LEGACY_INPUTRC)
    except FileNotFoundError:
        pass
    else:
        payload(INPUTRC, legacy_input, 'absent')
    tables = {}
    for name in TABLES:
        legacy = '.config/shell/'+name
        raw = read(legacy)
        if digest(raw) != meta['table_pins'][name]:
            raise ValueError('Unreviewed bookmark table preserved: ' + legacy)
        if name == 'bm-files':
            raw = move_file_bookmarks(raw)
            if digest(raw) != meta['bm_files_result']:
                raise ValueError('Unexpected bookmark target rewrite')
        tables[name] = raw
        payload(ZSH+name, raw, 'absent')
    env = {**os.environ, 'HOME':str(home), 'ZDOTDIR':str(cfg/'zsh'), 'XDG_CONFIG_HOME':str(cfg)}
    dirs, files = [parse_bookmarks(tables[name].decode(errors='surrogateescape'), name, env, strict=True) for name in TABLES]
    previous_vim = render_shortcuts(dirs, files, legacy_vim=True)['vim-shortcuts.vim']
    for name, content in render_shortcuts(dirs, files).items():
        pins = ('absent', digest(previous_vim.encode(errors='surrogateescape'))) if name == 'vim-shortcuts.vim' else ('absent',)
        payload(ZSH+name, content.encode(errors='surrogateescape'), *pins)
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    files = {name:{} for name in (*PINS, *(ZSH+n for n in (*TABLES,*OUTPUTS)))}
    bodies = {}
    for name, src, before in [
        (HELPER,'bookmarks.py',sha(blob(BASE,'config/4ndr0tools/lf/bookmarks.py'))),
        (GENERATOR,'shortcuts.py','absent'),
        (SHORTCUTS,'shortcuts','2b5210c9e92bad6dcb4a6755cf83b93447ceb9592631a49fa2ba784007fe6454'),
    ]:
        raw = blob(ref,'config/4ndr0tools/lf/'+src)
        bodies[src] = raw
        previous = sha(blob(PREVIOUS_RELEASE,'config/4ndr0tools/lf/'+src))
        files[name] = dict.fromkeys((before,previous,sha(raw)),base64.b64encode(raw).decode())
    meta.update(route_path=ROUTE, route_pin='0a75bd47c970e92fc0b90abe5eee4925725aa0d34969ef2bf1f2b1122ece6ce7',
                files=files, consumer_pins=PINS, prior_functions=PRIOR_FUNCTIONS,
                table_pins=OLD_TABLES, bm_files_result=BM_FILES_RESULT,
                receipt_prefix='zsh-bookmarks-review-', providers=['zsh','lf','python3','fzf','rofi','dmenu','cp','mv','nvim'],
                executable_paths=[SHORTCUTS,NSXIV],
                receipt_hash_only=[*PINS,INPUTRC,*(ZSH+n for n in (*TABLES,*OUTPUTS))],
                creation_modes={name:0o600 for name in [INPUTRC,*(ZSH+n for n in (*TABLES,*OUTPUTS))]})
    meta['protected'] = sorted((set(meta['protected']) | {
        '.config/4ndr0tools/dispatch/open.py', '.local/bin/linkhandler', '.local/bin/dmenuhandler', '.local/bin/wl-handler',
        '.config/Thunar/uca.xml', '.config/Thunar/scripts/playdir.sh', '.config/4ndr0tools/thunar/actions.py',
        '.config/hypr/UserScripts/WallpaperSelect.sh', '.config/hypr/scripts/WallustAwww.sh',
        '.config/hypr/scripts/Refresh.sh', '.config/lf/shortcutrc', '.config/nvim/shortcuts.vim', ROUTE,
        *(f'.config/shell/{name}' for name in (*TABLES, *OUTPUTS[:3])),
        *(f'.config/shellz/{name}' for name in (*TABLES, *OUTPUTS[:3])),
        LEGACY_INPUTRC
    }) - files.keys())
    config.update(required_commands=['python3','bash','zsh'], description='Consolidate the reviewed bookmark tables and consumers under Zsh.',
                  scope='Zsh startup and reviewed helpers, canonical bookmark files, LF and nsxiv call sites.')
    # Reuse the same parser and renderer as the installed tools. Only load
    # their checked-in definitions, and keep the updater's main untouched.
    parser = bodies['bookmarks.py'].split(b'\ndef main():',1)[0]
    renderer = bodies['shortcuts.py'].split(b'\ndef update_outputs(',1)[0]
    renderer = renderer.replace(b'from bookmarks import read_bookmarks\n',b'',1)
    transform = blob(ref,'scripts/zsh_bookmark_transform.py')
    startup = blob(ref,'scripts/zsh_startup_transform.py')
    startup = startup.replace(b'from zsh_bookmark_transform import ZSH, replace_one\n',b'',1)
    extra = b'\n'.join((b'',parser,renderer,transform,startup,PREPARE.encode()))
    return render(ref,output,meta,config,extra=extra,main='file_repair_main(DATA, prepare_zsh_bookmarks)')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(build(args.source_ref,args.output),indent=2))
