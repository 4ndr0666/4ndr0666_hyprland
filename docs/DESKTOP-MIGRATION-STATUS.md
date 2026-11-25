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
| Zsh startup and shared bookmarks | Complete through 69d7fa8, including directory history under `set -u`. | Receipt `zsh-bookmarks-review-zdz1k28o.tar.gz` verified. The latest update changed only `functions.zsh` and preserved 488 protected identities. | Fresh Zsh startup, `ref`, and directory navigation under `set -u` passed on theworkpc. LF and nsxiv acceptance is recorded above. Neovim fresh startup remains pending. |
| Zsh Python helpers | Candidate 0900cad protects existing project files named `env`, stops failed activation, uses explicit system Python for system helpers, exports `PIP_CACHE_DIR`, and fixes repeated directory visits. Golden Units and downloaded receiver checks passed. | Receipt `zsh-python-review-hbtmlmmr.tar.gz` verifies the three installed files and 476 preserved paths. On theworkpc, Python 3.14.10 and system pip 26.2.2 passed. Both `pytest` and `normalizer` resolve through `~/.local/bin`. | Complete. Native `py` preserved the existing `env` file, `pycd` entered Hive pytest, and repeated back/forward visits passed under `set -u`. |
| Neovim bookmark loader | Reviewed `init.vim` already loads the canonical mapping. The follow-up replaces its footer with one XDG-aware loader. | Receipt `neovim-bookmark-loader-review-vq5q865x.tar.gz` verifies that candidate 231801a stopped before writing because the native `init.vim` differed from both reviewed inputs. The current live file and fresh-session result are pending. | Check `:edit ;bd` in a fresh Neovim session. If it fails, capture the current native `init.vim` privately and reconcile it before preparing another update. |
| Legacy bookmark locations | Active reviewed routes moved to `~/.config/zsh`. The Neovim follow-up retires the obsolete source directive. | Old `shell/`, `shellz/`, LF map and Neovim map are retained. Unobserved consumers may still reference them. | Finish the native checks, then search actual callers before considering any removal. |
| Thunar MPV actions | The desktop report reopened PlayRecent and Play Dir. Candidate ad00b1e removes the hard dependency on the optional MPV profile. Real MPV and the Xfce caller expansion passed. | Receipt `thunar-mpv-review-glio4bf1.tar.gz` verifies the ad00b1e dispatcher installation and all 480 protected paths. Native playback remains pending. | Test Play Dir on a media folder and PlayRecent on a selected Recent item, including advancing to the older item. |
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
