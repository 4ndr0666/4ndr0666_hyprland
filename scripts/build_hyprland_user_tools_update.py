#!/usr/bin/env python3
"""Build a deterministic standalone user-local update from a recorded Pi capture.

Author API: --report captured/report.json --source-ref COMMIT --output update.py
The receiver only runs the generated file as their normal user, without a repo.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
FILES={
    '.config/hypr/UserConfigs/UserKeybinds.lua':'config/hypr/UserConfigs/UserKeybinds.lua',
    '.config/hypr/scripts/KeyHints.sh':'config/hypr/scripts/KeyHints.sh',
    '.config/4ndr0tools/4ndr0pac/4ndr0pac':'config/4ndr0tools/4ndr0pac/4ndr0pac',
    '.config/4ndr0tools/4ndr0pac/4ndr0pac.sh':'config/4ndr0tools/4ndr0pac/4ndr0pac.sh',
    '.config/4ndr0tools/4ndr0pac/rollback_plan.py':'config/4ndr0tools/4ndr0pac/rollback_plan.py',
    '.config/4ndr0tools/4ndr0pac/repository_setup.py':'config/4ndr0tools/4ndr0pac/repository_setup.py',
    '.config/4ndr0tools/wl-media/wl-media':'config/4ndr0tools/wl-media/wl-media',
    '.config/4ndr0tools/wl-media/media_ipc.py':'config/4ndr0tools/wl-media/media_ipc.py'}
ALIASES={'4ndr0pac':'.config/4ndr0tools/4ndr0pac/4ndr0pac','wl-media':'.config/4ndr0tools/wl-media/wl-media','wofi_media.sh':'.config/4ndr0tools/wl-media/wl-media'}
ANCHORS=['hypr/hyprland.lua','hypr/configs/Keybinds.lua','hypr/configs/Startup_Apps.lua','hypr/UserScripts/4ndr0init.sh','hypr/UserScripts/KeyHints.sh']


def digest(data):return hashlib.sha256(data).hexdigest()
def blob(ref,name):return subprocess.check_output(['git','-C',str(ROOT),'show',f'{ref}:{name}'],timeout=30)


def known_baseline(source,sha):
    revisions=subprocess.check_output(['git','-C',str(ROOT),'log','--all','--format=%H','--',source],text=True,timeout=30).splitlines()
    for revision in revisions:
        try:
            if digest(blob(revision,source))==sha:return True
        except subprocess.CalledProcessError:
            continue
    return False


def build(report,ref,output):
    candidate=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',f'{ref}^{{commit}}'],text=True,timeout=30).strip()
    if report.get('collector_sha256')!='56087d28d28e77f08b7d7fdda1708dd1a23e9643f496a178dda1296569b03ece':
        raise ValueError('unrecognized baseline collector; review this capture before building')
    payload={}
    for target,source in FILES.items():
        label=target.removeprefix('.config/')
        before=report['files'][label]
        if before.get('symlink'):raise ValueError('baseline symlink needs explicit review: '+label)
        if before['exists'] and not known_baseline(source,before['sha256']):
            raise ValueError('custom baseline requires separate migration review: '+label)
        expected={'kind':'file','sha256':before['sha256']} if before['exists'] else {'kind':'absent'}
        data=blob(candidate,source)
        payload[target]={'data':base64.b64encode(data).decode(),'sha256':digest(data),'before':expected,
                         'mode':0o700 if source.endswith(('/4ndr0pac','/4ndr0pac.sh','/wl-media','/KeyHints.sh')) else 0o600}
    anchors={}
    for name in ANCHORS:
        row=report['files'][name]
        if not row.get('exists') or row.get('symlink'):raise ValueError('missing/unreviewed runtime anchor: '+name)
        if not known_baseline('config/'+name,row['sha256']):raise ValueError('custom anchor requires review: '+name)
        anchors['.config/'+name]={'kind':'file','sha256':row['sha256']}
    for name in ALIASES:
        row=report['files']['local-bin/'+name]
        if row['exists'] or row['symlink']:
            path=Path(row.get('path',''))
            if not path.is_absolute() or path.parts[-3:]!=('.local','bin',name):
                raise ValueError('existing command path requires explicit review: '+name)
            home=path.parents[2]
            source=report['files'][ALIASES[name].removeprefix('.config/')]
            if not (row['exists'] and row['symlink'] and row.get('executable')
                    and source['exists'] and not source['symlink']
                    and row.get('link_target')==str(home/ALIASES[name])
                    and row.get('sha256')==source.get('sha256')):
                raise ValueError('existing command differs from canonical alias; preserved: '+name)
    data=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    config={'schema_version':1,'candidate':candidate,'baseline_report_sha256':digest(json.dumps(report,sort_keys=True).encode()),
            'host':report['host'],'machine':report['machine'],'uid':report['uid'],
            'payload':base64.b64encode(data).decode(),'payload_sha256':digest(data),'anchors':anchors,'aliases':ALIASES,
            'collector':base64.b64encode(blob(candidate,'scripts/collect_hyprland_integration.py')).decode()}
    encoded=base64.b64encode(json.dumps(config,sort_keys=True,separators=(',',':')).encode()).decode()
    runtime=(Path(__file__).with_name('user_tools_update_runtime.py')).read_text()
    content=('#!/usr/bin/env python3\n'+runtime+'\nCONFIG=json.loads(base64.b64decode("'+encoded+'"))\nif __name__=="__main__":raise SystemExit(main(CONFIG))\n').encode()
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists() and output.read_bytes()!=content:raise ValueError('existing kit differs; choose a new output name')
    if not output.exists():
        with output.open('xb') as stream:stream.write(content)
        output.chmod(0o700)
    return {'path':str(output),'sha256':digest(content),'bytes':len(content),'candidate':candidate,'target_host':config['host'],'files':len(FILES),'aliases':len(ALIASES),'payload_sha256':config['payload_sha256']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--report',type=Path,required=True);parser.add_argument('--source-ref',required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build(json.loads(args.report.read_text()),args.source_ref,args.output),indent=2))
if __name__=='__main__':main()
