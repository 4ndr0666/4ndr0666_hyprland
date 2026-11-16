#!/usr/bin/env python3
"""Build the single-file read-only Hyprland lock/logout collector."""
import argparse,ast,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def build(ref,output):
    commit=subprocess.check_output(['git','-C',str(ROOT),'rev-parse',ref+'^{commit}'],text=True).strip()
    def blob(path):return subprocess.check_output(['git','-C',str(ROOT),'show',commit+':'+path])
    raw=blob('scripts/collect_idle_origin.py').split(b'\ndef collect():',1)[0]+b'\n'+blob('scripts/session_actions_capture_runtime.py');ast.parse(raw.decode())
    output=Path(output)
    if output.exists() and output.read_bytes()!=raw:raise ValueError('Use a new artifact path')
    output.write_bytes(raw);output.chmod(0o700);return dict(candidate=commit,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),path=str(output))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-ref',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(build(a.source_ref,a.output),indent=2))
