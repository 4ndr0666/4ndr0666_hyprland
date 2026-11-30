"""Private installed-renderer capability check for the contrast updater."""

import re
import struct
import tomllib
import zlib


def contrast_luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
              for channel in channels]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def check_rendered_rofi(text):
    colors = dict(re.findall(r'^([\w-]+):\s*(#[a-fA-F0-9]{6});$', text, re.M))
    roles = ('active', 'normal', 'urgent', 'alternate-active', 'alternate-normal',
             'alternate-urgent', 'selected-active', 'selected-normal', 'selected-urgent')
    for role in roles:
        foreground = colors.get(role + '-foreground')
        background = colors.get(role + '-background')
        if foreground is None or background is None:
            raise ValueError('Wallust probe omitted Rofi role ' + role)
        dark, light = sorted(map(contrast_luminance, (foreground, background)))
        if (light + .05) / (dark + .05) < 4.5:
            raise ValueError('Wallust probe rendered insufficient contrast for ' + role)


def contrast_fixture_png():
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data))

    colors = ('171824', 'faeee0', 'bf3333', 'f07d35', 'ffe24b', '9bc821', '248449', '35a34e',
              '14bdb2', '1d69b4', '2c36db', '7c45b1', 'd849ac', 'f6a3b6', '63503e', 'a49ba2')
    rows = [b'\0' + b''.join(bytes.fromhex(color) * 32 for color in colors[start:start + 4])
            for start in range(0, len(colors), 4)]
    data = b''.join(row * 32 for row in rows)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!IIBBBBB', 128, 128, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(data)) + chunk(b'IEND', b''))


def prepare_wallust_contrast(data, home):
    try:
        executable = shutil.which('wallust')
        if not executable:
            raise ValueError('Wallust is unavailable')
        version = subprocess.run([executable, '--version'], capture_output=True, text=True, check=True, timeout=5)
        match = re.match(r'^wallust (3|4)\.', version.stdout)
        if not match:
            raise ValueError('The Wallust version could not be matched: ' + version.stdout.strip())

        variants = data['renderer_variants'][match[1]]
        config_name = '.config/wallust/wallust.toml'
        template_name = '.config/wallust/templates/colors-rofi.rasi'
        candidates = {config_name: variants, template_name: data['metadata']['files'][template_name]}
        staged = {}
        for name, options in candidates.items():
            parents(home, home/name)
            observed = identity(home/name)
            pin = observed.get('sha256')
            if observed['kind'] != 'file' or pin not in options:
                raise ValueError('Unreviewed personal destination preserved: ' + str(home/name))
            staged[name] = base64.b64decode(options[pin], validate=True)

        settings = tomllib.loads(staged[config_name].decode())
        with tempfile.TemporaryDirectory(prefix='wallust-contrast-probe-') as folder:
            root = Path(folder)
            templates = root/'config/wallust/templates'
            templates.mkdir(parents=True)
            (templates/'rofi.rasi').write_bytes(staged[template_name])
            target = root/'rofi.rasi'
            config = templates.parent/'wallust.toml'
            palette = [f'{key} = {json.dumps(settings[key])}' for key in ('backend', 'palette', 'style', 'threshold') if key in settings]
            config.write_text('\n'.join(palette) + '\ncheck_contrast = true\n[templates]\n'
                              'probe.template = "rofi.rasi"\n' + 'probe.target = ' + json.dumps(str(target)) + '\n')
            image = root/'sample.png'
            image.write_bytes(contrast_fixture_png())
            env = {**os.environ, 'HOME': str(root), 'XDG_CONFIG_HOME': str(root/'config'),
                   'XDG_CACHE_HOME': str(root/'cache'), 'XDG_DATA_HOME': str(root/'data'),
                   'XDG_STATE_HOME': str(root/'state')}
            result = subprocess.run([executable, 'run', '-s', str(image)], env=env,
                                    capture_output=True, text=True, timeout=30)
            if result.returncode or not target.is_file():
                raise ValueError('Private Wallust render failed: ' + result.stderr.strip())
            check_rendered_rofi(target.read_text())

        data['metadata']['files'][config_name] = variants
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('Private Wallust renderer check failed: ' + str(error)) from error
