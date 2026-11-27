"""Test the bashmount entry points without operating a block device."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
LAUNCH=ROOT/'config/4ndr0tools/bashmount/launch.py'
spec=importlib.util.spec_from_file_location('bashmount_launcher',LAUNCH)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Launch(unittest.TestCase):
    def test_terminal_context_and_configured_terminal_argument_boundaries(self):
        for tty,terminal,want in [
            (True,None,['/usr/bin/bashmount']),
            (False,"kitty --class 'disk menu'",['kitty','--class','disk menu','-e','/usr/bin/bashmount']),
            (False,'gnome-terminal',['gnome-terminal','--','/usr/bin/bashmount']),
            (False,'wezterm',['wezterm','start','--','/usr/bin/bashmount']),
        ]:
            env={} if terminal is None else {'TERMINAL':terminal}
            with self.subTest(tty=tty,terminal=terminal), mock.patch.dict(os.environ,env,clear=True),                  mock.patch.object(sys,'argv',['launch.py']),                  mock.patch.object(sys.stdin,'isatty',return_value=tty),                  mock.patch.object(sys.stdout,'isatty',return_value=tty),                  mock.patch.object(module.shutil,'which',side_effect=lambda n:'/usr/bin/'+n),                  mock.patch.object(module.os,'execvp') as execute:
                module.main()
                execute.assert_called_once_with(want[0],want)

    def test_check_uses_bundled_provider_without_opening_anything(self):
        with mock.patch.object(sys,'argv',['launch.py','--check']),              mock.patch.object(module.shutil,'which',side_effect=lambda n:None if n in ('bashmount','eject','udisksctl') else '/bin/'+n),              mock.patch.object(module.os,'execvp') as execute,              mock.patch('builtins.print') as output:
            self.assertEqual(module.main(),0)
            state=json.loads(output.call_args.args[0])
            self.assertEqual(state['command'],['bash',str(LAUNCH.with_name('bashmount'))])
            self.assertFalse(state['udisksctl'])
            execute.assert_not_called()

    def test_real_bundled_menu_can_quit_with_no_devices(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in ('lsblk','findmnt','clear','tput'):
                path=root/name
                path.write_text('#!/bin/sh\nexit 0\n')
                path.chmod(0o700)
            config=root/'config/bashmount/config'
            config.parent.mkdir(parents=True)
            config.write_text('udisks=0\ncolourize=0\npretty=0\n')
            env={**os.environ,'HOME':d,'XDG_CONFIG_HOME':str(root/'config'),'PATH':f'{d}:/usr/bin:/bin','TERM':'xterm'}
            p=subprocess.run(['bash',str(LAUNCH.with_name('bashmount'))],input='q\n',text=True,capture_output=True,env=env,timeout=5)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertIn('unmount',p.stdout)

    def test_upstream_and_license_identities(self):
        expected={'bashmount':'26d37c9bb6199e850d45f8f602be73d40f38dd44','COPYING':'d511905c1647a1e311e8b20d5930a37a9c2531cd'}
        for name,pin in expected.items():
            p=subprocess.run(['git','hash-object',str(LAUNCH.with_name(name))],capture_output=True,text=True,check=True)
            self.assertEqual(p.stdout.strip(),pin)
        p=subprocess.run(['bash',str(LAUNCH.with_name('bashmount')),'--version'],capture_output=True,text=True,timeout=5)
        self.assertEqual(p.stdout.strip(),'4.3.2')


if __name__=='__main__':
    unittest.main(verbosity=2)
