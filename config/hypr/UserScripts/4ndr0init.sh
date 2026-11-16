#!/usr/bin/env bash
# 4ndr0666 — initialize graphical providers, preserving established owners.
# Default: ensure providers once. --check: observe only, no starts or imports.
set -euo pipefail
exec python3 - "$@" <<'PY'
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import time


class StartupFailure(RuntimeError):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.exit_status = code if 0 < code < 256 else 128 - code if -127 <= code < 0 else 1


class Runtime:
    def __init__(self):
        if os.geteuid() == 0:
            raise ValueError('Run as the normal Hyprland user, without sudo.')
        self.context = {k: os.environ.get(k, '') for k in ('HYPRLAND_INSTANCE_SIGNATURE', 'WAYLAND_DISPLAY')}
        if any(not v or len(v) > 256 or any(ord(c) < 32 for c in v) for v in self.context.values()):
            raise ValueError('An explicit current Hyprland session is required.')
        self.directory = Path(os.environ.get('XDG_RUNTIME_DIR', ''))
        if not self.directory.is_absolute():
            raise ValueError('A private XDG_RUNTIME_DIR is required.')
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('XDG_RUNTIME_DIR is not a private owned directory.')
        self.env = dict(os.environ)
        # Never let an observation implicitly autolaunch a bus through libdbus.
        address = self.env.get('DBUS_SESSION_BUS_ADDRESS', '')
        if not address or 'autolaunch:' in address:
            self.env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + str(self.directory / 'bus')
        self.children = []
        self.events = []

    def command(self, argv, timeout=4):
        # Replies are bounded after capture; providers here are local trusted tools.
        try:
            p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, env=self.env, timeout=timeout)
        except FileNotFoundError as error:
            raise StartupFailure('Command not found: ' + argv[0], 127) from error
        except PermissionError as error:
            raise StartupFailure('Command is not executable: ' + argv[0], 126) from error
        if len(p.stdout) + len(p.stderr) > 65536:
            raise ValueError('Provider reply exceeds64KiB: ' + argv[0])
        return p.returncode, p.stdout.decode('utf-8', errors='replace')

    def bus(self, method, *args):
        return self.command(['dbus-send', '--session', '--dest=org.freedesktop.DBus', '--type=method_call', '--print-reply', '/org/freedesktop/DBus', 'org.freedesktop.DBus.' + method, *args])

    def owner(self, name):
        code, text = self.bus('NameHasOwner', 'string:' + name)
        match = re.search(r'^\s*boolean (true|false)\s*$', text, re.M)
        if code or not match:
            raise ValueError('Cannot determine D-Bus ownership of ' + name)
        return match[1] == 'true'

    def bus_ready(self):
        return self.command(['dbus-send', '--session', '--dest=org.freedesktop.DBus', '--type=method_call', '--print-reply', '/org/freedesktop/DBus', 'org.freedesktop.DBus.Peer.Ping'])[0] == 0

    def prepare_bus(self):
        if not self.bus_ready():
            candidate = self.directory / 'bus'
            if candidate.is_socket():
                self.env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=' + str(candidate)
            if not self.bus_ready():
                if not shutil.which('dbus-launch'):
                    raise ValueError('Session bus unavailable and dbus-launch is absent.')
                code, text = self.command(['dbus-launch', '--sh-syntax', '--exit-with-session'])
                address = re.search(r"^DBUS_SESSION_BUS_ADDRESS='([^'\n]+)';$", text, re.M)
                pid = re.search(r'^DBUS_SESSION_BUS_PID=(\d+);$', text, re.M)
                if code or not address or not pid:
                    raise ValueError('Private bus launch reply is unrecognized; inspect the session bus before retrying.')
                self.env['DBUS_SESSION_BUS_ADDRESS'] = address[1]
                self.env['DBUS_SESSION_BUS_PID'] = pid[1]
                self.events.append(dict(provider='dbus', action='PRIVATE_BUS_STARTED', pid=int(pid[1]), recovery='Bus is retained if later provider startup fails.'))
        if not self.bus_ready():
            raise ValueError('The selected D-Bus session bus is not reachable.')
        for argv in [['dbus-update-activation-environment', '--systemd', 'WAYLAND_DISPLAY', 'XDG_CURRENT_DESKTOP', 'HYPRLAND_INSTANCE_SIGNATURE'], ['systemctl', '--user', 'import-environment', 'WAYLAND_DISPLAY', 'XDG_CURRENT_DESKTOP', 'HYPRLAND_INSTANCE_SIGNATURE']]:
            code, _ = self.command(argv)
            if code:
                raise StartupFailure('Session environment import failed: ' + argv[0], code)

    def service(self, name):
        argv = ['systemctl', '--user', 'show', '--no-pager', '--property=LoadState', '--property=ActiveState', '--property=UnitFileState', '--', name]
        code, text = self.command(argv)
        values = {}
        for line in text.splitlines():
            key, sep, value = line.partition('=')
            if sep:
                if key in values:
                    raise ValueError('Duplicate service property: ' + name)
                values[key] = value
        if values.get('LoadState') == 'not-found':
            return False
        if code or values.get('LoadState') != 'loaded' or values.get('ActiveState') not in ['active', 'inactive', 'activating', 'deactivating', 'reloading', 'failed']:
            raise ValueError('Service ownership unavailable or masked: ' + name)
        if values['ActiveState'] in ['active', 'activating', 'deactivating', 'reloading']:
            return True
        if values.get('UnitFileState') == 'disabled':
            return False
        if values.get('UnitFileState') in ['enabled', 'enabled-runtime', 'static', 'indirect', 'linked', 'linked-runtime', 'alias', 'generated', 'transient']:
            return True
        raise ValueError('Unsupported service startup policy: ' + name)

    def processes(self, name):
        matches = []
        deadline = time.monotonic() + 3
        count = 0
        for path in Path('/proc').iterdir():
            if not path.name.isdecimal():
                continue
            count += 1
            if count > 8192 or time.monotonic() > deadline:
                raise ValueError('Process inventory incomplete; no duplicate will be launched.')
            try:
                if path.stat().st_uid != os.getuid() or (path / 'comm').read_text().strip() != name:
                    continue
                fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
                if fields[0] in ['Z', 'X']:
                    continue
                with (path / 'environ').open('rb') as stream:
                    raw = stream.read(65537)
                if len(raw) > 65536:
                    raise ValueError('Process environment too large to identify.')
                values = dict(v.split(b'=', 1) for v in raw.split(b'\0') if b'=' in v)
                if all(values.get(k.encode()) == v.encode() for k, v in self.context.items()):
                    after = (path / 'stat').read_text().rsplit(')', 1)[1].split()
                    if after[19] == fields[19]:
                        matches.append(int(path.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
        if len(matches) > 1:
            raise ValueError('Multiple current-session ' + name + ' processes; existing processes preserved.')
        return matches

    def start(self, name, argv):
        token = hashlib.sha256(json.dumps(self.context, sort_keys=True).encode()).hexdigest()[:20]
        path = self.directory / ('hypr-start-' + token + '-' + name + '.log')
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, 'ab') as log:
            info = os.fstat(log.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
                raise ValueError('Unsafe provider log preserved: ' + str(path))
            try:
                child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=self.env, close_fds=True)
            except FileNotFoundError as error:
                raise StartupFailure('Command not found: ' + argv[0], 127) from error
            except PermissionError as error:
                raise StartupFailure('Command is not executable: ' + argv[0], 126) from error
        self.children.append(child)
        self.events.append(dict(provider=name, action='DIRECT_CHILD_STARTED', pid=child.pid, log=str(path)))
        return child

    def wait_ready(self, check, name, child=None):
        deadline = time.monotonic() + 6
        while True:
            if child is not None and child.poll() is not None:
                raise StartupFailure(name + ' exited during startup, status ' + str(child.returncode), child.returncode)
            if check():
                return
            if time.monotonic() >= deadline:
                raise ValueError(name + ' readiness timed out; established providers were preserved.')
            time.sleep(.1)

    def portal(self, name, unit, candidates):
        if self.owner(name):
            self.events.append(dict(provider=name, action='EXISTING_BUS_OWNER_REUSED'))
            return
        # D-Bus activation delegates process lifetime to the installed owner.
        if self.bus('StartServiceByName', 'string:' + name, 'uint32:0')[0] == 0:
            self.wait_ready(lambda: self.owner(name), name)
            self.events.append(dict(provider=name, action='DBUS_ACTIVATION_READY'))
            return
        if self.service(unit):
            self.wait_ready(lambda: self.owner(name), name)
            self.events.append(dict(provider=name, action='EXISTING_SERVICE_READY'))
            return
        binary = next((p for p in candidates if os.path.isfile(p) and os.access(p, os.X_OK)), None)
        if not binary:
            raise ValueError('Missing portal executable: ' + name)
        child = self.start(unit.removesuffix('.service'), [binary])
        self.wait_ready(lambda: self.owner(name), name, child)

    def ensure(self):
        self.prepare_bus()
        self.portal('org.freedesktop.impl.portal.desktop.hyprland', 'xdg-desktop-portal-hyprland.service', ['/usr/lib/xdg-desktop-portal-hyprland', '/usr/libexec/xdg-desktop-portal-hyprland'])
        self.portal('org.freedesktop.portal.Desktop', 'xdg-desktop-portal.service', ['/usr/lib/xdg-desktop-portal', '/usr/libexec/xdg-desktop-portal'])
        matches = self.processes('awww-daemon')
        if self.command(['awww', 'query'])[0] == 0:
            self.events.append(dict(provider='awww', action='EXISTING_QUERYABLE_DAEMON_REUSED'))
        else:
            managed = self.service('awww-daemon.service')
            child = None if matches or managed else self.start('awww-daemon', ['awww-daemon', '--format', 'xrgb'])
            self.wait_ready(lambda: self.command(['awww', 'query'])[0] == 0, 'awww', child)
        matches = self.processes('waybar')
        if matches:
            self.events.append(dict(provider='waybar', action='EXISTING_SESSION_PROCESS_REUSED', pids=matches))
        elif self.service('waybar.service'):
            self.wait_ready(lambda: bool(self.processes('waybar')), 'waybar')
        else:
            child = self.start('waybar', ['waybar'])
            self.wait_ready(lambda: child.pid in self.processes('waybar'), 'waybar', child)
        return dict(status='PROVIDERS_OBSERVED_GUI_PENDING', events=self.events)

    def check(self):
        # Observation only: no import, activation, log/lock creation or process start.
        if not self.bus_ready():
            raise ValueError('Current session bus is unreachable; observation made no changes.')
        return dict(status='OBSERVED', portals={n:self.owner(n) for n in ['org.freedesktop.impl.portal.desktop.hyprland', 'org.freedesktop.portal.Desktop']}, wallpaper=dict(pids=self.processes('awww-daemon'), query_exit=self.command(['awww', 'query'])[0]), waybar_pids=self.processes('waybar'), services={n:self.service(n) for n in ['awww-daemon.service', 'waybar.service']}, native_graphical_acceptance='PENDING')

    def cleanup(self):
        errors = []
        for child in reversed(self.children):
            try:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=2)
            except (OSError, subprocess.SubprocessError) as error:
                errors.append(str(error))
        return errors


