# Current gap register

| Area | Status | Remaining evidence or work |
|---|---|---|
| Frontend routing, confirmation, dry-run, rich UI | Mitigated; regression tested | Native visual acceptance of this revision |
| Temporary ownership and failure propagation | Mitigated; regression tested | Native signal/session acceptance |
| Signed recovery, lock preservation, ARM mirror separation | Mitigated; fake-provider tested | Controlled Arch/ARM integration tests, including valid trust-anchor recovery |
| Installer ownership, rollback, repeat, private harness | Mitigated; filesystem fixtures tested | Target installation acceptance |
| Cache rollback | Mitigated; planner tested | Exact metadata/history/current-state checks and complete plan validation implemented. Native transaction and interruption tests remain pending; mixed install/remove plans explicitly record partial failure. |
| CachyOS bootstrap | Source mitigation implemented; acceptance pending | Local signed-package transaction helper replaces remote script execution. Full trust-anchor provenance, real provider execution, kernel/GRUB recovery and interrupted package recovery remain pending. |
| Chaotic repository bootstrap | Source mitigation implemented; acceptance pending | Full fingerprint and isolated signature verification, architecture guard, serialized configuration updates and restoration tests implemented. Independent fingerprint provenance and native package/keyring recovery remain pending. |
| Analysis report | Mitigated; provider failure tested | Unavailable diagnostics remain visible and produce nonzero status. Native provider acceptance pending. |
| Ancillary selection paths and pamac translation | OPEN | Full provider/flag matrix and retry-picker failure coverage |
| Native package, firmware, bootloader and cleanup operations | PENDING | Disposable Arch test system and live acceptance; no cloud test establishes these |

The next source milestone is the OPEN advanced backend paths. This candidate must not be described as fully audited, fully certified, or ready for every destructive directive. No live package operation was run during this audit.

CachyOS upstream inspected 2026-11-08: official archive SHA256 a1e3a74bdd12c10ac7317079e3e8c8e7d5557d818e4d4021364005a336b6afdc. Its script replaces pacman, uses a fixed /etc/pacman.conf.bak, and suppresses AWK errors. Hash pinning alone is insufficient; a locally maintained transaction implementation remains required. Archive inspected only, not executed.
