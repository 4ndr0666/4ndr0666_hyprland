"""Surgical preference policy; runtime and file-transaction adapters are separate."""
import configparser
import re

GTK_SCHEMA = 'org.gnome.desktop.interface'
GTK_VALUES = {'gtk-theme': 'Colorful-Dark', 'icon-theme': 'Colorful-Dark-Icons',
              'cursor-theme': 'Bibata-Modern-Ice', 'font-name': 'Noto Sans 9'}
KVANTUM_THEME = 'Colorful-Dark-Kvantum#'


def ini_preferences(text):
    parser = configparser.ConfigParser(interpolation=None)
    parser.read_string(text)
    return parser


def qt_profile_matches(text, version):
    parser = ini_preferences(text)
    return (parser.get('Appearance', 'style', fallback='').lower() == 'kvantum'
            and parser.get('Appearance', 'icon_theme', fallback='') == GTK_VALUES['icon-theme']
            and parser.get('Appearance', 'custom_palette', fallback='false').lower() == 'false'
            and parser.get('Fonts', 'general', fallback='').strip('"').split(',')[:5] == ['Noto Sans', '9', '-1', '5', '50'])


def edit_qt_preferences(text, version):
    """Change declared appearance fields only; retain comments and other bytes."""
    if version not in (5, 6):
        raise ValueError('Unsupported Qt generation')
    parser = ini_preferences(text)
    if parser.get('Appearance', 'style', fallback='Fusion').lower() not in {'fusion', 'kvantum'}:
        raise ValueError('Unreviewed Qt style preference; preserved')
    if parser.get('Appearance', 'icon_theme', fallback='Adwaita') not in {'Adwaita', GTK_VALUES['icon-theme']}:
        raise ValueError('Unreviewed Qt icon preference; preserved')
    if parser.get('Appearance', 'custom_palette', fallback='false').lower() != 'false':
        raise ValueError('Personal Qt palette is enabled; preserved')
    # Ten-field QFont strings use Qt5 serialization even when read by Qt6.
    # Qt6 maps legacy weight50 to normal400; legacy400 becomes black900.
    weight = 50
    updates = {'Appearance': {'style': 'kvantum', 'icon_theme': GTK_VALUES['icon-theme']},
               'Fonts': {'general': f'"Noto Sans,9,-1,5,{weight},0,0,0,0,0"'}}
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    section = None
    positions = {}
    for index, line in enumerate(lines):
        header = re.fullmatch(r'\s*\[([^\]]+)\]\s*', line.rstrip('\r\n'))
        if header:
            section = header[1]
            continue
        key = re.match(r'([ \t]*)([^=\s]+)([ \t]*=[ \t]*)(.*?)(\r?\n)?$', line)
        if section in updates and key and key[2].lower() in updates[section]:
            name = key[2].lower()
            lines[index] = key[1] + key[2] + key[3] + updates[section][name] + (key[5] or '')
            positions.setdefault(section, set()).add(name)
    for section, values in updates.items():
        missing = {key: value for key, value in values.items() if key not in positions.get(section, set())}
        if not missing:
            continue
        start = next((i for i, line in enumerate(lines) if line.strip() == '[' + section + ']'), None)
        if start is None:
            if lines and not lines[-1].endswith(('\n', '\r')):
                lines[-1] += newline
            lines.extend([newline, '[' + section + ']' + newline])
            at = len(lines)
        else:
            at = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith('[')), len(lines))
            if at and not lines[at - 1].endswith(('\n', '\r')):
                lines[at - 1] += newline
        lines[at:at] = [key + '=' + value + newline for key, value in missing.items()]
    after = ''.join(lines)
    if not qt_profile_matches(after, version):
        raise ValueError('Constructed Qt preference policy did not validate')
    return after
