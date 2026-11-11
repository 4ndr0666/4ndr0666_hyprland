# Configuration-owned tool launch integration

The user selected the Hyprland configuration tree as the canonical home for
`4ndr0pac` and `wl-media`. Normal `copy.sh` installation/upgrade copies their
payload, restores user Hyprland files, and calls `scripts/deploy_user_tools.py`.
That last step creates missing user-local launch names without invoking the
package-manager installer or replacing existing user commands.

| User action | Active consumer | Provider |
|---|---|---|
| Super+F2 | UserKeybinds / KeyHints | LF, unchanged |
| Super+F10 | UserKeybinds / KeyHints | MPV, unchanged |
| Super+Shift+F8 | UserKeybinds / KeyHints | `~/.local/bin/4ndr0pac` → complete config-owned frontend/backend/helpers |
| Super+Shift+F10 | UserKeybinds / KeyHints | `~/.local/bin/wofi_media.sh` → config-owned `wl-media` |
| Direct `wl-media` | User-local launcher | Same media implementation and sibling `media_ipc.py` |

The two maintained tool bindings and clickable hints use explicit user-local
paths, including homes containing spaces. They do not depend on start-hyprland
inheriting `~/.local/bin` in PATH. Existing user command files/links remain active
and unchanged. Non-executable conflicts are reported as unavailable; the helper
does not chmod or overwrite them. Failed publication removes only links created
by that invocation and preserves intervening edits.

The media queue resolves full paths from the current user's actual MPV socket
owners via Linux /proc and verifies SO_PEERCRED after connecting. It sends one
JSON request and requires MPV acknowledgement. Runtime-only/abstract/control-
character socket paths that cannot be represented in Wofi's line menu are not
offered. MPV must already expose an IPC endpoint; the utility does not start an
IPC server or alter MPV configuration. An acknowledgement failure is an unknown
queue outcome; inspect playback before retrying. Empty media directories are a
normal result and playlist writes are staged before replacing their owned output.

Verification uses real Lua execution with a small Hyprland API adapter, real
filesystem and Unix sockets/peer credentials, and explicit fake GUI/backend
providers. It proves the tested integration contract, not native graphical
acceptance or safety of every privileged 4ndr0pac directive. The pre-existing
repository/keyring/GRUB audit remains separate and open.

For an existing Pi without a checkout, do not run a generic Git merge or copy all
UserConfigs over personalized files. First run the standalone read-only collector
inside the existing graphical session. It records source/provider identities and
only recognized routing identities for selected active bindings, creates a private
evidence archive, and changes no compositor, services, packages or configuration.
It never executes an unknown user utility merely to determine its version.

Native acceptance remains pending until actual target state and the installed
candidate's behavior are reconciled. Existing dark/light retirement, manual theme
and wallpaper choices, night-light, and the Pi/desktop network backend distinction
are outside these source changes and remain preserved.
