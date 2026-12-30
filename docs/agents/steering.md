# Agent Steering — 4ndr0666/4ndr0666_hyprland

## Agent skills

- **Framework:** `4ndr0neering-v12` (3-Path Triage: `Spike` | `Bounded` | `Architectural`; Verification Tiers `T0`–`T3`; Voluntary `PRG` enabled on `T1`–`T3` and security/CI/release `T0` edits).
- **Issue tracker:** `docs/agents/issue-tracker.md` (GitHub Issues, host-handoff mode via `gh`).
- **Triage labels:** `docs/agents/triage-labels.md` (5 canonical roles: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`).
- **Domain docs:** `docs/agents/domain.md` (single-context: `GLOSSARY.md` + `docs/adr/` created lazily).
- **Verification runners:** `python3 golden_unit_hash.py` + `tests/` + hosted `.github/workflows/{golden-units,core-shell-contracts,gup-history-continuity,oma,wallust-native-render}.yml`.
- **Dynamic doc generators:** None (`README.md` is authored directly).
- **UI parity:** `3lectric6lass` v1.3 baseline (Gates 1–4 web/MV3/GUI, Gate 5 TUI; Mode A/B fonts) for new `4ndr0tools`/GUI/TUI surfaces; preserve Wallust-generated Rofi/Waybar palettes on desktop.
- **Plane & ownership guards:** Keep source commits, guarded update kits, native `theworkpc` receipts, and live acceptance separate in `docs/DESKTOP-MIGRATION-STATUS.md`. Preserve Pi refs, `UserConfigs`, `UserScripts`, and host-local `monitors.lua`.
- **GitHub hygiene:** Delegate community health, CodeQL, Dependabot, release workflow, and ruleset alignment to `gh 4ndr0repo`.
