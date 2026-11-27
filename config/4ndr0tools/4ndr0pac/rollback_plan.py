#!/usr/bin/env python3
"""Plan exact reversals from pacman log records before executing transactions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

EVENT = re.compile(r'^\[[^\]]+\] \[ALPM\] (installed|removed|upgraded|downgraded|reinstalled) ([a-zA-Z0-9@._+:-]+) \(([^()]+)\)$')

def command(*args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise RuntimeError(f'{args[0]} failed ({p.returncode}): {p.stderr.strip()}')
    return p.stdout

def events(lines):
    result = []
    for index, line in enumerate(lines):
        m = EVENT.fullmatch(line.strip())
        if not m:
            continue
        action, package, version = m.groups()
        if action in {'upgraded', 'downgraded'}:
            pair = version.split(' -> ')
            if len(pair) != 2:
                raise ValueError(f'Malformed version transition: {line}')
            before, after = pair
        elif action == 'installed':
            before, after = None, version
        elif action == 'removed':
            before, after = version, None
        else:
            before = after = version
        result.append({'id':index, 'line':line.strip(), 'package':package, 'before':before, 'after':after})
    return result

def desired_states(history, selected, installed):
    by_id = {e['id']:e for e in history}
    if not selected or len(selected) != len(set(selected)) or any(i not in by_id for i in selected):
        raise ValueError('Invalid or duplicate rollback selection')
    desired = {}
    for package in {by_id[i]['package'] for i in selected}:
        chosen = sorted((by_id[i] for i in selected if by_id[i]['package'] == package), key=lambda e:e['id'])
        subsequent = [e for e in history if e['package'] == package and e['id'] >= chosen[0]['id']]
        if [e['id'] for e in chosen] != [e['id'] for e in subsequent]:
            raise ValueError(f'{package}: select every subsequent change to reverse this history')
        for left, right in zip(chosen, chosen[1:]):
            if left['after'] != right['before']:
                raise ValueError(f'{package}: discontinuous package history')
        if installed.get(package) not in {chosen[-1]['after'], chosen[0]['before']}:
            raise ValueError(f'{package}: installed state differs from the selected history')
        desired[package] = chosen[0]['before']
    return desired

def make_plan(history, selected, installed, archives, metadata):
    desired = desired_states(history, selected, installed)
    needed = {(name, version) for name,version in desired.items() if version is not None and installed.get(name) != version}
    found = {}
    for path in archives:
        identity = metadata(path)
        if identity in needed and identity not in found:
            found[identity] = str(path)
    missing = needed - found.keys()
    if missing:
        raise ValueError('Required cached versions missing: '+', '.join(f'{n}={v}' for n,v in sorted(missing)))
    return {'remove':sorted(n for n,v in desired.items() if v is None and n in installed),
            'install':[found[key] for key in sorted(needed)], 'desired':desired}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--query',default='')
    parser.add_argument('--flag',action='append',default=[])
    args = parser.parse_args()
    log = Path(command('pacman-conf','LogFile').strip())
    history = events(log.read_text().splitlines())
    if not history:
        print('No reversible package events found.'); return 0
    display = '\n'.join(f"{e['id']}\t{e['line']}" for e in history)
    picker = subprocess.run(['fzf','--multi','--tac','--delimiter=\t','--with-nth=2..','--query',args.query,
                             '--header=Select changes to reverse; include all later changes for each package'],
                            input=display,text=True,capture_output=True)
    if picker.returncode in {1,130}: return 0
    if picker.returncode: raise RuntimeError(f'Picker failed ({picker.returncode})')
    selected = [int(line.split('\t',1)[0]) for line in picker.stdout.splitlines()]
    installed = dict(line.split(' ',1) for line in command('pacman','-Q').splitlines())
    caches = [Path(line) for line in command('pacman-conf','CacheDir').splitlines() if line]
    aur_cache = Path(os.environ.get('AURDEST',str(Path.home()/'.cache/pacaur')))
    if aur_cache.is_dir(): caches.append(aur_cache)
    archives = []
    for cache in caches:
        if not cache.is_dir(): continue
        archives.extend(p for p in cache.glob('**/*.pkg.tar.*') if p.is_file() and not p.name.endswith('.sig'))
    def metadata(path):
        # Query archive metadata rather than guessing identities from filenames.
        value = command('pacman','-Qp','--',str(path)).strip().split(' ',1)
        if len(value) != 2: raise ValueError(f'Invalid archive metadata: {path}')
        return tuple(value)
    plan = make_plan(history,selected,installed,sorted(archives),metadata)
    hashes = {p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in plan['install']}
    state = Path(os.environ.get('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'4ndr0pac'
    state.mkdir(parents=True,exist_ok=True)
    import tempfile
    evidence = Path(tempfile.mkdtemp(prefix='rollback-',dir=state))
    report = dict(plan, before=installed, hashes=hashes, commands=[], status='PLANNED')
    def save():
        tmp=evidence/'plan.new'; tmp.write_text(json.dumps(report,indent=2)+'\n'); tmp.replace(evidence/'plan.json')
    save()
    print(json.dumps(plan,indent=2)); print('Recovery record:',evidence)
    if not plan['install'] and not plan['remove']: print('Already at requested state.'); return 0
    print('This reverses package transactions, not user files or filesystem snapshots.')
    if plan['install'] and plan['remove']:
        print('Two transactions are required; a later failure can leave a partial rollback recorded above.')
    if input('Apply this exact rollback plan? [y/N] ').strip().lower() not in {'y','yes'}: return 130
    # Refresh identities immediately before changing packages; pacman owns its database lock.
    current = dict(line.split(' ',1) for line in command('pacman','-Q').splitlines())
    if current != installed: raise RuntimeError('Installed packages changed after planning; rerun')
    for path,digest in hashes.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest: raise RuntimeError('Cached archive changed after planning')
    try:
        for operation, targets in [('-U',plan['install']),('-R',plan['remove'])]:
            if not targets: continue
            cmd=['sudo','pacman',*args.flag,operation,'--',*targets]
            result=subprocess.run(cmd)
            report['commands'].append({'argv':cmd,'exit':result.returncode});save()
            if result.returncode:
                report['status']='PARTIAL_OR_FAILED';save();return result.returncode
        final=dict(line.split(' ',1) for line in command('pacman','-Q').splitlines())
        if any(final.get(n)!=v for n,v in plan['desired'].items()): raise RuntimeError('Final package state does not match plan')
        report['status']='COMPLETED';save();return 0
    except BaseException:
        report['status']='INTERRUPTED_OR_FAILED';save();raise

if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError,EOFError) as exc:
        print(f'Rollback stopped: {exc}',file=sys.stderr);sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
