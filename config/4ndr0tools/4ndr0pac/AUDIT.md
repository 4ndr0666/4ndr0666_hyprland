# 4ndr0pac audit — 2026-11-08

Baseline: ee1c6e8fb0fe0249b6bdf3e89ff06e00572bf22a, the repaired prompt_toolkit frontend with the supplied current backend. Uploaded v1 is comparison evidence, not a replacement baseline. The uploaded installer is byte-identical to the baseline installer. Original upload hashes are in supplied-sha256.json.

## Completed source mitigations

- Temporary files belong to one private invocation directory. Cleanup never sweeps another invocation, backup, or shared prefix. Cleanup errors preserve the primary failure status.
- Interactive backend directives run in separate Bash processes, so a menu error handler cannot disable errexit throughout a directive.
- Recovery keeps configured signature verification, uses installed trust anchors, and stops when signed recovery cannot succeed. It no longer deletes the keyring, edits package database descriptors, or installs unsigned upgrades. This intentionally corrects the previous tests requiring SigLevel=Never.
- Existing pacman locks are preserved. Failure of an update is not interpreted as evidence that blanket file overwriting is appropriate.
- ARM keeps its configured mirrors and rejects the desktop repository/kernel workflows. Native installation uses pacman, and direct arguments retain their quoting. File searches do not refresh the database.
- Main install/remove selectors reject failed database output before selection. No-orphan results are distinguished from diagnostic failures.
- Configuration editing includes the active Hyprland Lua file and XDG configuration home. Desktop removal archives configurations instead of deleting them.
- The installer syntax-checks every shell file and the extensionless Python frontend, rejects payload links/special files, serializes transactions, rejects recursive source/target layouts, preserves ancillary files and previous installations, and makes exact repeats no-ops.
- Installer tests use a private invocation directory, without sudo or writes to /usr/local/bin. Prior rollback and failure-injection cases remain connected to the repository Golden Unit runner.

## Preservation and evidence limits

The 25 frontend directives remain exposed. v1's Analyze-to-update and dependency-tree-to-Topgrade misrouting are corrected in the established baseline and remain corrected. Rich completion/history, fallback menu, confirmations, one-shot commands and dry-run remain. Risky implementations listed above are translated to bounded behavior; they are not claimed byte-identical or an unrestricted semantic superset.

Tests substitute package commands and exercise actual frontend/backend dispatch and private installer transactions. They do not establish successful Arch package operations, firmware changes, repository trust, or bootloader recovery. The historical gap register's closed labels are evidence of its narrower tests, not certification of this candidate.

## Execution

Run `bash tests/unit/test-4ndr0pac-audit.sh` from the repository root. It performs no package transactions. A normal-user `bash config/4ndr0tools/4ndr0pac/install.sh` installs into the user configuration and creates ~/.local/bin/4ndr0pac; sudo retains the system-wide installation mode. Installation is a separate operator action.

Full GUP certification remains OPEN. See GUP_GAP_REGISTER.md before deployment.

## Follow-up work order

Diagnostics now preserve each report section while reporting unavailable providers explicitly. Rollback uses rollback_plan.py, deployed alongside the frontend/backend: it parses exact ALPM transitions, requires contiguous selected history and matching installed state, queries archive metadata, validates every required version before mutation, records plans and command exits, rechecks package state/archive hashes, verifies the final state and recognizes already-reversed plans. Mixed install/remove plans require two pacman transactions and are explicitly not advertised as atomic. Native failure/recovery testing remains outstanding.

The preceding checkpoint narrowed flag= parsing; the superset review identified that as a regression. Flags are again accepted before or after the directive, with an explicit -- separator for literal arguments, and are forwarded through the interactive child process. Behavioral regression cases cover the restored contract.

## Repository transaction repair

The downloaded root-executed CachyOS archive is replaced by repository_setup.py. The same helper handles Chaotic setup. It verifies the expected primary fingerprint in a private GnuPG home and verifies all bootstrap package signatures before invoking pacman-key or pacman. CachyOS filenames are obtained from the official repository index; signed package payloads remain the authenticity gate. Package-manager replacement and removal/reinstallation behavior remain explicit commands in the journal. Configurations are parsed by complete sections, syntax-checked, replaced atomically with ownership/mode preservation, and restored only if the live contents still match the candidate. Recovery journals disclose that packages and keys may have changed; they do not claim package transactions are atomic.

Thirty-one focused cases and the private installer fault-injection harness pass. A fault after configuration rename is covered. Bootstrap fingerprints were resolved from the previously used long key IDs using the Ubuntu keyserver; independent distribution-source confirmation and real signed bootstrap execution remain review obligations. No live repository, keyring or package change was performed by these tests.
