#!/usr/bin/env python3
"""Build the guarded bashmount substitution for the reviewed desktop helpers."""

import argparse
import base64
import json
from pathlib import Path

from build_local_bin_update import KNOWN_BIN_NAMES, BIN, MEDIA
from build_rofibeats_update import blob, render, resolve_ref, sha


PINS = {
    BIN+'mounter': '7f188381e8cca45744f5e2b4fdb118e07381a0168932576819610573fa82e38b',
    BIN+'unmounter': 'd215ceb006f19a8d86837cae59240ff6b10ee8fc7845cc3df8674984f0d12485',
    '.config/hypr/UserScripts/bashMountScript.sh': '85632af0edb0c535964a20d4ac83869eb9c79ba208dc96023931ea50f84014bb',
}
BACKEND = '.config/4ndr0tools/bashmount/'


def build(ref, output):
    ref=resolve_ref(ref)
    sources={name: ('scripts/local-bin-tooling/'+Path(name).name if name.startswith(BIN)
                    else 'config/hypr/UserScripts/bashMountScript.sh') for name in PINS}
    sources.update({BACKEND+name:'config/4ndr0tools/bashmount/'+name for name in ('launch.py','bashmount','COPYING')})
    files={}
    for name,source in sources.items():
        raw=blob(ref,source)
        encoded=base64.b64encode(raw).decode()
        files[name]={PINS.get(name,'absent'):encoded,sha(raw):encoded}
    executable=sorted(set(PINS)|{BACKEND+'launch.py',BACKEND+'bashmount'})
    captured=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected=set(captured['paths'])|{BIN+n for n in KNOWN_BIN_NAMES}|{
        '.config/hypr/configs/TouchpadControl.lua','.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py','.config/4ndr0tools/newsboat/downloads.py',
        *(MEDIA+n for n in ('wl-media','media_ipc.py','migrated-directories')),
    }
    meta=dict(candidate=ref,hosts=['theworkpc'],loaders=[captured['loader_sha256']],files=files,
              executable_paths=executable,creation_modes={n:0o755 for n in executable},
              protected=sorted(protected-set(files)),receipt_prefix='bashmount-review-',
              providers=['python3','bash','bashmount','kitty','lsblk','findmnt','udisksctl','eject'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],
                require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,
                description='Use bashmount from the existing mount and unmount entry points.',
                help_epilog='python3 update.py applies files. Use --plan or --rollback FILE as needed.',
                scope='Three reviewed launchers and bashmount support files. The original NAS helper remains separate.')
    return render(ref,output,meta,config)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref',required=True)
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    print(json.dumps(build(a.source_ref,a.output),indent=2))
