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

## Guarded update for a captured Pi without Git

`scripts/build_hyprland_user_tools_update.py` builds a standalone Python file
from a collector report and a pinned source commit. Receiver-side Python does
not need this repository. The builder verifies that existing captured files match
known repository blobs; it does not convert an arbitrary custom-file hash into
permission to overwrite that file.

The generated artifact checks host, architecture, user, runtime anchors and every
destination before modification. It deploys six tool files, replaces only the two
recognized binding/hint files, and creates the three missing aliases. Unrelated
files are retained. Each changed file has an intent record and, where applicable,
a byte/mode-preserving backup. Existing commands, changed destinations, symlink
parents and hardlinked files cause refusal. A retained interrupted transaction
requires recovery before another application.

Normal execution performs no package operations. The explicit
`--install-dependencies` mode first checks the target and configuration baseline,
then invokes `sudo pacman -Syu --needed` for missing providers. This is a **full
Arch upgrade**, with pacman's normal transaction review and confirmation; it is
not a partial database refresh or an unattended `--noconfirm` operation. Declined
or failed package operations stop before this updater applies its config payload.
Package effects are separate and cannot be undone by its configuration rollback.

`--plan` is non-mutating for configuration and never installs dependencies. The
kit prints exact rollback and inside-Hyprland collection commands and retains a
private installation-evidence archive. Rollback validates every current file
and backup before restoring; later user edits are preserved by refusing recovery.
No updater reload, shutdown, process kill, network-owner change, Git operation or
implicit push is performed. File replacement can still be observed by an already
running compositor's own filesystem watcher; use the captured TTY for this update
and then start the normal `start-hyprland` session for graphical acceptance.

Installed byte identities and a passing receiver rehearsal do not certify GUI
behavior or privileged 4ndr0pac actions. SIGKILL/power loss can leave staging or
partial state; the durable journal, retained backups and observed filesystem state
are the recovery authority, not a promise that every trap always runs.

Arch/Arch Linux ARM package identities are separate from Python import names:
`prompt_toolkit` is provided by `python-prompt_toolkit` (underscore), and
`notify-send` by `libnotify`. The dependency hint and actual transaction share
one command builder and include only detected missing providers. Failed package
attempt records are retained; an exited, unsuccessful dependency attempt is not
an unfinished configuration transaction and does not require erasing update state
before retry. The guards run again on retry. The canonical fresh-install manifest
and 4ndr0pac fallback help use the same official package name.

The file-free MPV shortcut and its clickable hint launch
`mpv --player-operation-mode=pseudo-gui`. A bare command with no input normally
exits rather than opening a player. Pseudo-GUI mode supplies window/idle defaults
while retaining the user's mpv configuration precedence; it remains a direct MPV
invocation, with no change to the Shift+F10 media picker.

A follow-up kit may be built from an installed-target capture when existing
aliases are executable symlinks to their exact config-owned source and their
reported hashes agree with that known source. Regular/custom commands,
foreign/dangling targets and mismatched hashes still require review. Runtime
checks revalidate actual aliases before applying; unchanged files and links are
not rewritten. This permits scoped updates after the first installation.
