"""Regression of the missing layout return and native interpreter selection."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
SCRIPTS=ROOT/'config/4ndr0tools/transmission'
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

adapter=load('stig_compat',SCRIPTS/'stig_compat.py')
manager=load('manager_compat_test',SCRIPTS/'manager.py')


class Compatibility(unittest.TestCase):
    def test_missing_return_reuses_actual_cached_result_and_preserves_newer_result(self):
        class Text:
            def __init__(self,text):
                self.text=text
            def get_line_translation(self,width):
                return self._update_cache_translation(width,None)
            def _update_cache_translation(self,width,ta):
                self._cache_translation=[[(len(self.text),0,len(self.text))]]
        patches=types.SimpleNamespace(Text_patched=Text)
        with mock.patch.dict(sys.modules,{'stig':types.ModuleType('stig'),'stig.tui':types.SimpleNamespace(urwidpatches=patches)}):
            self.assertTrue(adapter.repair_text_layout())
            widget=Text('literal')
            value=widget.get_line_translation(80)
            self.assertIs(value,widget._cache_translation)
            self.assertFalse(adapter.repair_text_layout())
        with mock.patch.dict(sys.modules,{'stig':types.ModuleType('stig'),'stig.tui':types.SimpleNamespace(urwidpatches=types.SimpleNamespace())}):
            self.assertFalse(adapter.repair_text_layout())

    def test_installed_console_uses_its_python_interpreter(self):
        with tempfile.TemporaryDirectory() as d:
            console=Path(d)/'stig'
            for shebang,want in [
                ('#!/usr/bin/python3.14',['/usr/bin/python3.14']),
                ('#!/usr/bin/env python3',['/usr/bin/env','python3']),
                ('#!/bin/sh',['original']),
            ]:
                console.write_text(shebang+'\n')
                with mock.patch.object(manager.shutil,'which',return_value=str(console)):
                    actual=manager.stig_command()
                if want==['original']:
                    self.assertEqual(actual,[str(console)])
                else:
                    self.assertEqual(actual,[*want,str(SCRIPTS/'stig_compat.py'),str(console)])

    def test_console_receives_original_arguments(self):
        with mock.patch.object(adapter,'repair_text_layout'),              mock.patch.object(adapter.runpy,'run_path') as execute,              mock.patch.object(sys,'argv',['adapter.py','/usr/bin/stig','--version']):
            adapter.main()
            execute.assert_called_once_with('/usr/bin/stig',run_name='__main__')
            self.assertEqual(sys.argv,['/usr/bin/stig','--version'])


if __name__=='__main__':
    unittest.main(verbosity=2)
