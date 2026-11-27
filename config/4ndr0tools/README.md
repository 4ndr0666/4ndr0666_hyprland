# Configuration-owned user tools

This directory is the canonical home selected by the user for these tools.
4ndr0pac frontend and sibling backend must be deployed together. The uploaded
pair and installer exactly match scr commit fa7320319676dbc690e89f25b8bae0dbb0afae5a:

- 4ndr0pac SHA256 81dc702b7d661f42cac3e123e64151b33cb28fa53d61cd79bdf6dcccbf4ded1f
- 4ndr0pac.sh SHA256 54107c7224f259f0124d735c4c2fabfcceb21866492f2f45a3e8e3a70edc8474
- install.sh SHA256 bb368a4207089d7d74a06ac4d318abe67ff8fb2d56ef39d707ac435d2ae36a54

The current standalone installer supports user-local and privileged locations,
but the Hyprland workflow does not invoke it or any package-manager action.
Normal copy/install/upgrade deploys these configuration-owned sources, then
`scripts/deploy_user_tools.py` connects missing user-local launch names. Existing
commands remain untouched; unavailable conflicting commands are reported instead
of overwritten. No global PATH or user preference is changed.

wl-media is the supplied Wofi media selector. wofi_media.sh is the requested
launch name; deployment must explicitly provide that alias rather than silently
invent another implementation. Its menu uses desktop-specific media directories
only when mounted and offers manual directory entry on other machines.
Dependencies: bash, Python 3, wofi, mpv, notify-send and GNU coreutils/find/grep.
`media_ipc.py` discovers actual same-user mpv IPC endpoints through Linux /proc,
preserves complete socket paths, checks SO_PEERCRED and requires an acknowledged
queue request. It does not start mpv or configure an IPC server by itself; existing
mpv instances must enable IPC. An unacknowledged request is an unknown outcome,
so inspect playback before retrying. Playlist writes are staged and empty directories
are normal results. The exposed modes are directory playback and file browsing.
Backend actions in 4ndr0pac require their own package-manager dependencies and
permissions. Frontend tests with a fake backend do not certify those actions.

Importing these sources does not install them or execute their system actions.

## Historical UI reconciliation

The prompt_toolkit Electric Glass UI existed in scr commit
713a1959b30fc8aebcd0a2b78b80f3b18955ade0 (frontend SHA256
35d613eed23b7441d22fd135b5f5aa09472e81340f4f242be33db69101cad299).
The GUP commit f97d82cad09073db187454b6e8ee4f87c5495714 added confirmation
coverage but replaced that UI with plain input. This imported frontend restores
the historical UI, completion, history, theme and non-TTY fallback while keeping
the newer confirmation mapping and one-shot safety path. Historical hashes above
identify supplied baselines, not revised file hashes.

python-prompt_toolkit is declared in the canonical package manifest. The tools
root is included in the normal configuration copy workflow. An existing Pi
installation still needs its own native evidence; copying these sources into Git
does not establish installed command availability. `4ndr0pac`, `wl-media`, and
`wofi_media.sh` are linked from ~/.local/bin only when absent. The media alias and
package-manager alias are called by absolute user-local paths in bindings/hints,
so start-hyprland does not need a shell-specific PATH modification. Do not invoke
the preserved system installer automatically.
