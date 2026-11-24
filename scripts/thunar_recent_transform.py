"""Use Thunar URI expansion to retain a selection from the virtual Recent view."""
import xml.etree.ElementTree as ET

RECENT_ID = '1770168191470976-1'


def transform_recent(raw):
    root = ET.fromstring(raw)
    actions = [item for item in root.findall('action') if item.findtext('unique-id') == RECENT_ID]
    if len(actions) != 1:
        raise ValueError('Expected one reviewed PlayRecent action')
    command = actions[0].findtext('command').encode()
    if not command.endswith(b' recent %F'):
        raise ValueError('Unexpected PlayRecent command')
    if raw.count(command) != 1:
        raise ValueError('Expected one exact PlayRecent command')
    return raw.replace(command, command[:-2]+b'-- %U', 1)
