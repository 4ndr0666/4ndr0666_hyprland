#!/bin/sh
# Keep the original playdir entry point and use the same MPV gallery as Thunar.
exec python3 "$HOME/.config/4ndr0tools/thunar/actions.py" playdir "$@"
