"""Append the MPV gallery action without reserializing existing Thunar actions."""
import xml.etree.ElementTree as ET

PLAYDIR_ID = '4ndr0666-mpv-gallery-v1'
PLAYDIR_ACTION = b"""<action>
	<icon>mpv</icon>
	<name>Browse Media by Date (MPV)</name>
	<unique-id>4ndr0666-mpv-gallery-v1</unique-id>
	<command>sh -c 'exec python3 "$HOME/.config/4ndr0tools/thunar/actions.py" "$@"' thunar-action playdir %f</command>
	<description>Start at the selected image or video and browse newest first</description>
	<range>1-1</range>
	<patterns>*</patterns>
	<image-files />
	<video-files />
</action>
"""


def add_playdir_action(raw):
    root = ET.fromstring(raw)
    if root.tag != 'actions' or not raw.endswith(b'</actions>\n'):
        raise ValueError('Unexpected Thunar XML layout')
    if any(action.findtext('unique-id') == PLAYDIR_ID for action in root.findall('action')):
        raise ValueError('Conflicting MPV gallery action')
    return raw.removesuffix(b'</actions>\n') + PLAYDIR_ACTION + b'</actions>\n'
