#!/usr/bin/env python3
"""Real Wallust 3.5.2 renderer gate; no GUI, user config or mocked renderer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[2]

def luminance(color):
    channels = [int(color[pos:pos + 2], 16) / 255 for pos in (1, 3, 5)]
    linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2]


def contrast(first, second):
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + .05) / (dark + .05)


def rofi_contrast(output):
    colors = dict(re.findall(r'^([\w-]+):\s*(#[a-fA-F0-9]{6});$', output.read_text(), re.M))
    roles = ('active', 'normal', 'urgent', 'alternate-active', 'alternate-normal',
             'alternate-urgent', 'selected-active', 'selected-normal', 'selected-urgent')
    checks = {role: contrast(colors[role + '-foreground'], colors[role + '-background'])
              for role in roles}
    assert all(ratio >= 4.5 for ratio in checks.values()), checks
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve()
    evidence = args.evidence
    if evidence:
        evidence.mkdir(parents=True, exist_ok=True)
    commands = []
    def run(label, argv, env=None):
        result = subprocess.run([str(x) for x in argv], env=env, capture_output=True, timeout=120)
        commands.append(dict(label=label, argv=[str(x) for x in argv], exit_code=result.returncode,
                             stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),
                             stderr_sha256=hashlib.sha256(result.stderr).hexdigest()))
        if evidence:
            (evidence / (label + '.stdout')).write_bytes(result.stdout)
            (evidence / (label + '.stderr')).write_bytes(result.stderr)
        return result
    version = run('version', [binary, '--version'])
    assert version.returncode == 0 and re.match(rb'wallust 3\.5\.2(?:\s|$)', version.stdout), 'Wrong native test renderer version'
    with tempfile.TemporaryDirectory(prefix='wallust native profile ') as directory:
        home = Path(directory)
        config = home / '.config'
        shutil.copytree(ROOT / 'config', config, symlinks=True)
        env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config), XDG_CACHE_HOME=str(home / '.cache'),
                   XDG_DATA_HOME=str(home / '.local/share'), XDG_STATE_HOME=str(home / '.local/state'))
        manifest = config / 'wallust/wallust.toml'
        original = manifest.read_text()
        parsed = tomllib.loads(original)
        # A successful render must create fresh files rather than passing by
        # inspecting committed sample colors. Existing unrelated files stay in
        # this explicitly disposable private test profile only.
        outputs = {}
        for name, template in parsed['templates'].items():
            target = template['target']
            assert target.startswith('~/.config/') and '..' not in Path(target).parts
            output = home / target[2:]
            assert output.resolve().is_relative_to(home.resolve())
            if output.exists():
                assert output.is_file() and not output.is_symlink()
                output.unlink()
            outputs[name] = output
        image = config / 'hypr/wallpaper_effects/.wallpaper_current'
        assert parsed['palette'] == 'saliencedark' and parsed['check_contrast'] is True
        manifest.write_text(re.sub(r'(?m)^palette\s*=.*$', 'palette = "salience"', original))
        negative = run('invalid-palette-negative-control', [binary, 'run', '-s', image], env)
        assert negative.returncode != 0 and b'unknown variant `salience`' in negative.stderr
        assert not any(path.exists() for path in outputs.values())
        manifest.write_text(original)
        actual = run('render', [binary, 'run', '-s', image], env)
        assert actual.returncode == 0, actual.stderr.decode(errors='replace')
        rendered = {}
        for name, output in outputs.items():
            assert output.is_file() and output.stat().st_size > 0, name
            content = output.read_bytes()
            assert b'{{' not in content and b'}}' not in content, name
            rendered[name] = dict(target=parsed['templates'][name]['target'], sha256=hashlib.sha256(content).hexdigest(), bytes=len(content))
        assert len(rendered) == 7
        checks = rofi_contrast(outputs['rofi'])
        template = config / 'wallust/templates/colors-rofi.rasi'
        # Exercise both fallback branches and preserve a passing wallpaper ink.
        with template.open('a') as stream:
            stream.write('\ndark-probe: {{ readable("#282828", "#282828") }};\n'
                         'light-probe: {{ readable("#808080", "#808080") }};\n'
                         'retained-probe: {{ readable("#fefecc", "#202020") }};\n')
        probe = run('low-contrast-fixture', [binary, 'run', '-s', image], env)
        assert probe.returncode == 0, probe.stderr.decode(errors='replace')
        output = outputs['rofi'].read_text()
        assert 'dark-probe: #ffffff;' in output
        assert 'light-probe: #000000;' in output
        assert 'retained-probe: #fefecc;' in output
        report = dict(renderer=version.stdout.decode().strip(), binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                      commands=commands, rendered=rendered, rofi_contrast=checks, scope='Native host renderer/config/template compatibility; no ARM or GUI acceptance claim')
        if evidence:
            (evidence / 'native-render.json').write_text(json.dumps(report, indent=2) + '\n')
        print('Real Wallust 3.5.2 render: 7 outputs and 9 Rofi contrast pairs verified; fallback and invalid-palette controls passed.')

if __name__ == '__main__':
    main()
