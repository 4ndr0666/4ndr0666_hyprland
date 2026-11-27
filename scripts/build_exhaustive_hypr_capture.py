#!/usr/bin/env python3
"""Build a read-only capture of every named file in the user's exhaustive tree."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = 'tests/fixtures/personal-paths/exhaustive-tree-20261116.json'
GUARDS = '''
_original_owned_source = owned_source

def owned_source(path):
    home = Path.home()
    if not path.is_relative_to(home):
        raise ValueError('Source outside home')
    parent = home
    for part in path.parent.relative_to(home).parts:
        parent = parent / part
        if parent.is_symlink():
            raise ValueError('Symlink parent preserved without following: ' + str(parent))
    identity, raw = _original_owned_source(path)
    total = getattr(owned_source, 'total_bytes', 0) + (len(raw) if raw is not None else 0)
    if total > 16 * 1024 * 1024:
        raise ValueError('Aggregate source capture limit reached; file not included')
    owned_source.total_bytes = total
    return identity, raw

def capture_lock_logs(report, blobs):
    runtime_name = os.environ.get('XDG_RUNTIME_DIR', '')
    report['runtime_context'] = {'XDG_RUNTIME_DIR': runtime_name}
    report['lock_logs'] = []
    if not runtime_name:
        return
    runtime = Path(runtime_name)
    try:
        info = runtime.lstat()
        if not runtime.is_absolute() or not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Runtime directory is not owned/private; logs not read')
        report['runtime_context']['mode'] = stat.S_IMODE(info.st_mode)
        matches = []
        deadline = time.monotonic() + 2
        for index, path in enumerate(runtime.iterdir()):
            if index >= 4096 or time.monotonic() > deadline:
                raise ValueError('Runtime log scan exceeded bound')
            if re.fullmatch(r'gup-manual-lock-[A-Za-z0-9_-]+[.]log', path.name):
                matches.append((path.lstat().st_mtime_ns, path))
        for _, path in sorted(matches, reverse=True)[:3]:
            try:
                identity, raw = _original_owned_source(path)
                report['lock_logs'].append({'name': path.name, **identity})
                if raw is not None:
                    blobs['diagnostics/' + path.name] = raw
            except (OSError, ValueError) as error:
                report['lock_logs'].append({'name': path.name, 'error': str(error)})
    except (OSError, ValueError) as error:
        report['lock_logs_error'] = str(error)
'''


def build(ref, output):
    ref = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref + '^{commit}'], text=True, timeout=15).strip()
    def blob(name):
        return subprocess.check_output(['git', '-C', str(ROOT), 'show', ref + ':' + name], timeout=15)
    tree = json.loads(blob(FIXTURE))
    paths = tree['files']
    if len(paths) != 398 or len(set(paths)) != len(paths):
        raise ValueError('Exhaustive tree inventory drift')
    if any(Path(p).is_absolute() or any(part in ['', '.', '..'] for part in p.split('/')) for p in paths):
        raise ValueError('Noncanonical tree path')
    base = blob('scripts/collect_idle_origin.py').split(b'\ndef collect():', 1)[0].decode()
    runtime = blob('scripts/session_actions_capture_runtime.py').decode()
    marker = '\ndef collect_actions():'
    if runtime.count(marker) != 1:
        raise ValueError('Capture runtime boundary changed')
    setup = GUARDS + '\nFILES=sorted(set(FILES+' + repr(['.config/hypr/' + p for p in paths]) + '))\n'
    runtime = runtime.replace(marker, setup + marker)
    marker = '    home=Path.home().resolve(strict=True);blobs={};report='
    if runtime.count(marker) != 1:
        raise ValueError('Capture budget boundary changed')
    runtime = runtime.replace(marker, '    owned_source.total_bytes=0\n' + marker)
    marker = "    report['idle_processes']=process_context();"
    if runtime.count(marker) != 1:
        raise ValueError('Capture diagnostics boundary changed')
    runtime = runtime.replace(marker, "    report['tree_scope']={'files':398,'tree_sha256':" + repr(tree['source_tree_sha256']) + ", 'policy':'Every named file, outer and nested, captured separately; no same-name substitution. Private sources stay in the returned archive.'}\n    capture_lock_logs(report,blobs)\n" + marker)
    runtime = runtime.replace("prefix='session-actions-review-'", "prefix='hypr-full-review-'")
    raw = (base + '\n' + runtime).encode()
    ast.parse(raw.decode())
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and output.read_bytes() != raw:
        raise ValueError('Artifact differs; choose another path')
    output.write_bytes(raw)
    output.chmod(0o700)
    return dict(candidate=ref, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(), path=str(output))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-ref', required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(build(args.source_ref, args.output), indent=2))
