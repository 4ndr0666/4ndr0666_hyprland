"""Check the approved hotkeys against both canonical and actual desktop inputs."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
import build_rofibeats_shortcuts_update as updater
from shortcut_preference_transforms import transform_preferences


LUA = '''
local function action(name)
    return function(arg) return {name=name,arg=arg} end
end
local binds, calls, layout = {}, {}, "dwindle"
hl = {
    bind=function(key, fn) assert(not binds[key], "duplicate: "..key); binds[key]=fn end,
    unbind=function(key) binds[key]=nil end,
    get_config=function(key) assert(key=="general.layout"); return layout end,
    dispatch=function(call) calls[#calls+1]=call end,
    dsp={
        exec_cmd=action("exec"), focus=action("focus"), layout=action("layout"),
        window={cycle_next=action("cycle_next"), pseudo=action("pseudo")},
    },
}
dofile(arg[1])
if arg[2] ~= "-" then
    local before = binds
    binds = {}
    dofile(arg[2])
    for key in pairs(binds) do assert(before[key], "unexpected removed binding: "..key) end
    for key in pairs(before) do
        assert(key=="ALT + Tab" or key=="SUPER + I" or binds[key], "unexpected new binding: "..key)
    end
    binds = before
end
local function expected(key, name, arg)
    calls={}
    binds[key]()
    assert(#calls==1 and calls[1].name==name, key)
    if type(arg)=="table" then
        for k,v in pairs(arg) do assert(calls[1].arg[k]==v, key) end
    else
        assert(calls[1].arg==arg, key)
    end
end
assert(not binds["SUPER + SHIFT + F6"])
expected("ALT + Tab", "cycle_next", {next=true})
expected("SUPER + J", "cycle_next", {next=true})
expected("SUPER + K", "cycle_next", {next=false})
expected("SUPER + I", "pseudo", {action="toggle"})
layout = "master"
expected("ALT + Tab", "layout", "cyclenext")
expected("SUPER + J", "layout", "cyclenext")
expected("SUPER + K", "layout", "cycleprev")
expected("SUPER + I", "layout", "addmaster")
layout = "scrolling"
calls={}
binds["SUPER + I"]()
assert(#calls==0)
'''


class Preferences(unittest.TestCase):
    def test_real_lua_current_desktop_and_canonical_shortcuts(self):
        interpreter = next((shutil.which(name) for name in ('lua','lua5.4','texlua') if shutil.which(name)), None)
        self.assertTrue(interpreter, 'Real Lua interpreter required')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = root/'verify.lua'
            wrapper.write_text(LUA)
            name = '.config/hypr/UserConfigs/UserKeybinds.lua'
            old = root/'desktop-before.lua'
            old.write_bytes(updater.local_originals()[name])
            new = root/'desktop-after.lua'
            new.write_bytes(transform_preferences(name, old.read_bytes()))
            for after, before in [(new, old), (ROOT/'config/hypr/UserConfigs/UserKeybinds.lua', '-')]:
                result = subprocess.run([interpreter, str(wrapper), str(after), str(before)],
                                        capture_output=True,text=True,timeout=8)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_both_desktop_menus_keep_actions_and_drop_losslesscut_only(self):
        import re
        for name, old in updater.local_originals().items():
            if not name.endswith('KeyHints.sh'):
                continue
            new = transform_preferences(name, old)
            suffix = '(cyclenext)'
            for marker in [f'"ALT TAB" "Cycle Next Window" "{suffix}"',
                           '"Add Master (master)" "(layoutmsg addmaster)"',
                           '"Toggle Pseudo (dwindle)" "(pseudo)"']:
                self.assertIn(marker.encode(), new)
            self.assertNotIn(b'losslesscut', new.lower())
            old_rows = old.split(b'declare -a KEYBINDS=(\n',1)[1].split(b'\n)',1)[0].splitlines()
            new_rows = new.split(b'declare -a KEYBINDS=(\n',1)[1].split(b'\n)',1)[0].splitlines()
            self.assertEqual(len(new_rows),len(old_rows)-1)
            for row in old_rows:
                if not re.search(rb'Losslesscut|Cycle Next Window|Add Master|Toggle Pseudo', row, re.I):
                    self.assertIn(row, new_rows)
            self.assertEqual(subprocess.run(['bash','-n'],input=new,capture_output=True,timeout=5).returncode,0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
