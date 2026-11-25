# theworkpc migration status

This is the active status register for the personal desktop migration. Record
the exact candidate or native receipt when a state changes. The worklog is
chronological evidence. An instruction to apply an update does not attest to
installation.

## Current sequence

| Area | Source | Native | Exit criterion |
|---|---|---|---|
| LF on the desktop | Complete through 009f67a. | Installation verified by `lf-bookmark-review-ck4hkm9a.tar.gz`. `J/C/M` GUI result unreported. | Check the three routes with disposable files after the bookmark cutover. |
| Zsh startup and shared bookmarks | Complete through c29e3a2. All four captured startup files parse. Login, non-login, refresh and rollback passed in isolated fixtures. | The generated Neovim mapping exists and registered after manual sourcing. The Zsh installer receipt and fresh-shell result remain unreported. | Reconcile the receipt, then verify fresh terminal startup, `ref`, LF, and nsxiv keys 1/2 in a single pass. |
| Neovim bookmark loader | Reviewed `init.vim` already loads the canonical mapping. The follow-up replaces its footer with one XDG-aware loader. | Receipt `neovim-bookmark-loader-review-vq5q865x.tar.gz` verifies that candidate 231801a stopped before writing because the native `init.vim` differed from both reviewed inputs. The current live file and fresh-session result are pending. | Capture the current native `init.vim` privately, compare it with the reviewed file, and check `:edit ;bd` in a fresh Neovim session after reconciliation. |
| Legacy bookmark locations | Active reviewed routes moved to `~/.config/zsh`. The Neovim follow-up retires the obsolete source directive. | Old `shell/`, `shellz/`, LF map and Neovim map are retained. Unobserved consumers may still reference them. | Finish the native checks, then search actual callers before considering any removal. |
| Thunar PlayRecent | Complete through 440bfcc. | File transaction verified. Recent-view GUI observation remains unreported. | Test one entry in Thunar's Recent view. Keep it separate from folder browsing and MPV queue acceptance already recorded. |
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
