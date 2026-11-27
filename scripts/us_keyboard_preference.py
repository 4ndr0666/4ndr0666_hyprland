"""Apply the workstation's single-layout preference to its personal overrides."""


BINDINGS = '.config/hypr/UserConfigs/UserKeybinds.lua'
HINTS = '.config/hypr/UserScripts/KeyHints.sh'
CHORD = b'SHIFT_L + ALT_L'
HINT = b'\t"SHIFT_L ALT_L" "Keyboard Layout Window" "(Tak0-Per-Window-Switch.sh)"\n'


def transform_menu(name, body):
    if name == BINDINGS:
        anchor = b'-- User Custom Keybinds\n'
        addition = (b'\n-- This workstation uses one keyboard layout.\n'
                    b'hl.unbind("' + CHORD + b'")\n')
        if body.count(anchor) == 1 and CHORD not in body:
            return body.replace(anchor, anchor + addition, 1)
    elif name == HINTS and body.count(HINT) == 1:
        return body.replace(HINT, b'', 1)
    raise ValueError('Reviewed keyboard preference anchor differs: ' + name)
