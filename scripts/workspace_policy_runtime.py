"""Locked, package-free selection for reviewed workspace policy variants.

Used by the author-side builder and embedded with the shared transaction runtime.
No Lua or user configuration is executed while discovering the target.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import socket


def select_workspace_config(metadata, config, home, inspect, check_parents):
    if os.geteuid()==0:
        raise ValueError('Run as the normal desktop user, without sudo')
    hostname=socket.gethostname()
    if hostname.split('.',1)[0] not in metadata['hosts']:
        raise ValueError('workspace policy target is not one of the two authorized machines')
    home=home.resolve(strict=True)
    loader=home/'.config/hypr/hyprland.lua';check_parents(home,loader)
    actual=inspect(loader)
    if actual.get('kind')!='file' or actual.get('sha256') not in metadata['loaders']:
        raise ValueError('unrecognized Lua loader; preserved: '+str(loader))
    payload={}
    for relative,variants in metadata['files'].items():
        path=home/relative;check_parents(home,path);before=inspect(path)
        if before.get('kind')!='file' or before.get('sha256') not in variants:
            raise ValueError('unreviewed workspace file; preserved: '+str(path)+'; identity='+json.dumps(before,sort_keys=True))
        data=base64.b64decode(variants[before['sha256']],validate=True)
        payload[relative]={'data':base64.b64encode(data).decode(),'sha256':hashlib.sha256(data).hexdigest(),
                           'before':{'kind':'file','sha256':before['sha256']},'mode':before['mode']}
    raw=json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
    return {**config,'host':hostname,'uid':os.getuid(),'machine':platform.machine(),
            'anchors':{'.config/hypr/hyprland.lua':{'kind':'file','sha256':actual['sha256']}},
            'aliases':{},'payload':base64.b64encode(raw).decode(),'payload_sha256':hashlib.sha256(raw).hexdigest()}
