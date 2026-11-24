#!/usr/bin/env python3
"""Build menu preferences and the confirmed personal Thunar path correction."""
import argparse
import json
from pathlib import Path
from build_link_dispatch_update import configuration
from build_rofibeats_update import render

THUNAR='.config/Thunar/uca.xml'
BEFORE='7bace245d8454a046d8c9d71f55637238300a98315ace0a582165c0648e43c8e'
AFTER='cf642de767110f2945c95df4252d78a7b5a438784c85b1182beb4c199e9f4387'
PREPARE='''
def prepare_thunar_path(data, home):
    name = data['metadata']['thunar_path']
    parents(home, home/name)
    raw = repair_source(home/name)
    pin = digest(raw)
    before, after = data['metadata']['thunar_pins']
    if pin == before:
        if raw.count(b'/home/andor/') != 1:
            raise ValueError('Thunar path anchor differs; preserved')
        raw = raw.replace(b'/home/andor/', b'/home/andro/')
    elif pin != after:
        raise ValueError('Unreviewed Thunar XML preserved: ' + name)
    if digest(raw) != after:
        raise ValueError('Thunar transformation differs; preserved')
    encoded = base64.b64encode(raw).decode()
    data['metadata']['files'][name] = {pin: encoded, after: encoded}
'''


def build(ref, output):
    ref, meta, config = configuration(ref)
    meta['files'][THUNAR] = {}
    meta.update(thunar_path=THUNAR, thunar_pins=[BEFORE, AFTER], receipt_prefix='menu-preferences-review-')
    meta['protected']=sorted(set(meta['protected'])-{THUNAR})
    config.update(description='Apply requested feh, Zathura and text editor menu preferences and the confirmed Thunar path correction.',
                  scope='Four dispatcher payload files and one exact Thunar XML path correction; no other companion configurations changed.')
    return render(ref,output,meta,config,extra=PREPARE.encode(),main='file_repair_main(DATA, prepare_thunar_path)')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-ref',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(build(args.source_ref,args.output),indent=2))
