#!/usr/bin/env python3
"""Build the exact-input follow-up for MPV logging and window policy."""

import argparse
import base64
import json
from pathlib import Path

from build_rofibeats_update import blob, render, resolve_ref, sha

TARGET = '.config/mpv/mpv.conf'
POLICY = '.config/mpv/scripts/desktop-policy.lua'
BEFORE = 'a009ce0aa1f451034a3d8cb89891c9874be97e8dc341a4600b3887fd8e3b0636'
AFTER = '68018d03bd507ab175d48ea4e2d75ad42dd2f3a14e531cd017f16f7630f16c96'

PREPARE = r'''
def prepare_mpv_policy(data, home):
    cfg = home / '.config'
    if (Path(os.environ.get('XDG_CONFIG_HOME') or cfg) != cfg
            or Path(os.environ.get('MPV_HOME') or cfg / 'mpv') != cfg / 'mpv'):
        raise ValueError('Update targets the reviewed ~/.config/mpv profile')
    meta = data['metadata']
    target = meta['target']
    path = home / target
    parents(home, path)
    raw = repair_source(path)
    original = digest(raw)
    before, after = meta['pins']
    if original == before:
        for old, new in (
            (b'log-file="~~/cache/mpv.log"\n', b'# Desktop logs are assigned per player under XDG_RUNTIME_DIR.\n'),
            (b' profile-cond=pause\n profile-restore=copy\n ontop=no\n', b' profile-restore=copy\n ontop=no\n'),
            (b' profile-cond=fullscreen or window_maximized\n profile-restore=copy\n ontop\n', b' profile-restore=copy\n ontop\n'),
        ):
            if raw.count(old) != 1:
                raise ValueError('Reviewed logging or window profile differs')
            raw = raw.replace(old, new)
    elif original != after:
        raise ValueError('Unreviewed MPV config preserved: ' + target)
    if digest(raw) != after:
        raise ValueError('Unexpected MPV policy config output')
    meta['files'][target] = dict.fromkeys((before, after), base64.b64encode(raw).decode())
'''


def build(ref, output):
    ref = resolve_ref(ref)
    script = blob(ref, 'scripts/mpv/desktop-policy.lua')
    entries = {
        TARGET: None,
        POLICY: dict.fromkeys(('absent', sha(script)), base64.b64encode(script).decode()),
    }
    metadata = dict(
        candidate=ref, hosts=['theworkpc'], target=TARGET, pins=[BEFORE, AFTER], files=entries,
        receipt_prefix='mpv-policy-review-', receipt_hash_only=sorted(entries), providers=['mpv'],
        protected=[
            '.config/mpv/input.conf',
            '.config/mpv/scripts/desktop-ipc.lua',
            '.config/hypr/UserConfigs/UserKeybinds.lua',
        ],
    )
    config = dict(
        candidate=ref, allow_package_install=False, required_commands=['python3'],
        require_prompt_toolkit=False, unchanged_status='ALREADY_REPAIRED', next_session_command=None,
        description='Separate MPV logs and reconcile automatic on-top policy.',
        scope='The reviewed MPV config and one new desktop policy script.',
    )
    return render(ref, output, metadata, config, extra=PREPARE.encode(),
                  main='file_repair_main(DATA, prepare_mpv_policy)')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-ref', required=True)
    cli.add_argument('--output', required=True, type=Path)
    args = cli.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
