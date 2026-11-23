#!/usr/bin/env python3
"""Build the scoped launch adapter for the installed stig package."""
import argparse
import base64
import json
from pathlib import Path

from build_local_bin_update import BIN, KNOWN_BIN_NAMES, MEDIA
from build_rofibeats_update import blob, render, resolve_ref, sha

BASE='2d98b60309b10427a121ec225a68c074f6d84692'
MANAGER='.config/4ndr0tools/transmission/manager.py'
ADAPTER='.config/4ndr0tools/transmission/stig_compat.py'


def build(ref,output):
    ref=resolve_ref(ref)
    files={}
    for name in (MANAGER,ADAPTER):
        source='config/4ndr0tools/transmission/'+Path(name).name
        raw=blob(ref,source)
        encoded=base64.b64encode(raw).decode()
        before=sha(blob(BASE,source)) if name==MANAGER else 'absent'
        files[name]={before:encoded,sha(raw):encoded}
    captured=json.loads(blob(ref,'tests/fixtures/personal-paths/full-desktop-20261116/receipt-pins.json'))
    protected=set(captured['paths'])|{BIN+n for n in KNOWN_BIN_NAMES}|{
        '.config/hypr/configs/TouchpadControl.lua','.config/hypr/scripts/KeyHintActions.py',
        '.config/hypr/scripts/RofiBeats.py','.config/4ndr0tools/newsboat/downloads.py',
        *(MEDIA+n for n in ('wl-media','media_ipc.py','migrated-directories')),
        *('.config/4ndr0tools/bashmount/'+n for n in ('launch.py','bashmount','COPYING')),
        '.config/waybar/config','.config/waybar/configs/[TOP] 4ndr0bar','.config/waybar/UserModules',
    }
    meta=dict(candidate=ref,hosts=['theworkpc'],loaders=[captured['loader_sha256']],files=files,
              protected=sorted(protected-files.keys()),receipt_prefix='stig-compat-review-',
              providers=['python3','stig','transmission-remote','waybar'])
    config=dict(candidate=ref,allow_package_install=False,required_commands=['python3','bash'],
                require_prompt_toolkit=False,unchanged_status='ALREADY_REPAIRED',next_session_command=None,
                description='Repair the stig text-layout return through the existing launcher.',
                help_epilog='python3 update.py applies the file repair. Use --plan or --rollback FILE as needed.',
                scope='The Transmission manager and one process-local stig adapter.')
    return render(ref,output,meta,config)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(build(a.source_ref,a.output),indent=2))
