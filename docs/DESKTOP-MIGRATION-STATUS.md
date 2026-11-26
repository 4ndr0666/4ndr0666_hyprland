# theworkpc migration status

This is the active status register for the personal desktop migration. Record
the exact candidate or native receipt when a state changes. The worklog is
chronological evidence. An instruction to apply an update does not attest to
installation.

## Current sequence

| Area | Source | Native | Exit criterion |
|---|---|---|---|
| LF on the desktop | Complete through 009f67a. | Installation verified by `lf-bookmark-review-ck4hkm9a.tar.gz`. The user confirmed the LF bookmark checks work on theworkpc. | Complete. |
| nsxiv bookmarks on the desktop | The disposable probe checks copy and move through the installed key handler. | The user reported PASS on theworkpc. The probe compares destination bytes for both actions and checks that move removes the source. | Complete for bookmarked copy and move. |
| getkeys bookmark sheets | Candidate 57fb32c updates LF, nsxiv and Vim and adds a Zsh sheet. Launcher, guarded update and rollback passed. | Receipt `getkeys-bookmarks-review-7ziqbn15.tar.gz` verifies all four installed sheets and 475 preserved paths. | Complete. User confirmed the updated sheets display on theworkpc. |
| Zsh startup and shared bookmarks | Complete through 69d7fa8, including directory history under `set -u`. | Receipt `zsh-bookmarks-review-zdz1k28o.tar.gz` verified. The latest update changed only `functions.zsh` and preserved 488 protected identities. | Fresh Zsh startup, `ref`, and directory navigation under `set -u` passed on theworkpc. Complete. LF, nsxiv, and Neovim native acceptance is recorded in their respective rows. |
| Zsh Python helpers | Candidate 0900cad protects existing project files named `env`, stops failed activation, uses explicit system Python for system helpers, exports `PIP_CACHE_DIR`, and fixes repeated directory visits. Golden Units and downloaded receiver checks passed. | Receipt `zsh-python-review-hbtmlmmr.tar.gz` verifies the three installed files and 476 preserved paths. On theworkpc, Python 3.14.10 and system pip 26.2.2 passed. Both `pytest` and `normalizer` resolve through `~/.local/bin`. | Complete. Native `py` preserved the existing `env` file, `pycd` entered Hive pytest, and repeated back/forward visits passed under `set -u`. |
| Neovim bookmark loader | Candidate bb15228 appends the XDG-aware loader to the captured desktop init, preserves prior supported inputs, and passes 155 Golden Units. The downloaded kit opened `bm-dirs` via `:edit ;bd` in a fresh Neovim fixture. | Receipt `neovim-bookmark-loader-review-vdukrvit.tar.gz` verifies the pinned init before and after, its unchanged mode, and 482 preserved identities including the generated map. The user reported PASS for `:edit ;bd` in fresh interactive Neovim on theworkpc. | Complete. |
| Legacy bookmark locations | Active reviewed routes moved to `~/.config/zsh`. The Neovim follow-up retires the obsolete source directive. | On theworkpc, Bash login uses `~/.bashrc`, which resolves to `~/.local/share/mybash/.bashrc`. `BASH_ENV` was unset. Both launchers resolve only to their migrated top-level paths in the observed PATH. The scoped scan found no literal callers of `zsh/bashrc` or the nested launchers. | Startup and launcher checks are complete for the observed paths. Keep the old directories and backups available. The MPV playlist matches remain unclassified if cleanup is requested. |
| Thunar MPV actions | Candidate ad00b1e removes the hard dependency on the optional MPV profile. Real MPV and Xfce caller expansion passed. | Receipt `thunar-mpv-review-glio4bf1.tar.gz` verifies the dispatcher installation and all 480 protected paths. The user confirmed the play scripts are fine on theworkpc. | Native Play Dir and PlayRecent accepted by user report. |
| Screenshot CLI | Candidate 1183633 explicitly offers captured bytes as `image/png` and retains the case-sensitive `~/Pictures/screenshots` path. All seven modes and the downloaded guarded receiver passed focused checks. | The user confirmed the save path and then confirmed area-capture clipboard copying works on theworkpc after the PNG update. | Save path and area clipboard accepted. Esc cancellation passed fixture tests and has no separate live report. |
| Rofi screenshot menu | Candidate 8671602 aligns the Super+Shift+S menu with `~/Pictures/screenshots` and `image/png`. Menu, CLI regression and guarded receiver tests passed. | Receipt `rofi-screenshot-review-9by7dzf_.tar.gz` verifies the candidate menu bytes, mode 0755, 12 preserved identities and eight available providers. | Native menu area capture accepted. It saved to the requested path and offered `image/png` after copying and after Viewnior closed. Readback identified a 104 × 72 PNG. The Super+Shift+S binding was observed in the live registry. |
| MPV background processes | Candidate 7298612 removes global idle, restores quit bindings, guards auto profiles, and gives players separate IPC sockets. Real isolated playback, playlist restoration and IPC discovery passed. | Receipt `mpv-config-review-nyus46vr.tar.gz` verifies all three installed paths and three protected identities. The user reported MPV 0.42.0 and confirmed both ordinary EOF exit and prompt process exit on window close. | Native lifecycle checks complete. See the separate MPV log and window policy check. |
| MPV log and window policy | Candidate 24fb02b gives each default player a runtime log and makes pause take precedence over fullscreen or maximized pinning. Prior on-top state and manual changes are preserved at policy exit. | Receipt `mpv-policy-review-_0ebu3wi.tar.gz` verifies candidate 24fb02b and three preserved identities. The original live checker failed with an unlabeled false expectation. Native MPV 0.42.0 created the expected log and selected the GPU driver. Both socket paths existed, but path-based IPC stopped yielding complete replies during startup. | Run the ordinary EOF smoke first, then checker b95159f. It uses persistent inherited IPC for window policy and tests the automatic socket with a headless queue listener. |
| Wider desktop caller audit | The existing whole-tree ledger and per-round evidence remain the baseline. | Workstation/provider checks remain open where the ledger records only source or installation evidence. | Resume the first confirmed caller gap after the bookmark round. Carry forward prior receipts and preferences. |
| Pi and fresh install | Separate integration track. Original refs retained. | Desktop acceptance does not certify Pi or fresh-install runtime. | Use the current Pi evidence and live Pi session for remaining Pi gates. |

## Retirements and retained entry points

| Functionality | Disposition |
|---|---|
| Dark/light switching | Explicitly retired. Maintained routes were removed. The user reported the desktop retirement working. Preserve independent theme selection and wallpaper behavior. |
| Game Mode | Explicitly retired. The maintained script is an inert compatibility notice for stale external callers. |
| UserConfigsSwitcher | Explicitly retired. The maintained script is an inert compatibility notice that cannot move or delete `UserConfigs`. |
| LosslessCut | Removed from maintained launcher and hint routes as requested. Package and user-owned file state remain outside this route retirement. |
| Hyprcat and Niri | Hyprcat is a separate config. Niri is on hold by user choice. |

A source commit, a downloadable installer, an installed configuration and live
acceptance each require their own evidence. Keep the original Pi refs and user
files. Push and destructive cleanup remain gated by explicit authorization.
