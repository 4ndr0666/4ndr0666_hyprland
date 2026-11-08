# Current gap register

| Area | Status | Remaining evidence or work |
|---|---|---|
| Frontend routing, confirmation, dry-run, rich UI | Mitigated; regression tested | Native visual acceptance of this revision |
| Temporary ownership and failure propagation | Mitigated; regression tested | Native signal/session acceptance |
| Signed recovery, lock preservation, ARM mirror separation | Mitigated; fake-provider tested | Controlled Arch/ARM integration tests, including valid trust-anchor recovery |
| Installer ownership, rollback, repeat, private harness | Mitigated; filesystem fixtures tested | Target installation acceptance |
| Cache rollback | OPEN | Legacy cache selection still sorts filenames lexically and can apply partial selections; exact package-version plan and all-input validation required before live use |
| CachyOS bootstrap | OPEN | Remote archive is not independently pinned; root execution and extraction require further mitigation. Do not use this workflow yet |
| Chaotic repository bootstrap | OPEN | Full key fingerprint, architecture support and transactional restoration require validation |
| Analysis report | OPEN | Some optional diagnostic failures can still become misleading zero counts |
| Ancillary selection paths and pamac translation | OPEN | Full provider/flag matrix and retry-picker failure coverage |
| Native package, firmware, bootloader and cleanup operations | PENDING | Disposable Arch test system and live acceptance; no cloud test establishes these |

The next source milestone is the OPEN advanced backend paths. This candidate must not be described as fully audited, fully certified, or ready for every destructive directive. No live package operation was run during this audit.
