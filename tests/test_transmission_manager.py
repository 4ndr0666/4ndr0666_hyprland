"""Verify torrent arguments, lifecycle and native Waybar output with inert peers."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
LIB=ROOT/'config/4ndr0tools/transmission'
sys.path.insert(0,str(LIB))
spec=importlib.util.spec_from_file_location('transmission_manager',LIB/'manager.py')
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

def result(code=0,stdout=''):
    return subprocess.CompletedProcess([],code,stdout,'')


class Transmission(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home=Path(t.name)
        self.env=mock.patch.dict(os.environ,{'XDG_STATE_HOME':str(self.home/'state')})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_multiple_uri_inputs_and_leading_dash_file_are_each_added_once(self):
        file=self.home/'-literal name.torrent'
        file.write_bytes(b'fixture')
        with mock.patch.object(m,'ensure'),mock.patch.object(m,'remote',return_value=result()) as remote,              mock.patch.object(m,'notify'),mock.patch.object(m,'refresh'):
            self.assertEqual(m.add([file.as_uri(),'magnet:?xt=urn:btih:abc','https://example.invalid/path?a=*']),0)
            self.assertEqual(remote.call_args_list,[mock.call('--add',str(file)),mock.call('--add','magnet:?xt=urn:btih:abc'),
                                                   mock.call('--add','https://example.invalid/path?a=*')])
        with mock.patch.object(m,'ensure') as ensure:
            with self.assertRaises(ValueError):
                m.add(['ftp://foreign.invalid/file'])
            ensure.assert_not_called()

    def test_readiness_uses_service_and_checks_rpc_before_returning(self):
        with mock.patch.object(m,'ready',side_effect=[False,False,True]),mock.patch.object(m,'processes',return_value=[]),              mock.patch.object(m,'unit',return_value='transmission.service'),mock.patch.object(m,'run',return_value=result()) as run,              mock.patch.object(m.time,'sleep'):
            m.ensure()
            run.assert_called_once_with(['systemctl','--user','start','transmission.service'],20)
        with mock.patch.object(m,'ready',return_value=False),mock.patch.object(m,'processes',return_value=[42]),              mock.patch.object(m,'run') as run:
            with self.assertRaises(ValueError):
                m.ensure()
            run.assert_not_called()

    def test_rpc_stop_is_canceled_or_addresses_the_selected_session(self):
        with mock.patch.object(m,'ready',return_value=True),mock.patch.object(m,'menu',return_value=False),              mock.patch.object(m,'remote') as remote:
            self.assertEqual(m.toggle(),0)
            remote.assert_not_called()
        with mock.patch.object(m,'ready',side_effect=[True,False,False]),mock.patch.object(m,'menu',return_value=True),              mock.patch.object(m,'unit',return_value=None),mock.patch.object(m,'remote',return_value=result()) as remote,              mock.patch.object(m,'refresh'),mock.patch.object(m,'notify'):
            self.assertEqual(m.toggle(),0)
            remote.assert_called_once_with('--exit')

    def test_stig_reuses_terminal_and_gui_launch_preserves_terminal_flags(self):
        with mock.patch.object(m.shutil,'which',side_effect=lambda x:'/bin/'+x),              mock.patch.object(sys.stdin,'isatty',return_value=True),mock.patch.object(sys.stdout,'isatty',return_value=True),              mock.patch.object(m,'ensure'),mock.patch.object(m.os,'execvp') as execute:
            m.ui()
            execute.assert_called_once_with('stig',['stig'])
        with mock.patch.dict(os.environ,{'TERMINAL':"kitty --class 'torrent ui'"}),              mock.patch.object(m.shutil,'which',side_effect=lambda x:'/bin/'+x),              mock.patch.object(sys.stdin,'isatty',return_value=False),              mock.patch.object(m.os,'execvp',side_effect=SystemExit) as execute:
            with self.assertRaises(SystemExit):
                m.ui()
            self.assertEqual(execute.call_args.args[1][:4],['kitty','--class','torrent ui','-e'])

    def test_waybar_outputs_valid_json_with_escaped_tooltip(self):
        with mock.patch.object(m,'ready',return_value=True),              mock.patch.object(m,'remote',return_value=result(stdout=' ID Done Name\n  1 0% <tag>\n 2* 10% &title\n Sum: 2\n')),              mock.patch('builtins.print') as output:
            self.assertEqual(m.waybar(),0)
            obj=json.loads(output.call_args.args[0])
            self.assertTrue(obj['text'].endswith('2'))
            self.assertIn('&lt;tag&gt;',obj['tooltip'])
            self.assertEqual(obj['class'],'active')

    def test_signal_requires_a_reachable_module_definition_and_reference(self):
        config=self.home/'config'
        included=self.home/'modules'
        included.write_text('{"custom/transmission":{"signal":7}}')
        config.write_text(json.dumps({'include':[str(included)],'modules-right':['custom/transmission']}))
        self.assertTrue(m.graph_has_module(config))
        included.write_text('{"custom/transmission":{"signal":8}}')
        self.assertFalse(m.graph_has_module(config))
        included.write_text('{"custom/transmission":{"signal":7}}')
        config.write_text(json.dumps({'include':[str(included)],'modules-right':['network']}))
        self.assertFalse(m.graph_has_module(config))

    def test_peertube_reads_json_resolution_instead_of_grepping_urls(self):
        payload={'streamingPlaylists':[{'files':[{'resolution':{'id':1080},'torrentUrl':'https://example.invalid/a.torrent'}]}]}
        response=mock.MagicMock()
        response.__enter__.return_value.read.return_value=json.dumps(payload).encode()
        with mock.patch.object(m,'urlopen',return_value=response),mock.patch.object(m,'add',return_value=0) as add:
            self.assertEqual(m.peertube('https://example.invalid/w/video-id','1080'),0)
            add.assert_called_once_with(['https://example.invalid/a.torrent'])


if __name__=='__main__':
    unittest.main(verbosity=2)
