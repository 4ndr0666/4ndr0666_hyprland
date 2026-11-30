"""Verify the combined reviewed menu and exact XML path update."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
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
        fixture=os.environ.get('MENU_SETUP_FIXTURE')
        if fixture:
            cls.original=(Path(fixture)/'Thunar/uca.xml').read_bytes()
        else:
            if artifact:
                raise ValueError('External menu update requires its exact Thunar fixture')
            cls.original=b'<actions><action><command>/home/andor/.local/bin/open-file %f</command></action></actions>\n'
        if not artifact:
            before=shared.builder.sha(cls.original)
            after=shared.builder.sha(cls.original.replace(b'/home/andor/',b'/home/andro/'))
            if fixture:
                if (before,after) != (builder.BEFORE,builder.AFTER):
                    raise ValueError('Captured Thunar fixture does not match the reviewed pins')
                builder.build('HEAD',cls.artifact)
            else:
                with mock.patch.multiple(builder, BEFORE=before, AFTER=after):
                    builder.build('HEAD',cls.artifact)

    def setUp(self):
        shared.Receiver.setUp(self)
        self.xml=self.home/builder.THUNAR;self.xml.parent.mkdir(parents=True)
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
