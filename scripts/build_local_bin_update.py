#!/usr/bin/env python3
"""Build a guarded desktop update from the reviewed local-bin originals."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha


BASELINE = '9c807076f0984bb1a4e463f9d0c7a2672d706366'
BIN = '.local/bin/'
MEDIA = '.config/4ndr0tools/wl-media/'
ORIGINALS = {
    'wofi_media.sh': '9901ee77d14193fa46ba0ac71c0c0eafa1bffe60db303ec3b2f047a8035d60ef',
    'wl-media': 'dcf3b9e0b5a18385d9deb4235ed7a71896a1e681a7b23e5d00a11a02976b382c',
    'dmenumedia': 'bd660917ae5f8add0520ec68f37645f0adad36bac0c40c8b156e2b512552fd07',
    'getkeys': 'd7e3e441e5d3bfcc6d49d630aecbeda8190de510c6cfc98820b061a9ddbc2484',
    'rssadd': '2e56e13c45da2691e65c9f20be3b562e0157cc841374ea9824e417eb225c55af',
    'dmenuunicode': 'c1026f6a87d0bb70f15dbc6f819155ee1fe91191898d7dfd683676b6233cf8e7',
}
KNOWN_BIN_NAMES = '''
slider chardetect dmenupass opout tag dmenumountcifs xdg-terminal-exec wl-media
remaps dmenuhandler bm-route mounter otp shortcuts spellcheck wl-record yt-dlp
ifinstalled playallmpv torwrap noisereduce unmounter maimpick setbg linkhandler
pauseallmpv rssadd rssget peertubetorrent displayselect sysact transadd unix dmenurecord
qndl wl-handler 4ndr0pac getbib xrun rotdir getkeys getcomproot sd td-toggle lfub
4ndr0service booksplit compiler dmenuunicode podentr queueandnotify remapd
mkascii dmenumedia wofi_media.sh
'''.split()
MEDIA_NAMES = ('wofi_media.sh', 'wl-media', 'dmenumedia')
LOCAL_TRANSFORMS = {
    BIN+'rssget': dict(before='c432e0556780e9f39cbbc959f62ab23916d3078a4329b9638637bc027bb0eb36',
                      after='54b83196770d574f007f3c5218ea33282a7e403c3af0bdea0332e34a7427d617',
                      operation='repair_rssget'),
    BIN+'yt-dlp': dict(before='f24f178ee03e1e16f38985dadcc6778c9a2d4b3e27b53c13ab6ca022b8dd6f4b',
                      after='ff95fdb5d2fa5eea5141d46b3ca9caad582456da64fd1a104774f3c0eb265f1c',
                      operation='repair_ytdlp'),
    BIN+'dmenuhandler': dict(before='118e3d072870d4854c919f5beb329b9de1b0022d816e88ba6b699d707cd49356',
                           after='07efba066e60a19475a07b730d96d5ecdf4de6867bdf706657ed24caa8f8c973',
                           operation='repair_dmenuhandler'),
}


PREPARE = '''
def prepare_local_bin(data, home):
    meta = data['metadata']
    staged = meta['files']
    favorites = []
    target = home / meta['media_target']
    wrapper = base64.b64encode(MEDIA_LAUNCHER).decode()
    aliases = []
    for name in meta['media_names']:
        path = home / name
        parents(home, path)
        observed = identity(path)
        if observed['kind'] == 'symlink':
            link = Path(observed['target'])
            if not link.is_absolute():
                link = path.parent / link
            if Path(os.path.abspath(link)) != target:
                raise ValueError('Unreviewed launcher link preserved: ' + name)
            del staged[name]
            aliases.append(name)
            continue
        if observed['kind'] == 'absent':
            staged[name] = {'absent': wrapper, digest(MEDIA_LAUNCHER): wrapper}
            continue
        before = repair_source(path)
        pin = digest(before)
        if pin == meta['original_pins'][name]:
            favorites.extend(media_favorites(before))
        elif before != MEDIA_LAUNCHER:
            raise ValueError('Unreviewed media launcher preserved: ' + name)
        staged[name] = {pin: wrapper, digest(MEDIA_LAUNCHER): wrapper}
    name = meta['favorites']
    path = home / name
    parents(home, path)
    before = identity(path)
    if before['kind'] != 'absent':
        existing = repair_source(path).decode()
        if not set(favorites).issubset(existing.splitlines()):
            raise ValueError('Existing migrated directories would omit a reviewed favorite; preserved: ' + name)
        del staged[name]
        aliases.append(name)
    else:
        raw = ''.join(p + '\\n' for p in dict.fromkeys(favorites)).encode()
        encoded = base64.b64encode(raw).decode()
        staged[name] = {'absent': encoded, digest(raw): encoded}

    for name, pins in meta['local_transforms'].items():
        path = home / name
        parents(home, path)
        original = repair_source(path)
        pin = digest(original)
        if pin == pins['before']:
            repaired = globals()[pins['operation']](original)
        elif pin == pins['after']:
            repaired = original
        else:
            raise ValueError('Unreviewed local tool preserved: ' + name)
        if digest(repaired) != pins['after']:
            raise ValueError('Transformed local tool differs from source review: ' + name)
        encoded = base64.b64encode(repaired).decode()
        staged[name] = {pin: encoded, pins['after']: encoded}
    meta['protected'] = sorted(set(meta['protected']) | set(aliases))
'''


def build(ref, output):
    ref = resolve_ref(ref)
    transforms = blob(ref, 'scripts/local_bin_transforms.py')
    files = {}
    for name in ('wl-media','media_ipc.py'):
        source = 'config/4ndr0tools/wl-media/' + name
        decoded = blob(ref, source)
        encoded = base64.b64encode(decoded).decode()
        files[MEDIA + name] = {'absent': encoded, sha(blob(BASELINE,source)): encoded, sha(decoded): encoded}
    for name in ('getkeys','rssadd','dmenuunicode'):
        decoded = blob(ref,'scripts/local-bin-tooling/' + name)
        encoded = base64.b64encode(decoded).decode()
        files[BIN + name] = {ORIGINALS[name]:encoded,sha(decoded):encoded}
    files.update({BIN + name:{} for name in MEDIA_NAMES})
    files.update({name:{} for name in LOCAL_TRANSFORMS})
    files[MEDIA+'migrated-directories'] = {}
    desktop = json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected = set(desktop['paths']) | {BIN+name for name in KNOWN_BIN_NAMES} | {
        '.config/hypr/configs/TouchpadControl.lua', '.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py',
    }
    executable = sorted({name for name in files if name.startswith(BIN)} | {MEDIA+'wl-media'})
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], loaders=[desktop['loader_sha256']], files=files,
        media_target=MEDIA+'wl-media', media_names=[BIN+name for name in MEDIA_NAMES],
        favorites=MEDIA+'migrated-directories', original_pins={BIN+n:p for n,p in ORIGINALS.items()},
        local_transforms=LOCAL_TRANSFORMS, creation_modes={name:0o755 for name in executable},
        executable_paths=executable, protected=sorted(protected-set(files)), receipt_prefix='local-bin-review-',
        providers=['bash','python3','mpv','wofi','dmenu','rofi','wl-copy','wtype','notify-send','glow'],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3','bash'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Unify the media launchers and repair reviewed local-bin tools.',
        help_epilog=('Common commands:\n  python3 update.py                  # guarded file update\n'
                     '  python3 update.py --plan           # check applicability\n'
                     '  python3 update.py --rollback FILE  # restore using the printed journal'),
        scope=('Updates the three reviewed media entry points, their shared implementation, and the reviewed '
               'getkeys, dmenuunicode, rssadd, rssget, dmenuhandler and yt-dlp tools. Personal media directory data is '
               'derived locally. Installation only writes files and a private receipt.'),
    )
    return render(ref, output, metadata, config, extra=b'\n'+transforms+PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_local_bin)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref', required=True)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    print(json.dumps(build(arguments.source_ref, arguments.output), indent=2))
