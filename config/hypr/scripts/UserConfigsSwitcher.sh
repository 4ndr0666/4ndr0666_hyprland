#!/usr/bin/env bash
# Retired by explicit user preference during the Lua migration audit.
# Keep this compatibility notice so old launchers cannot move/delete the
# mandatory UserConfigs modules. The updater retains the original in its backup.
printf '%s\n' 'UserConfigsSwitcher is retired. Your active Lua configuration and existing backups are unchanged.' >&2
exit 0
