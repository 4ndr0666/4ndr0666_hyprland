#!/bin/bash
# Canonical package ownership manifest for the mandatory installation path.
# Feature-specific modules remain responsible for their own opt-in packages.

BASE_PACKAGES=(
  base-devel
  archlinux-keyring
  findutils
)

INSTALLER_RUNTIME_PACKAGES=(
  libnewt
  pciutils
)

CORE_PACKAGES=(
  bc
  cliphist
  coreutils
  curl
  dbus
  grim
  gvfs
  gvfs-mtp
  hyprpolkitagent
  hyprpicker
  imagemagick
  jq
  kitty
  kvantum
  libnotify
  libqalculate
  libspng
  network-manager-applet
  pamixer
  pavucontrol
  playerctl
  python-gobject
  python-prompt_toolkit
  python-requests
  python-pyquery
  qt5ct
  qt6ct
  qt6-svg
  rofi
  slurp
  swappy
  swaync
  waybar
  psmisc
  wl-clipboard
  xdg-desktop-portal
  xdg-desktop-portal-hyprland
  xdg-user-dirs
  xdg-utils
  yad
)

AUR_PACKAGES=(
  awww
  wallust
  wlogout
)

PIPEWIRE_PACKAGES=(
  pipewire
  wireplumber
  pipewire-audio
  pipewire-alsa
  pipewire-pulse
  sof-firmware
)

HYPRLAND_PACKAGES=(
  hyprland
  hypridle
  hyprlock
)

FONT_PACKAGES=(
  adobe-source-code-pro-fonts
  noto-fonts-emoji
  otf-font-awesome
  ttf-droid
  ttf-fira-code
  ttf-fantasque-nerd
  ttf-jetbrains-mono
  ttf-jetbrains-mono-nerd
  noto-fonts
)

# shellcheck disable=SC2034 # Sourced contract consumers inspect the canonical package superset.
CANONICAL_BASELINE_PACKAGES=(
  "${BASE_PACKAGES[@]}"
  "${INSTALLER_RUNTIME_PACKAGES[@]}"
  "${CORE_PACKAGES[@]}"
  "${PIPEWIRE_PACKAGES[@]}"
  "${HYPRLAND_PACKAGES[@]}"
  "${FONT_PACKAGES[@]}"
)

# shellcheck disable=SC2034 # Sourced contract consumers inspect the canonical AUR package superset.
FONT_AUR_PACKAGES=(
  ttf-victor-mono
)

# shellcheck disable=SC2034 # Sourced contract consumers inspect the canonical AUR package superset.
CANONICAL_BASELINE_AUR_PACKAGES=(
  "${AUR_PACKAGES[@]}"
  "${FONT_AUR_PACKAGES[@]}"
)
