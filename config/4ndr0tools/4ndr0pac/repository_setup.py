#!/usr/bin/env python3
"""Signed repository bootstrap, with explicit configuration recovery records.

Package and keyring transactions are not filesystem-atomic. Failures retain a
journal and the original configuration; no package rollback is fabricated.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile

FINGERPRINTS = {
    'chaotic': 'EF925EA60F33D0CB85C44AD13056513887B78AEB',
    'cachyos': '882DCFE48E2051D48E2562ABF3B607488DB35A47',
}
SECTION = re.compile(r'^\s*\[([^\]]+)\]\s*(?:#.*)?$')

def run(*args, capture=False, timeout=None):
    return subprocess.run(args, check=True, text=True, capture_output=capture, timeout=timeout)

def primary_fingerprints(colons):
    result=[]; primary=False
    for line in colons.splitlines():
        fields=line.split(':')
        if fields[0]=='pub': primary=True
        elif fields[0]=='sub': primary=False
        elif fields[0]=='fpr' and primary:
            result.append(fields[9]);primary=False
    return result

def managed(section, provider):
    return section=='chaotic-aur' if provider=='chaotic' else section=='cachyos' or section.startswith('cachyos-')

def configure(text, provider, action, variant='v3'):
    if provider not in FINGERPRINTS or action not in {'add','remove'}:
        raise ValueError('Unsupported repository operation')
    if variant not in {'v3','v4','znver4'}: raise ValueError('Unsupported ISA variant')
    lines=text.splitlines(keepends=True)
    active=[m.group(1) for line in lines if (m:=SECTION.fullmatch(line.strip()))]
    if 'options' not in active: raise ValueError('Missing [options] section')
    if action=='add' and any(managed(x,provider) for x in active): return text
    if action=='remove':
        kept=[];skip=False
        for line in lines:
            if m:=SECTION.fullmatch(line.strip()): skip=managed(m.group(1),provider)
            if not skip: kept.append(line)
        return ''.join(kept)
    if provider=='chaotic':
        return text.rstrip()+'\n\n[chaotic-aur]\nInclude = /etc/pacman.d/chaotic-mirrorlist\n'
    mirror='v4' if variant=='znver4' else variant
    sections=[f'cachyos-{variant}',f'cachyos-core-{variant}',f'cachyos-extra-{variant}']
    block=''.join(f'[{name}]\nInclude = /etc/pacman.d/cachyos-{mirror}-mirrorlist\n\n' for name in sections)
    block+='[cachyos]\nInclude = /etc/pacman.d/cachyos-mirrorlist\n\n'
    # Insert before distribution repositories, never inside [options].
    for i,line in enumerate(lines):
        if (m:=SECTION.fullmatch(line.strip())) and m.group(1)!='options':
            lines.insert(i,block);return ''.join(lines)
    return text.rstrip()+'\n\n'+block

def atomic_replace(path, data, mode, uid, gid):
    fd,name=tempfile.mkstemp(prefix='.4ndr0pac-',dir=path.parent)
    temp=Path(name)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data);stream.flush();os.fchmod(stream.fileno(),mode)
            os.fchown(stream.fileno(),uid,gid);os.fsync(stream.fileno())
        os.replace(temp,path)
        dfd=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    finally: temp.unlink(missing_ok=True)

def restore_if_unchanged(path, expected, original, stat):
    if not path.is_symlink() and path.read_bytes()==original:
        return
    if path.is_symlink() or path.read_bytes()!=expected:
        raise RuntimeError('Configuration changed concurrently; preserved live file and recovery backup')
    atomic_replace(path,original,stat.st_mode & 0o7777,stat.st_uid,stat.st_gid)

def download(url,dest):
    run('curl','--fail','--location','--proto','=https','--proto-redir','=https',
        '--connect-timeout','15','--max-time','180','--output',str(dest),url,timeout=190)

def verify_key(key, home, fingerprint):
    colons=run('gpg','--homedir',str(home),'--batch','--with-colons','--show-keys',str(key),capture=True,timeout=30).stdout
    if primary_fingerprints(colons)!=[fingerprint]: raise RuntimeError('Unexpected bootstrap key fingerprint')
    run('gpg','--homedir',str(home),'--batch','--import',str(key),capture=True,timeout=30)

def package_urls(provider,work):
    if provider=='chaotic':
        base='https://cdn-mirror.chaotic.cx/chaotic-aur/'
        return [base+n+'.pkg.tar.zst' for n in ['chaotic-keyring','chaotic-mirrorlist']]
    # Read filenames from the current official repository index. Each payload is
    # independently signature-verified before it can reach the package manager.
    base='https://mirror.cachyos.org/repo/x86_64/cachyos/'
    index=work/'cachyos.db';download(base+'cachyos.db',index)
    wanted={'cachyos-keyring','cachyos-mirrorlist','cachyos-v3-mirrorlist','cachyos-v4-mirrorlist','pacman'}
    found={}
    with tarfile.open(index) as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith('/desc'): continue
            if member.size>1048576: raise ValueError('Oversized repository descriptor')
            lines=archive.extractfile(member).read().decode().splitlines()
            values={lines[i][1:-1]:lines[i+1] for i in range(len(lines)-1) if lines[i].startswith('%') and lines[i].endswith('%')}
            if values.get('NAME') in wanted:
                name=values.get('FILENAME','')
                if not re.fullmatch(r'[A-Za-z0-9@._+:-]+\.pkg\.tar\.(zst|xz)',name): raise ValueError('Invalid repository filename')
                if values['NAME'] in found: raise ValueError('Duplicate bootstrap package')
                found[values['NAME']]=base+name
    if set(found)!=wanted: raise RuntimeError('Repository index lacks required bootstrap packages')
    return [found[n] for n in sorted(wanted)]

def isa_variant():
    output=run('/lib/ld-linux-x86-64.so.2','--help',capture=True,timeout=15).stdout
    if 'x86-64-v4 (supported, searched)' in output:
        if shutil.which('gcc'):
            p=run('gcc','-march=native','-Q','--help=target',capture=True,timeout=30)
            if re.search(r'\bznver[45]\b',p.stdout): return 'znver4'
        return 'v4'
    if 'x86-64-v3 (supported, searched)' in output:return 'v3'
    raise RuntimeError('CachyOS optimized repositories require x86-64-v3 or newer')

def transaction(provider,action,config=Path('/etc/pacman.conf'),state=Path('/var/lib/4ndr0pac')):
    if config.is_symlink(): raise RuntimeError('Symlink pacman configuration requires explicit migration')
    original=config.read_bytes();stat=config.stat()
    variant=isa_variant() if provider=='cachyos' and action=='add' else 'v3'
    proposed=configure(original.decode(),provider,action,variant).encode()
    if proposed==original:
        print('Repository configuration already matches the requested state.');return
    state.mkdir(mode=0o700,parents=True,exist_ok=True)
    work=Path(tempfile.mkdtemp(prefix='repository-',dir=state));work.chmod(0o700)
    (work/'pacman.conf.before').write_bytes(original)
    report={'provider':provider,'action':action,'status':'PREPARING','commands':[],
            'original_sha256':hashlib.sha256(original).hexdigest(),'package_changes_may_remain':False}
    def save():
        p=work/'journal.new';p.write_text(json.dumps(report,indent=2)+'\n');p.replace(work/'journal.json')
    def execute(*args):
        save();p=subprocess.run(args);report['commands'].append({'argv':list(args),'exit':p.returncode});save()
        if p.returncode:raise subprocess.CalledProcessError(p.returncode,args)
    save();print('Repository recovery record:',work,flush=True)
    written=False
    try:
        if action=='add':
            home=work/'gnupg';home.mkdir(mode=0o700);key=work/'bootstrap.asc';fingerprint=FINGERPRINTS[provider]
            download('https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x'+fingerprint,key)
            verify_key(key,home,fingerprint)
            packages=[]
            for i,url in enumerate(package_urls(provider,work)):
                package=work/('package-'+str(i)+'.pkg.tar.zst');signature=Path(str(package)+'.sig')
                download(url,package);download(url+'.sig',signature)
                run('gpg','--homedir',str(home),'--batch','--verify',str(signature),str(package),timeout=60)
                packages.append(str(package))
            report['package_changes_may_remain']=True;save()
            execute('pacman-key','--add',str(key));execute('pacman-key','--lsign-key',fingerprint)
            execute('pacman','-U','--needed','--',*packages)
        if config.read_bytes()!=original: raise RuntimeError('Pacman configuration changed during preparation; live file preserved')
        candidate=work/'pacman.conf.candidate';candidate.write_bytes(proposed)
        run('pacman-conf','--config',str(candidate),capture=True,timeout=30)
        written=True
        atomic_replace(config,proposed,stat.st_mode & 0o7777,stat.st_uid,stat.st_gid)
        report['status']='CONFIGURED';report['package_changes_may_remain']=True;save()
        execute('pacman','-Syyuu' if action=='remove' else '-Syu')
        if action=='remove' and provider=='cachyos':
            execute('pacman','-S','core/pacman')
            packages=run('pacman','-Qqn',capture=True,timeout=60).stdout.splitlines()
            if packages:execute('pacman','-S','--',*packages)
            installed=set(run('pacman','-Qq',capture=True,timeout=60).stdout.splitlines())
            remove=sorted(installed & {'cachyos-keyring','cachyos-mirrorlist','cachyos-v3-mirrorlist','cachyos-v4-mirrorlist'})
            if remove:execute('pacman','-R','--',*remove)
            execute('pacman-key','--delete',FINGERPRINTS[provider])
        report['status']='COMPLETED';save()
    except BaseException:
        report['status']='FAILED'
        if written:
            try:restore_if_unchanged(config,proposed,original,stat);report['config_restored']=True
            except (OSError,RuntimeError) as exc:report['config_restored']=False;report['recovery_error']=str(exc)
        save();print('Stopped; inspect recovery journal:',work/'journal.json',flush=True);raise

def main():
    parser=argparse.ArgumentParser();parser.add_argument('provider',choices=FINGERPRINTS);parser.add_argument('action',choices=['add','remove']);args=parser.parse_args()
    if os.geteuid()!=0:raise RuntimeError('Repository changes require sudo')
    if platform.machine()!='x86_64':raise RuntimeError('This repository workflow supports x86_64 only')
    os.umask(0o077)
    with open('/run/lock/4ndr0pac-repositories.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);transaction(args.provider,args.action)

if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as exc:
        print('Repository setup failed:',exc,file=__import__('sys').stderr);raise SystemExit(1)
