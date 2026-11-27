#!/usr/bin/env python3
"""Launch the installed stig console script with its text-layout return fix."""

import runpy
import sys


def repair_text_layout():
    from stig.tui import urwidpatches

    patched = getattr(urwidpatches, 'Text_patched', None)
    if patched is None:
        return False
    # Older Urwid reads the cached attribute itself. Newer Urwid returns the
    # override's result, exposing stig 0.14.2a0's missing return value.
    probe = patched('stig')
    if probe.get_line_translation(80) is not None:
        return False
    if not isinstance(getattr(probe, '_cache_translation', None), list):
        raise RuntimeError('Unrecognized stig text layout implementation')
    original = patched._update_cache_translation

    def update_and_return(self, maxcol, ta):
        result = original(self, maxcol, ta)
        return self._cache_translation if result is None else result

    patched._update_cache_translation = update_and_return
    return True


def main():
    console, *arguments = sys.argv[1:]
    repair_text_layout()
    sys.argv = [console, *arguments]
    runpy.run_path(console, run_name='__main__')


if __name__ == '__main__':
    main()
