"""Apply the reviewed shortcut and KeyHints preference edits to pinned inputs."""

import re


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('Reviewed shortcut text differs: ' + before.partition('\n')[0])
    return text.replace(before, after, 1)


def shortcut_preferences(raw):
    text = raw.decode()
    text = re.sub(r'(?im)^hl\.bind\([^\n]*\blosslesscut\b[^\n]*\)\n', '', text)
    forward = 'hl.bind(mainMod .. " + J", function() cycle_window("next") end, { description = "cycle next window" })\n'
    text = replace_once(
        text, forward,
        forward + 'hl.bind("ALT + Tab", function() cycle_window("next") end, { description = "cycle next window" })\n',
    )
    remove = 'hl.bind(mainMod .. " + SHIFT + I", hl.dsp.layout("removemaster"), { description = "remove master" })\n'
    text = replace_once(text, remove, remove + '''
hl.bind(mainMod .. " + I", function()
    local layout = hl.get_config("general.layout")
    if layout == "master" then
        hl.dispatch(hl.dsp.layout("addmaster"))
    elseif layout == "dwindle" then
        hl.dispatch(hl.dsp.window.pseudo({ action = "toggle" }))
    end
end, { description = "add master / toggle pseudo" })
''')
    return text.encode()


def menu_preferences(raw):
    text = raw.decode()
    text, rows = re.subn(r'(?im)^\t"[^"\n]+" "[^"\n]+" "\(?losslesscut\)?"\n', '', text)
    text, launches = re.subn(r'(?im)^\t\t"losslesscut"\)\n[^\n]*\blosslesscut\b[^\n]*\n\t\t\t;;\n', '', text)
    if rows != 1 or launches != 1:
        raise ValueError('Reviewed LosslessCut menu row or route differs')
    if '"Cycle Next Window" ""' in text:
        for before, after in [
            ('"Cycle Next Window" ""', '"Cycle Next Window" "(cyclenext)"'),
            ('"Add Master Window" "+"', '"Add Master (master)" "(layoutmsg addmaster)"'),
            ('"Toggle Pseudo" "Dwindle"', '"Toggle Pseudo (dwindle)" "(pseudo)"'),
        ]:
            text = replace_once(text, before, after)
        router = '\t\tcase "$clean_cmd" in\n'
        text = replace_once(text, router, router + '''
		"cyclenext" | "layoutmsg addmaster" | "pseudo")
			hint_action "$clean_cmd"
			;;
'''.lstrip('\n'))
    else:
        text = replace_once(text, '"Add Master" "(layoutmsg addmaster)"', '"Add Master (master)" "(layoutmsg addmaster)"')
        text = replace_once(text, '"Toggle Pseudo" "(pseudo)"', '"Toggle Pseudo (dwindle)" "(pseudo)"')
    return text.encode()


def transform_preferences(name, raw):
    if name.endswith('/UserKeybinds.lua'):
        return shortcut_preferences(raw)
    if name.endswith('/KeyHints.sh'):
        return menu_preferences(raw)
    raise ValueError('Unknown shortcut preference target: ' + name)
