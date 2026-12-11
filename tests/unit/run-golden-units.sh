#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

TESTS=(
  tests/unit/test-packages.sh
  tests/unit/test-package-manifest-atomicity.sh
  tests/unit/test-pacman-sync-invariant.sh
  tests/unit/test-systemd.sh
  tests/unit/test-files.sh
  tests/unit/test-dotfiles.sh
  tests/unit/test-dotfile-backup-atomicity.sh
  tests/unit/test-dotfile-destructive-patterns.sh
  tests/unit/test-bootstrap.sh
  tests/unit/test-zsh-pinned-clone.sh
  tests/unit/test-bootstrap-docs.sh
  tests/unit/test-bootstrap-authority.sh
  tests/unit/test-release-ref-consistency.sh
  tests/unit/test-aur-bootstrap.sh
  tests/unit/test-installer-entrypoint.sh
  tests/unit/test-installer-fail-closed.sh
  tests/unit/test-package-boundary.sh
  tests/unit/test-legacy-installer-removal.sh
  tests/unit/test-no-legacy-install-package.sh
  tests/unit/test-remote-exec-invariant.sh
  tests/unit/test-self-update-boundary.sh
  tests/unit/test-sddm-rollback.sh
  tests/unit/test-sddm-theme-transaction.sh
  tests/unit/test-copy-orchestration-boundary.sh
  tests/unit/test-core-script-contracts.sh
  tests/unit/test-gup-history-continuity.sh
  tests/unit/test-copy-phase1-atomicity.sh
  tests/unit/test-copy-transaction-runtime.sh
  tests/unit/test-copy-source-immutability.sh
  tests/unit/test-copy-cwd-portability.sh
  tests/unit/test-config-only-dot-repository.sh
  tests/unit/test-github-actions-pinned.sh
  tests/unit/test-waybar-script-config-boundary.sh
  tests/unit/test-waybar-hyprland-script-contract.sh
  tests/unit/test-waybar-symlink-restoration.sh
  tests/unit/test-rofi-search-config-boundary.sh
  tests/unit/test-wallpaper-effect-config-boundary.sh
  tests/unit/test-rainbow-borders-runtime-contract.sh
  tests/unit/test-rainbow-borders-toggle.sh
  tests/unit/test-compositor-shell-installers.sh
  tests/unit/test-waybar-wallust-pipeline.sh
  tests/unit/test-rainbow-lua-ipc.sh
  tests/unit/test-personal-alacritty-launcher.sh
  tests/unit/test-personal-path-helpers.sh
  tests/unit/test-personal-path-update.sh
  tests/unit/test-current-desktop-routes.sh
  tests/unit/test-hyprsunset.sh
  tests/unit/test-desktop-menu-paths.sh
  tests/unit/test-screenshot-cli.sh
  tests/unit/test-refresh-path-contract.sh
  tests/unit/test-appearance-ownership.sh
  tests/unit/test-lua-controls.sh
  tests/unit/test-game-mode-retirement.sh
  tests/unit/test-media-backlight.sh
  tests/unit/test-volume-sounds.sh
  tests/unit/test-keyboard-path-inventory.sh
  tests/unit/test-keyboard-global-update.sh
  tests/unit/test-lock-weather.sh
  tests/unit/test-weather-cache.sh
  tests/unit/test-idle-origin.sh
  tests/unit/test-session-actions-capture.sh
  tests/unit/test-session-actions-repair.sh
  tests/unit/test-exhaustive-hypr-capture.sh
  tests/unit/test-personal-layout-routes.sh
  tests/unit/test-touchpad-control.sh
  tests/unit/test-wallpaper-effects-integration.sh
  tests/unit/test-wallpaper-picker.sh
  tests/unit/test-personal-picker-calc.sh
  tests/unit/test-key-hints-chain.sh
  tests/unit/test-rofibeats.sh
  tests/unit/test-local-bin-update.sh
  tests/unit/test-us-keyboard-preference.sh
  tests/unit/test-per-window-retirement-and-rofi-scope.sh
  tests/unit/test-newsboat-downloads.sh
  tests/unit/test-bashmount-integration.sh
  tests/unit/test-transmission-integration.sh
  tests/unit/test-stig-compat.sh
  tests/unit/test-link-dispatch.sh
  tests/unit/test-idle-session.sh
  tests/unit/test-idle-startup-update.sh
  tests/unit/test-waybar-native-idle.sh
  tests/unit/test-native-idle-update.sh
  tests/unit/test-darklight-retirement.sh
  tests/unit/test-lf-hint-alignment.sh
  tests/unit/test-user-tool-launchers.sh
  tests/unit/test-user-tools-native-update.sh
  tests/unit/test-4ndr0pac-ui.sh
  tests/unit/test-4ndr0pac-audit.sh
  tests/unit/test-wallust-current-wallpaper.sh
  tests/unit/test-waybar-wallust-orchestration.sh
  tests/unit/test-wallust-ghostty-alignment.sh
  tests/unit/test-wallust-lua-consumer.sh
  tests/unit/test-wallust-template-integrity.sh
  tests/unit/test-gamemode-wallust-boundary.sh
  tests/unit/test-quickshell-overview-boundary.sh
  tests/unit/test-ags-retirement-boundary.sh
  tests/unit/test-runtime-orchestration-boundaries.sh
  tests/unit/test-current-tree-integrity.sh
  tests/unit/test-quickshell-overview-single-source.sh
  tests/unit/test-runtime-path-integrity.sh
  tests/unit/test-weather-fallback-boundary.sh
  tests/unit/test-gup-capability-contract-matrix.sh
  tests/unit/test-keybind-reachability.sh
  tests/unit/test-keybind-parser-lua-authority.sh
  tests/unit/test-cava-lifecycle.sh
  tests/unit/test-portal-lifecycle.sh
  tests/unit/test-documentation-current-authority.sh
  tests/unit/test-uninstall-symmetry-contract.sh
  tests/unit/test-capability-superset-contract.sh
  tests/unit/test-rofi-runtime-connectivity.sh
  tests/unit/test-swaync-runtime-connectivity.sh
  tests/unit/test-terminal-config-connectivity.sh
  tests/unit/test-monitor-user-config-connectivity.sh
  tests/unit/test-workspace-policy-update.sh
  tests/unit/test-express-assets-preservation.sh
  tests/unit/test-express-backup-preservation.sh
  tests/unit/test-user-scripts-preservation.sh
  tests/unit/test-express-userconfigs-preservation.sh
  tests/unit/test-legacy-userconfig-archive.sh
  tests/unit/test-asset-deployment-connectivity.sh
  tests/unit/test-autodispatch-lifecycle.sh
  tests/unit/test-4ndr0init-lifecycle.sh
  tests/unit/test-network-backend.sh
  tests/unit/test-graphical-runtime-deployment.sh
  tests/unit/test-graphical-session-ownership.sh
  tests/unit/test-keyboard-layout-lifecycle.sh
  tests/unit/test-wallpaper-effect-lifecycle.sh
  tests/unit/test-themechanger-lifecycle.sh
  tests/unit/test-detection-lifecycle.sh
  tests/unit/test-refresh-nowaybar-lifecycle.sh
  tests/unit/test-quickshell-refresh-connectivity.sh
  tests/unit/test-pristine-source-staging.sh
  tests/unit/test-resolution-profile-transaction.sh
  tests/unit/test-waybar-link-transaction.sh
  tests/unit/test-clock-12h-mandatory.sh
  tests/unit/test-gtk-theme-installer.sh
  tests/unit/test-installer-dry-run.sh
  tests/unit/test-nvidia-installer-contract.sh
  tests/unit/test-canonical-package-manifest.sh
  tests/unit/test-arch-family-detection.sh
  tests/unit/test-notification-daemon-supersession.sh
  tests/unit/test-oma-harness-contract.sh
  tests/unit/test-oma1-runtime-contract.sh
  tests/unit/test-oma2-evidence-contract.sh
  tests/unit/test-oma2-dependency-contract.sh
  tests/unit/test-oma2-destructive-gate-contract.sh
  tests/unit/test-oma2-evidence-finalization-contract.sh
  tests/unit/test-oma2-evidence-allocation-contract.sh
  tests/unit/test-oma2-temp-cleanup-contract.sh
  tests/unit/test-oma-graphical-certification-packet.sh
  tests/unit/test-oma-harness.sh
  tests/unit/test-oma-runner-executable-contract.sh
  tests/unit/test-overlay-composition-error-semantics.sh
  tests/unit/test-refresh-lifecycle.sh
  tests/unit/test-sddm-native-assets.sh
  tests/unit/test-lua-config-superset-integrity.sh
  tests/unit/test-gup-v7-toolchain.sh
)

failures=()

for test in "${TESTS[@]}"; do
  printf '\n=== %s ===\n' "$test"
  if bash "$ROOT/$test"; then
    printf '[PASS] %s\n' "$test"
  else
    failures+=("$test")
    printf '[FAIL] %s\n' "$test" >&2
  fi
done

printf '\n=== Golden Unit Summary ===\n'
printf 'Total: %d\n' "${#TESTS[@]}"
printf 'Failed: %d\n' "${#failures[@]}"

if ((${#failures[@]})); then
  printf 'Failed units:\n' >&2
  printf ' - %s\n' "${failures[@]}" >&2
  exit 1
fi

printf '%s\n' 'All Golden Units passed.'
