import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
from waybar_idle_migration import Jsonc,migrate_waybar


class Migration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before=subprocess.check_output(['git','show','890c889813e85f2f2546e987d78e90da3fd54175:config/waybar/ModulesCustom'],cwd=ROOT)
        cls.legacy=Jsonc(cls.before.decode()).root['value']['custom/hypridle']
    def test_real_custom_definition_removed_and_other_modules_exactly_preserved(self):
        after,kinds=migrate_waybar(self.before,self.legacy);before=Jsonc(self.before.decode()).root['value'];del before['custom/hypridle']
        self.assertEqual(Jsonc(after.decode()).root['value'],before);self.assertEqual(kinds,['retire-custom-definition'])
        self.assertEqual(migrate_waybar(after,self.legacy),(after,[]))
    def test_native_icons_and_personal_fields_retained_with_direct_manual_lock(self):
        before=b'{/* keep */"idle_inhibitor":{"format-icons":{"activated":"EYE"},"timeout":17,},"custom/text":{"text":"custom/hypridle"}}'
        after,changes=migrate_waybar(before,self.legacy);value=Jsonc(after.decode()).root['value'];self.assertIn(b'/* keep */',after)
        self.assertEqual(value['idle_inhibitor'],{'format-icons':{'activated':'EYE'},'timeout':17,'on-click-right':'hyprlock'});self.assertEqual(value['custom/text']['text'],'custom/hypridle');self.assertNotIn('on-click',value['idle_inhibitor'])
    def test_only_actual_module_reference_tokens_change(self):
        raw=b'{"modules-left":["custom/hypridle"],"tooltip":"custom/hypridle","include":"x//y","x":"brace } comma , quote \\\""}'
        after,_=migrate_waybar(raw,self.legacy);expected=Jsonc(raw.decode()).root['value'];expected['modules-left']=['idle_inhibitor'];self.assertEqual(Jsonc(after.decode()).root['value'],expected)
    def test_comments_trailing_commas_arrays_and_unicode(self):
        raw='\ufeff[//comment\n{"modules-right":["custom/hypridle",],"label":"🌈",},]'.encode();after,_=migrate_waybar(raw,self.legacy)
        self.assertEqual(Jsonc(after.decode()).root['value'],[{'modules-right':['idle_inhibitor'],'label':'🌈'}]);self.assertIn(b'//comment',after)
        self.assertTrue(after.startswith(b'\xef\xbb\xbf'))
    def test_existing_native_and_repeated_legacy_buttons_converge_to_one_native_button(self):
        for items in [['custom/hypridle','idle_inhibitor','clock'],['custom/hypridle','custom/hypridle','clock']]:
            after,_=migrate_waybar(json.dumps({'modules-left':items}).encode(),self.legacy)
            self.assertEqual(Jsonc(after.decode()).root['value']['modules-left'],['idle_inhibitor','clock'])
    def test_critical_duplicates_unknown_actions_and_named_legacy_instances_refused(self):
        for text in ['{"idle_inhibitor":{},"idle_inhibitor":{}}','{"idle_inhibitor":{"on-click-right":"my-app"}}','{"idle_inhibitor":{"on-click":"pkill hypridle"}}','{"modules-left":["custom/hypridle#other"]}','{"custom/hypridle":{"exec":"my-personal-command"}}']:
            with self.subTest(text=text),self.assertRaises(ValueError):migrate_waybar(text.encode(),self.legacy)
    def test_unchanged_workspace_duplicate_fields_are_explicit_and_literal(self):
        raw=(ROOT/'config/waybar/ModulesWorkspaces').read_bytes();parsed=Jsonc(raw.decode(),allow_duplicate_unrelated=True);self.assertTrue(parsed.duplicates)
        self.assertEqual(migrate_waybar(raw,self.legacy),(raw,[]));self.assertEqual(parsed.root['value']['hyprland/workspaces#4']['format'],' {name} {icon} ')
        with self.assertRaises(ValueError):Jsonc(raw.decode())
    def test_malformed_truncated_oversized_and_deep_documents_refused(self):
        for text in ['{/* unfinished','{"a":1,,}','{"a":"bad\nstring"}','['*66+'0'+']'*66,' '*262145]:
            with self.subTest(prefix=text[:20]),self.assertRaises(ValueError):Jsonc(text)
    def test_exact_native_terminal_root_comma_is_preserved_without_accepting_extra_content(self):
        raw=(ROOT/'tests/fixtures/personal-paths/idle-origin-desktop/native-summitsplit.jsonc').read_bytes()
        with self.assertRaisesRegex(ValueError,'Trailing JSONC data'):Jsonc(raw.decode(),allow_duplicate_unrelated=True)
        parsed=Jsonc(raw.decode(),allow_duplicate_unrelated=True,allow_terminal_root_comma=True)
        self.assertEqual(len(parsed.root['value']),2);self.assertEqual(parsed.compatibility,['unchanged-terminal-root-comma'])
        self.assertEqual(migrate_waybar(raw,self.legacy),(raw,[]))
        for text in ['[], {}','[],,','[] , true','42,']:
            with self.subTest(text=text),self.assertRaises(ValueError):Jsonc(text,allow_terminal_root_comma=True)
    def test_all_canonical_layouts_use_native_provider_and_native_css_is_retained(self):
        for path in [ROOT/'config/waybar/config',*(ROOT/'config/waybar/configs').iterdir()]:
            if path.is_file():
                parsed=Jsonc(path.read_text(),allow_duplicate_unrelated=True)
                self.assertFalse(any(n['value']=='custom/hypridle' for n in parsed.nodes))
        source=Jsonc((ROOT/'config/waybar/Modules').read_text()).root['value']['idle_inhibitor'];self.assertEqual(source['on-click-right'],'hyprlock');self.assertNotIn('on-click',source)
        for path in (ROOT/'config/waybar/style').glob('*.css'):
            rel=str(path.relative_to(ROOT))
            self.assertNotIn(b'#custom-hypridle', path.read_bytes())
            res=subprocess.run(['git','cat-file','-e','890c889813e85f2f2546e987d78e90da3fd54175:'+rel],cwd=ROOT,capture_output=True)
            if res.returncode==0:
                before=subprocess.check_output(['git','show','890c889813e85f2f2546e987d78e90da3fd54175:'+rel],cwd=ROOT)
                self.assertEqual(path.read_bytes(),b''.join(line for line in before.splitlines(keepends=True) if b'#custom-hypridle' not in line))
    def test_retained_legacy_cli_is_truthful_and_never_controls_a_process(self):
        helper=ROOT/'config/hypr/scripts/Hypridle.sh'
        status=subprocess.run(['bash',str(helper),'status'],capture_output=True,text=True,timeout=3);self.assertEqual(status.returncode,0);self.assertEqual(json.loads(status.stdout)['text'],'RETIRED')
        toggle=subprocess.run(['bash',str(helper),'toggle'],capture_output=True,text=True,timeout=3);self.assertEqual(toggle.returncode,2);self.assertIn('native Waybar idle button',toggle.stderr)
        self.assertNotIn('pkill',helper.read_text());self.assertNotIn('pgrep',helper.read_text())


if __name__=='__main__':unittest.main(verbosity=2)
