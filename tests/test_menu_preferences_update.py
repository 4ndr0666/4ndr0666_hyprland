"""Verify the combined reviewed menu and exact XML path update."""
import os
from pathlib import Path
import tempfile
import unittest
import test_link_dispatch_update as shared
import build_menu_preferences_update as builder

class Receiver(unittest.TestCase):
    invoke=shared.Receiver.invoke
    report=shared.Receiver.report
    inventory=shared.Receiver.inventory
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory();cls.addClassCleanup(temp.cleanup)
        artifact=os.environ.get('MENU_PREFERENCES_ARTIFACT')
        cls.artifact=Path(artifact) if artifact else Path(temp.name)/'update.py'
        if not artifact:builder.build('HEAD',cls.artifact)

    def setUp(self):
        shared.Receiver.setUp(self)
        fixture=os.environ.get('MENU_SETUP_FIXTURE')
        self.assertTrue(fixture,'User Thunar capture required')
        self.xml=self.home/builder.THUNAR;self.xml.parent.mkdir(parents=True)
        self.original=(Path(fixture)/'Thunar/uca.xml').read_bytes()
        self.xml.write_bytes(self.original);self.xml.chmod(0o644)
        self.before=self.inventory()

    def test_combined_scope_exact_xml_repeat_rollback_and_xml_edit_refusal(self):
        code,result=self.invoke();self.assertEqual(code,0,self.error)
        self.assertEqual(self.xml.read_bytes(),self.original.replace(b'/home/andor/',b'/home/andro/'))
        report=self.report();self.assertEqual(len(report['installed']),5)
        self.assertTrue(report['protected_preserved'])
        after=self.inventory();self.assertEqual(self.invoke()[1]['status'],'ALREADY_REPAIRED')
        self.assertEqual(self.inventory(),after)
        self.assertEqual(self.invoke('--rollback',str(Path(result['transaction'])/'journal.json'))[0],0,self.error)
        self.assertEqual(self.inventory(),self.before)
        self.xml.write_bytes(self.original+b'\n');before=self.inventory()
        self.assertEqual(self.invoke()[0],1);self.assertEqual(self.inventory(),before)

if __name__=='__main__':unittest.main(verbosity=2)
