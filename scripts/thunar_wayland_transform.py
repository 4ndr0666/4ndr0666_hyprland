"""Map the reviewed Thunar action IDs to the single Wayland dispatcher."""
import xml.etree.ElementTree as ET

ROUTES = {
    '1581593230771688-1': ('terminal', '%f'),
    '1492232362549799-1': ('compare', '%F'),
    '1741906954488022-1': ('admin-open', '%f'),
    '1709402670224212-5': ('copy-path', '%f'),
    '1699178238284165-1': ('copy-content', '%f'),
    '1526631155250282-8': ('owner-root', '%F'),
    '1526631178674034-9': ('owner-user', '%F'),
    '1711099264100076-2': ('move', '%F'),
    '1709403014450508-10': ('flatten', '%f'),
    '1711099198581175-1': ('rename', '%F'),
    '1709402961056347-9': ('permissions', '%F'),
    '1526670239648084-2': ('executable', '%F'),
    '1709402779693315-7': ('iso', '%f'),
    '1711099396991909-1': ('symlink', '%f'),
    '1622798756568291-1': ('wallpaper', '%f'),
    '1709402586933706-4': ('slideshow', '%F'),
    '1741911391053724-2': ('play-dir', '%F'),
    '1769485006966741-1': ('play-images', '%F'),
    '1770168191470976-1': ('recent', '%F'),
    '1779511084601504-1': ('queue', '%F'),
    '1737149687010912-1': ('png', '%F'),
    '1750026775093211-1': ('jpeg', '%F'),
    '1709402733479836-6': ('shred', '%F'),
    '1622790919788057-2': ('admin-edit', '%f'),
}
GALLERY_ID = '4ndr0666-feh-gallery-v1'


def action_command(operation, fields):
    # Thunar expands file codes into separate shell-quoted arguments. Keep those
    # arguments outside the fixed shell program.
    return ('sh -c \'exec python3 "$HOME/.config/4ndr0tools/thunar/actions.py" "$@"\' '
            f'thunar-action {operation} {fields}').rstrip()


def transform_thunar_wayland(raw):
    root = ET.fromstring(raw)
    items = root.findall('action')
    ids = [item.findtext('unique-id') for item in items]
    if len(ids) != len(ROUTES) or set(ids) != set(ROUTES):
        raise ValueError('Thunar action IDs differ from the reviewed configuration')
    for item, identifier in zip(items, ids):
        operation, fields = ROUTES[identifier]
        item.find('command').text = action_command(operation, fields)
        if fields == '%f':
            item.find('range').text = '1-1'
        if operation == 'admin-edit':
            item.remove(item.find('directories'))
        if operation == 'admin-open':
            item.find('description').text = 'Open the folder through GVfs admin authentication'
        if operation == 'iso':
            item.find('description').text = 'Attach and mount the ISO read-only'
        if operation == 'shred':
            item.find('description').text = 'Overwrite and delete after confirmation. Storage may retain copies.'
    gallery = ET.SubElement(root, 'action')
    for name, value in [('icon', 'feh'), ('name', 'Browse Images by Date'),
                        ('unique-id', GALLERY_ID), ('command', action_command('gallery', '%f')),
                        ('description', 'Start at the selected image and browse newest first'),
                        ('range', '1-1'), ('patterns', '*'), ('image-files', None)]:
        ET.SubElement(gallery, name).text = value
    ET.indent(root, space='\t')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)+b'\n'
