#!/usr/bin/env python3
"""KEY_HINT_ACTIONS_V1: fixed Lua actions for the window behind the hint dialog."""
import argparse
import json
import os
import re
import subprocess
import sys

ACTIONS = {
    'killactive': 'hl.dsp.window.close({window=selector})',
    'fullscreen': 'hl.dsp.window.fullscreen({window=selector})',
    'fake fullscreen': 'hl.dsp.window.fullscreen({mode="maximized",window=selector})',
    'togglefloating': 'hl.dsp.window.float({action="toggle",window=selector})',
    'setprop active opaque toggle': 'hl.dsp.window.set_prop({prop="opaque",value="toggle",window=selector})',
    'pseudo': 'hl.dsp.window.pseudo({action="toggle",window=selector})',
    'cyclenext': 'hl.dsp.window.cycle_next({next=true})',
    'layoutmsg removemaster': 'hl.dsp.layout("removemaster")',
    'layoutmsg addmaster': 'hl.dsp.layout("addmaster")',
    'layoutmsg swapwithmaster': 'hl.dsp.layout("swapwithmaster")',
}
EXTRA = ('workspaceopt allfloat', 'splitratio 0.3', 'toggle_layout', 'hyprctl exit')
DISPATCH = (
    'local function dispatch(action) '
    'local result=hl.dispatch(action); '
    'if type(result)=="table" then assert(result.ok,result.error) '
    'else assert(result~=false,"Dispatcher rejected action") end end; '
)


def run(*args):
    p = subprocess.run(['hyprctl', *args], capture_output=True, text=True, timeout=10)
    if p.returncode:
        raise ValueError('Hyprland command failed: '+p.stderr.strip()[:300])
    return p.stdout


def context():
    signature = os.environ.get('HYPRLAND_INSTANCE_SIGNATURE', '')
    display = os.environ.get('WAYLAND_DISPLAY', '')
    if not signature or not display:
        raise ValueError('No current Hyprland graphical session')
    return signature, display


def capture():
    signature, display = context()
    window = json.loads(run('-j', 'activewindow'))
    workspace = json.loads(run('-j', 'activeworkspace'))
    if not isinstance(window, dict) or not isinstance(workspace, dict):
        raise ValueError('Invalid Hyprland window or workspace reply')
    return dict(signature=signature, display=display, address=window.get('address'),
                pid=window.get('pid'), workspace=workspace.get('id'))


def code(action, snapshot):
    if action not in (*ACTIONS, *EXTRA):
        raise ValueError('Unknown hint action')
    if (snapshot.get('signature'), snapshot.get('display')) != context():
        raise ValueError('Hint belongs to another graphical session')
    if action == 'hyprctl exit':
        return DISPATCH + 'dispatch(hl.dsp.exit())'
    if action == 'toggle_layout':
        return 'local l=hl.get_config("general.layout"); assert(l=="master" or l=="dwindle","Unsupported current layout"); hl.config({general={layout=l=="master" and "dwindle" or "master"}})'
    address, pid, workspace = (snapshot.get(k) for k in ['address', 'pid', 'workspace'])
    if not isinstance(address, str) or not re.fullmatch(r'0x[0-9a-fA-F]+', address) or type(pid) is not int or pid <= 0 or type(workspace) is not int:
        raise ValueError('No valid original window/workspace; preserved windows')
    prefix = (DISPATCH + 'local selector="address:'+address+'"; local w=hl.get_window(selector); '
              'assert(w and w.pid=='+str(pid)+',"Original window changed"); '
              'local ws=hl.get_active_workspace(); '
              'assert(ws and ws.id=='+str(workspace)+' and w.workspace and w.workspace.id==ws.id,"Workspace changed"); ')
    if action == 'workspaceopt allfloat':
        return prefix+'for _,v in pairs(hl.get_workspace_windows(ws)) do dispatch(hl.dsp.window.float({action="toggle",window="address:"..v.address})) end'
    if action == 'splitratio 0.3':
        body = 'local l=hl.get_config("general.layout"); assert(l=="master" or l=="dwindle","Unsupported layout"); dispatch(hl.dsp.layout(l=="master" and "mfact +0.3" or "splitratio +0.3"))'
    elif action == 'cyclenext':
        body = ('if hl.get_config("general.layout") == "master" then dispatch(hl.dsp.layout("cyclenext")) '
                'else dispatch(' + ACTIONS[action] + ') end')
    else:
        body = 'dispatch('+ACTIONS[action]+')'
    if action in ['cyclenext', 'splitratio 0.3'] or action.startswith('layoutmsg '):
        prefix += (
            'dispatch(hl.dsp.focus({window=selector})); '
            'local focused=hl.get_active_window(); '
            'assert(focused and "address:"..focused.address==selector and focused.pid==w.pid,"Original window not focused"); '
        )
    return prefix+body


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=[*ACTIONS, *EXTRA], nargs='?')
    p.add_argument('--capture', action='store_true', help='read-only pre-dialog context')
    args = p.parse_args()
    if args.capture:
        print(json.dumps(capture())); return 0
    if not args.action:
        p.error('action required')
    raw = sys.stdin.read(65537)
    if len(raw) > 65536:
        raise ValueError('Oversized hint context')
    snapshot = json.loads(raw)
    if not isinstance(snapshot, dict):
        raise ValueError('Invalid hint context')
    payload = code(args.action, snapshot)
    # eval clears diagnostic storage; preserve pre-existing errors instead.
    if run('configerrors').strip():
        raise ValueError('Existing configuration errors; preserved diagnostics')
    reply = run('eval', payload)
    if reply.strip() != 'ok':
        raise ValueError('Hyprland rejected action: '+reply.strip()[:300])
    if args.action != 'hyprctl exit' and run('configerrors').strip():
        raise ValueError('Hyprland reported action diagnostics; inspect configerrors')
    print(json.dumps(dict(status='APPLIED', action=args.action)))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print('Key hints: '+str(error), file=sys.stderr)
        raise SystemExit(1)
