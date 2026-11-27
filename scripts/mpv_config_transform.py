"""Exact edits for the reviewed desktop MPV configuration."""

import re

# get() has a default for properties that are temporarily unavailable, such
# as video metadata during startup, on audio-only files, or between items.
CONDITIONS = (
    ('height <= 720 or width <= 720',
     '(get("height", math.huge) <= 720 or get("width", math.huge) <= 720) and not (width == 1280 and height == 720)'),
    ('get("video-params/average-bpp") < 24 and not (get("video-params/w") > 7000 or get("video-params/h") > 3000)',
     'get("video-params/average-bpp", math.huge) < 24 and not (get("video-params/w", math.huge) > 7000 or get("video-params/h", math.huge) > 3000)'),
    ('get("video-params/avg-pq-y") < 0.21 and p.current_vo == "gpu-next"',
     'p.current_vo == "gpu-next" and get("video-params/avg-pq-y", math.huge) < 0.21'),
    ('get("video-params/max-luma") > 203',
     'get("video-params/max-luma", 0) > 203'),
    ('get("video-params/max-luma") > 203 and get("video-target-params/max-luma") > 203 and p.current_vo == "gpu-next"',
     'p.current_vo == "gpu-next" and get("video-params/max-luma", 0) > 203 and get("video-target-params/max-luma", 0) > 203'),
    ('(speed * audio_speed_correction) > 0 and ((speed * audio_speed_correction) < 0.96 or (speed * audio_speed_correction) > 1.04) and not (get("estimated-vf-fps") > 47 or get("display-fps") > 120)',
     '(get("speed", 0) * get("audio-speed-correction", 0)) > 0 and ((speed * audio_speed_correction) < 0.96 or (speed * audio_speed_correction) > 1.04) and not (get("estimated-vf-fps", math.huge) > 47 or get("display-fps", math.huge) > 120)'),
    ('get("estimated-vf-fps") > 47 or get("display-fps") > 120',
     'get("estimated-vf-fps", 0) > 47 or get("display-fps", 0) > 120'),
    ('get("video-params/w") > 7000 or get("video-params/h") > 3000',
     'get("video-params/w", 0) > 7000 or get("video-params/h", 0) > 3000'),
    ('get("video-params/aspect") > 16 / 9',
     'get("video-params/aspect", 0) > 16 / 9'),
    ("path:find('://') ~= nil or path:find('^magnet:') ~= nil",
     'get("path", ""):find("://", 1, true) ~= nil or get("path", ""):find("^magnet:") ~= nil'),
    ('vid and not get("current-tracks/video/albumart") and estimated_frame_count <= 1',
     'vid and not get("current-tracks/video/albumart") and get("estimated-frame-count", math.huge) <= 1'),
    ('((width ==3840 and height ==2160) and p["estimated-vf-fps"]>=31)',
     'width == 3840 and height == 2160 and get("estimated-vf-fps", 0) >= 31'),
    ('((width ==1920 and height ==1080) and not p["video-frame-info/interlaced"] and p["estimated-vf-fps"]>=31)',
     'width == 1920 and height == 1080 and get("video-frame-info/interlaced") == false and get("estimated-vf-fps", 0) >= 31'),
    ('((width ==1920 and height ==1080) and p["video-frame-info/interlaced"] and p["estimated-vf-fps"]<31)',
     'width == 1920 and height == 1080 and get("video-frame-info/interlaced") == true and get("estimated-vf-fps", math.huge) < 31'),
)


def replace_reviewed(raw, before, after, count=1):
    if raw.count(before) != count:
        raise ValueError('Reviewed MPV structure has changed')
    return raw.replace(before, after)


def update_mpv_conf(raw):
    raw = replace_reviewed(raw, b'\nidle=yes\n', b'\n', count=2)
    raw = replace_reviewed(raw, b'\ninput-ipc-server=/tmp/mpvsocket\n', b'\n')
    raw = replace_reviewed(raw, b'\n[playdir]\n',
                           b'\n[queue-listener]\nprofile-desc=Keep MPV waiting for IPC queue requests\nidle=yes\n'
                           b'\n[legacy-queue-listener]\nprofile-desc=Single MPV listener for fixed-path clients\n'
                           b'profile=queue-listener\ninput-ipc-server=/tmp/mpvsocket\n\n[playdir]\n')
    raw, count = re.subn(rb'^screenshot-dir=.*$', b'screenshot-dir="~/Pictures/screenshots"',
                         raw, flags=re.MULTILINE)
    if count != 1:
        raise ValueError('Reviewed MPV screenshot destination has changed')
    raw = replace_reviewed(raw, b' interpolation=no # turn off interpolation because presume 60fps\n', b'')
    for before, after in CONDITIONS:
        raw = replace_reviewed(raw, f'profile-cond={before}\n'.encode(), f'profile-cond={after}\n'.encode())
    # These auto profiles manage per-file shaders and filters in playlists.
    for name in ('4k60', 'full-hd60', 'full-hd-interlaced', 'hd'):
        line = f' profile-desc={name}\n'.encode()
        raw = replace_reviewed(raw, line, line + b' profile-restore=copy-equal\n')
    return raw


def update_mpv_input(raw):
    raw = replace_reviewed(raw, b'# SETUP CYCLICAL COMMANDS',
                           b'# PLAYER LIFECYCLE\nCLOSE_WIN        quit\nq                quit\nQ                quit-watch-later\n\n# SETUP CYCLICAL COMMANDS')
    return replace_reviewed(raw, b'\nV                vf toggle vapoursynth=',
                            b'\nAlt+v            vf toggle vapoursynth=')