def main():
    parser = argparse.ArgumentParser(description='Ensure graphical providers without replacing established owners.', epilog='Common commands: 4ndr0init.sh (startup) | 4ndr0init.sh --check (read-only ownership report)')
    parser.add_argument('--check', action='store_true', help='observe only; never start, signal or import')
    args = parser.parse_args()
    runtime = Runtime()
    if args.check:
        print(json.dumps(runtime.check(), indent=2))
        return 0
    path = runtime.directory / 'hypr-graphical-start.lock'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'rb') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise ValueError('Unsafe graphical startup lock.')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another graphical initializer owns startup; no duplicate was launched.')
        def terminated(number, frame):
            raise SystemExit(128 + number)
        previous = signal.signal(signal.SIGTERM, terminated)
        try:
            try:
                print(json.dumps(runtime.ensure(), indent=2))
                return 0
            except BaseException:
                for error in runtime.cleanup():
                    print('Owned-child cleanup also failed: ' + error, file=sys.stderr)
                print('Established providers and any D-Bus-activated services were retained.', file=sys.stderr)
                raise
        finally:
            signal.signal(signal.SIGTERM, previous)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, StartupFailure, subprocess.SubprocessError) as error:
        print('Graphical initialization stopped: ' + str(error), file=sys.stderr)
        raise SystemExit(getattr(error, 'exit_status', 1))
PY
