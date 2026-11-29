"""Exercise the maintained Bash callers with a disposable compositor model."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
HYPR = ROOT / 'config/hypr'
SCRIPT = HYPR / 'scripts/Dropterminal.sh'
PROVIDER = r'''
import json, os, re, subprocess, sys
from pathlib import Path

fixture = Path(os.environ['FIXTURE_DIR'])
state = fixture/'clients.json'
clients = json.loads(state.read_text())
verb, *args = sys.argv[1:]
if verb == 'clients':
    print(json.dumps(clients))
    sys.exit(0)
if verb == 'monitors':
    print(json.dumps([dict(x=0,y=0,width=1920,height=1080,scale=1,name='fixture',focused=True)]))
    sys.exit(0)
if verb == 'activeworkspace':
    print('{"id":1,"name":"1"}')
    sys.exit(0)
assert verb == 'dispatch', verb
payload = args[0]
with (fixture/'dispatch.log').open('a') as log:
    log.write(payload + '\n')
if 'hl.dsp.exec_cmd' in payload:
    token = re.search(r'HYPR_DROPTERMINAL_TOKEN=([a-f0-9-]{36})',payload)[1]
    assert '"special:scratchpad silent"' in payload
    process = subprocess.Popen(
        [sys.executable,'-c','import time;time.sleep(60)'],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        env={**os.environ,'HYPR_DROPTERMINAL_TOKEN':token},
    )
    with (fixture/'pids').open('a') as pids:
        pids.write(f'{process.pid}\n')
    clients.append(dict(address='0x'+format(process.pid,'x'), pid=process.pid,
                        workspace=dict(name='special:scratchpad'), pinned=False,
                        floating=True,size=[1248,702],at=[0,0]))
else:
    addressed = re.search(r'address:(0x[a-f0-9]+)',payload)[1]
    client, = [item for item in clients if item['address']==addressed]
    assert str(client['pid']) in (fixture/'pids').read_text().splitlines(), payload
    if 'follow = false' in payload:
        ws = re.search(r'workspace = "([^"]+)"',payload)[1]
        client['workspace']['name'] = ws
    elif 'hl.dsp.window.pin' in payload:
        client['pinned'] = not client['pinned']
    elif 'hl.dsp.window.float' in payload:
        assert 'action = "set"' in payload
        client['floating'] = True
    elif 'hl.dsp.window.move' in payload:
        client['at'] = [int(value) for value in re.search(r'x = (-?\d+), y = (-?\d+)',payload).groups()]
    elif 'hl.dsp.window.resize' in payload:
        client['size'] = [int(value) for value in re.search(r'x = (\d+), y = (\d+)',payload).groups()]
    else:
        assert 'hl.dsp.focus' in payload, payload
state.write_text(json.dumps(clients))
print('ok')
'''


class Dropterminal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.addCleanup(self.stop_fixture_processes)
        self.state = self.root/'clients.json'
        self.state.write_text('[]')
        (self.root/'dispatch.log').touch()
        mock = self.root/'hyprctl'
        mock.write_text(f'#!{sys.executable}\n'+PROVIDER)
        mock.chmod(0o700)
        sleep = self.root/'sleep'
        sleep.write_text('#!/bin/sh\nexit 0\n')
        sleep.chmod(0o700)
        self.env = {**os.environ,'PATH':str(self.root)+':'+os.environ['PATH'],
                    'FIXTURE_DIR':str(self.root),'XDG_RUNTIME_DIR':str(self.root),
                    'HYPRLAND_INSTANCE_SIGNATURE':'fixture'}

    def stop_fixture_processes(self):
        for pid in (self.root/'pids').read_text().splitlines() if (self.root/'pids').exists() else ():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except ProcessLookupError:
                pass

    def invoke(self,*args):
        p = subprocess.run(['bash',str(SCRIPT),*args],env=self.env,
                           capture_output=True,text=True,timeout=15)
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(self.state.read_text())

    def dispatches(self):
        return (self.root/'dispatch.log').read_text().splitlines()

    def test_startup_preloads_once_without_showing_then_hotkey_toggles_same_window(self):
        startup = (HYPR/'configs/Startup_Apps.lua').read_text()
        self.assertIn('shell_quote(scriptsDir .. "/Dropterminal.sh") .. " --preload kitty"',startup)
        keybinds = (HYPR/'configs/Keybinds.lua').read_text()
        self.assertIn('"/Dropterminal.sh " .. term',keybinds)
        first, = self.invoke('--preload','kitty')
        self.assertEqual(first['workspace']['name'],'special:scratchpad')
        self.assertFalse(first['pinned'])
        self.assertEqual(len(self.dispatches()),1)
        self.assertEqual(self.invoke('--preload','kitty'),[first])
        self.assertEqual(len(self.dispatches()),1)
        shown, = self.invoke('kitty')
        self.assertEqual(shown['address'],first['address'])
        self.assertEqual(shown['workspace']['name'],'1')
        self.assertTrue(shown['pinned'])
        self.assertEqual(shown['size'],[1248,702])
        self.assertIn('hl.dsp.focus',self.dispatches()[-1])
        hidden, = self.invoke('kitty')
        self.assertEqual(hidden['address'],first['address'])
        self.assertEqual(hidden['workspace']['name'],'special:scratchpad')
        self.assertFalse(hidden['pinned'])

    def test_recycled_address_and_unrelated_scratchpad_client_are_preserved(self):
        first, = self.invoke('--preload','kitty')
        unrelated = {**first,'pid':os.getpid()}
        self.state.write_text(json.dumps([unrelated]))
        kept, replacement = self.invoke('--preload','kitty','-e','zsh')
        self.assertEqual(kept,unrelated)
        self.assertNotEqual(replacement['pid'],first['pid'])
        self.assertEqual(replacement['workspace']['name'],'special:scratchpad')
        self.assertEqual(len(self.dispatches()),2)
        self.assertIn('kitty -e zsh',self.dispatches()[-1])


if __name__ == '__main__':
    unittest.main(verbosity=2)
