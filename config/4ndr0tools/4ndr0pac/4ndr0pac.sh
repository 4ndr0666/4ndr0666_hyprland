#!/usr/bin/env bash
# Author: 4ndr0666
# v1.6.0 — audited & hardened (see AUDIT.md): 't' now selects Topgrade
# (dependency tree OF is 'tree'/'7'), 'flag=' forwarding actually works,
# db.lck is only removed when stale, /var/log purge is confirmed and
# preserves pacman.log, fzf/paccache guarded, pamac flags translated,
# new read-only 's' System Analyze directive.
set -Eeuo pipefail
#                   #=== 4ndr0pac ===#
# Description: Advanced Arch Linux Package Manager UI (Production Grade).
# -----------------------------------------------------------------------

# --- COLORS + CONSTANTS ---
RED='\e[31m'
CYAN='\e[36m'
BRED='\e[41m'
INV='\e[7m'
BOLD='\e[1m'
RESET='\e[0m'
AUR_Helper=""
argument_flag=()
argument_input=""
argument_args=()
BACKEND_PATH="$(readlink -f -- "${BASH_SOURCE[0]}")"

# --- AUR HELPER DETECTION ---
detect_aur_helper() {
	if [[ -n "$AUR_Helper" ]]; then return 0; fi
	local helpers=(yay paru pikaur aurman pakku trizen pacaur pamac)
	for h in "${helpers[@]}"; do
		if command -v "$h" &>/dev/null; then
			AUR_Helper="$h"
			return 0
		fi
	done
	AUR_Helper="pacman"
}

# --- UNIFIED AUR/PACMAN EXECUTION HANDLER ---
aur_exec() {
	local cmd=()
	case "$AUR_Helper" in
	paru) cmd=("$AUR_Helper" "${argument_flag[@]}" --sudoloop "$@" --color always) ;;
	pamac)
		# v1.6: translate pacman-style flags — pamac has its own subcommands
		# (the old code sent 'pamac -S pkg', which always fails).
		local sub=(install)
		case "$1" in
		-Syu | -Syuu) sub=(update -a) ;;
		-Ss*) sub=(search) ;;
		-Si*) sub=(info) ;;
		-S*) sub=(install) ;;
		-R*) sub=(remove) ;;
		*) sub=("$1") ;;
		esac
		cmd=("$AUR_Helper" "${argument_flag[@]}" "${sub[@]}" "${@:2}")
		;;
	pacman) cmd=(sudo pacman "${argument_flag[@]}" "$@" --color always) ;;
	*) cmd=("$AUR_Helper" "${argument_flag[@]}" "$@" --color always) ;;
	esac
	"${cmd[@]}"
}

# --- SHARED HELPERS ---
# v1.6: dependency guard — clear message + clean exit code instead of a raw
# 'command not found' abort deep inside set -e.
_need() {
	if ! command -v "$1" &>/dev/null; then
		echo -e " ${BRED}Error: '$1' is not installed. ${2:-Install it and retry.}${RESET}"
		return 1
	fi
}

_query_orphans() {
	local output rc=0
	local -n result="$1"
	result=()
	if output="$(pacman -Qtdq 2>"$WORK_DIR/orphans.err")"; then
		[[ -z "$output" ]] || mapfile -t result <<< "$output"
		return 0
	else
		rc=$?
	fi
	if (( rc == 1 )) && [[ -z "$output" && ! -s "$WORK_DIR/orphans.err" ]]; then
		return 0
	fi
	cat "$WORK_DIR/orphans.err" >&2
	printf 'Orphan query failed (exit %s).\n' "$rc" >&2
	return "$rc"
}

_remove_db_lock() {
	local dbpath
	dbpath="$(pacman-conf DBPath)" || return
	if [[ -e "${dbpath%/}/db.lck" ]]; then
		printf 'Pacman database is locked: %s/db.lck. No lock was removed.\n' "${dbpath%/}" >&2
		return 1
	fi
}

_update_extra_package_managers() {
	if command -v snap &>/dev/null; then
		echo " updating snap packages ..."
		sudo snap refresh
		echo ""
	fi
	if command -v flatpak &>/dev/null; then
		echo " updating flatpak packages ..."
		flatpak update -y
		echo ""
	fi
}

# Bounded connectivity probe — hard 3s timeout, EAFP-justified: prevents pacman
# from serially retrying every broken mirror in the list (the actual expensive
# path) before the user learns the network itself is the problem.
_check_network_connectivity() {
	timeout 3 getent hosts archlinux.org &>/dev/null
}

# --- CORE UI HELPERS ---
4ndr0pac_tty_clean() {
	# v1.6: the old '$(tty)' test never matched /dev/pts/* pseudoterminals,
	# so the screen was never cleared on desktop terminals.
	if [[ -t 1 ]]; then
		clear 2>/dev/null || true
	fi
	return 0
}

func_diff() {
	if (( ${#argument_args[@]} != 2 )); then
		printf 'Usage: 4ndr0pac.sh diff <file1> <file2>\n' >&2
		return 2
	fi
	local cols
	cols="$(tput cols 2>/dev/null)" || cols=120
	diff --side-by-side --suppress-common-lines --ignore-all-space \
		--color=auto --width="$cols" -- "${argument_args[@]}"
}

# ==============================================================================
# FUNC_U — Update System
# ==============================================================================
func_u() {
	# Preserve the real failure; an update failure does not establish a mirror
	# problem and never justifies a blanket --overwrite retry.
	aur_exec -Syu
	_update_extra_package_managers
}

# ==============================================================================
# FUNC_M — Maintain System
# ==============================================================================
func_m() {

	_remove_db_lock

	_refresh_mirrors
	sudo pacman "${argument_flag[@]}" -Syu
	if command -v flatpak >/dev/null 2>&1; then
		sudo flatpak repair
		flatpak uninstall --unused
	fi
	_update_extra_package_managers

	echo " searching orphans ..."
	case "$AUR_Helper" in
	yay) yay -Yc ;;
	pamac) pamac remove -o ;;
	paru) paru -c ;;
	*)
		local orphans=()
		_query_orphans orphans

		if [[ ${#orphans[@]} -gt 0 ]]; then
			pacman -Qdt --color always
			echo -e " ${BRED}Do you want to remove these orphaned packages? [Y/n] ${RESET}"
			read -r -n 1 -e answer
			case "${answer:-y}" in
			y | Y | yes)
				sudo pacman -Rsn "${orphans[@]}" --color always
				;;
			*)
				echo -e " ${BOLD}Orphaned packages retained.${RESET}"
				;;
			esac
		fi
		;;
	esac
	echo ""

	echo " cleaning pacman package cache ..."
	if command -v paccache &>/dev/null; then
		sudo paccache --verbose --remove --uninstalled --keep 1
		echo ""
		sudo paccache --verbose --remove --keep 3
		echo ""
	else
		echo -e " ${BRED}'paccache' (pacman-contrib) is not installed — skipping cache cleanup.${RESET}"
		echo ""
	fi

	case "$AUR_Helper" in
	yay)
		echo " cleaning yay package cache '$HOME/.cache/yay/' ..."
		if command -v paccache &>/dev/null; then
			if ! paccache --verbose --remove --keep 2 --cachedir "$HOME/.cache/yay/"; then echo -e " ${BRED}yay cache cleanup failed; continuing.${RESET}"; fi
		fi
		echo ""
		;;
	pikaur)
		echo " cleaning pikaur package cache '$HOME/.cache/pikaur/pkg/' ..."
		if command -v paccache &>/dev/null; then
			if ! paccache --verbose --remove --keep 2 --cachedir "$HOME/.cache/pikaur/pkg/"; then echo -e " ${BRED}pikaur cache cleanup failed; continuing.${RESET}"; fi
		fi
		echo ""
		;;
	paru)
		echo " cleaning paru package cache '$HOME/.cache/paru/' ..."
		if command -v paccache &>/dev/null; then
			if ! paccache --verbose --remove --keep 2 --cachedir "$HOME/.cache/paru/"; then echo -e " ${BRED}paru cache cleanup failed; continuing.${RESET}"; fi
		fi
		echo ""
		;;
	pamac)
		echo " cleaning pamac package cache ..."
		if ! pamac clean --keep 2; then echo -e " ${BRED}pamac cache cleanup failed; continuing.${RESET}"; fi
		echo ""
		;;
	esac

	echo " sudo pacdiff ..."
	if [[ -n "${DIFFPROG:-}" ]]; then
		sudo pacdiff
	else
		sudo DIFFPROG="diff --side-by-side --suppress-common-lines --color=always --width=$(tput cols)" pacdiff
	fi
	echo ""

	echo " checking systemctl ..."
	if [[ "$(LC_ALL=C systemctl is-system-running 2>/dev/null)" != "running" ]]; then
		echo -e " ${BRED}The following systemd service(s) have failed:${RESET}"
		systemctl list-units --state=failed
	fi
	echo ""

	echo " checking symlink(s) ..."
	local broken_symlinks
	if ! broken_symlinks="$(sudo find /usr/bin /usr/lib /etc -xtype l)"; then
		echo -e " ${BRED}Failed to inspect broken symlinks.${RESET}"
		return 1
	fi
	if [[ -n "$broken_symlinks" ]]; then
		echo " broken symlink(s) found. Try fixing them manually:"
		printf '%s\n' "$broken_symlinks"
	else
		echo " no broken symlinks found in /usr/bin, /usr/lib, /etc."
	fi
	echo ""

	echo " checking consistency of local repository ..."
	local pacman_db_check
	if ! pacman_db_check="$(pacman -Dk 2>&1)"; then
		echo -e " ${BRED}The following inconsistencies have been found in your local packages:${RESET}"
		printf "%s\n" "$pacman_db_check"
	fi
	echo ""

	if [[ -n "$AUR_Helper" ]] && [[ "$AUR_Helper" != "pacman" ]]; then
		echo " checking AUR package(s) (which can take a while) ..."
		if curl --url 'https://aur.archlinux.org/packages.gz' --create-dirs \
			--output "$WORK_DIR/aur/packages.gz" &>/dev/null; then
			if ! gunzip -f "$WORK_DIR/aur/packages.gz"; then echo -e " ${BRED}AUR package index decompression failed; AUR orphan analysis skipped.${RESET}"; fi
		fi
		if [[ -f "$WORK_DIR/aur/packages" ]]; then
			local aur_orphans
			aur_orphans="$(comm -23 <(pacman -Qqm | sort) <(sort -u "$WORK_DIR/aur/packages") || true)"
			if [[ -n "$aur_orphans" ]]; then
				echo -e " ${BOLD}The following packages are neither in your repo nor the AUR:${RESET}"
				echo -e " ${BRED}It is recommended to remove these packages carefully:${RESET}"
				echo "$aur_orphans"
				echo ""
			fi
		fi
	fi
	echo ""

	echo " checking for package(s) moved to the AUR ..."
	local moved_pkgs
	moved_pkgs="$(comm -23 <(pacman -Qqm | sort) <(pacman -Qqem | sort) || true)"
	if [[ -n "$moved_pkgs" ]]; then
		echo -e " ${BOLD}The following packages were not explicitly installed and are not in your system repo:${RESET}"
		echo -e " ${BRED}If no important packages depend on them, consider removing them:${RESET}"
		echo "$moved_pkgs"
		echo ""
	fi
	echo ""

	if [[ "$(cat /proc/1/comm)" == "systemd" ]]; then
		echo " cleaning systemd log file(s) ..."
		sudo journalctl --vacuum-size=100M --vacuum-time=30days
	fi
	echo ""

	if command -v fwupdmgr &>/dev/null; then
		echo " checking for firmware update(s) ..."
		if ! fwupdmgr refresh --force; then
			echo -e " ${BRED}fwupd metadata refresh failed; continuing with the current firmware state.${RESET}"
		fi
		local fw_out
		if ! fw_out="$(LC_ALL=C fwupdmgr get-updates 2>&1)"; then
			echo -e " ${BRED}fwupd update check failed:${RESET}"
			echo "$fw_out"
			return 1
		fi
		if echo "$fw_out" | grep -qE 'No updatable devices|No updates available|updated successfully'; then
			:
		else
			echo -e " ${BRED}fwupd reports the following:${RESET}"
			echo "$fw_out"
			echo -e " ${BRED}Do you want to execute 'fwupdmgr update'? [y/N] ${RESET}"
			read -r -n 1 -e answer
			case "${answer:-n}" in
			y | Y | yes | Yes)
				sudo fwupdmgr update
				;;
			*)
				echo -e " ${BOLD}'fwupdmgr update' not executed.${RESET}"
				;;
			esac
		fi
		echo ""
	fi
}


# ==============================================================================
# FUNC_I — Install Packages (Native)
# ==============================================================================
func_i() {
	if (( ${#argument_args[@]} )); then
		sudo pacman "${argument_flag[@]}" -S -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	echo -e " ${CYAN}Fetching synchronization databases...${RESET}"
	local pkgs=()
	local inventory selection selection_rc
	inventory="$(pacman -Slq | sort -u)" || return
	if selection="$(printf '%s\n' "$inventory" | fzf \
		--multi \
		--reverse \
		--prompt="[Install Native] > " \
		--preview 'pacman -Si {} | grep -v "^$" || echo "Package not found or requires sync."' \
		--preview-window=right:60%:wrap \
		--bind 'ctrl-a:select-all,ctrl-d:deselect-all,ctrl-t:toggle-all')"; then
		[[ -n "$selection" ]] && mapfile -t pkgs <<< "$selection"
	else
		selection_rc=$?
		(( selection_rc == 1 || selection_rc == 130 )) && return 0
		return "$selection_rc"
	fi

	if [[ ${#pkgs[@]} -gt 0 ]]; then
		4ndr0pac_tty_clean
		echo -e " ${BOLD}Installing: ${pkgs[*]}${RESET}"
		sudo pacman "${argument_flag[@]}" -S -- "${pkgs[@]}"
	else
		echo -e " ${RED}No packages selected.${RESET}"
	fi
	echo ""
}

# ==============================================================================
# FUNC_A — Search & Install AUR
# ==============================================================================
func_a() {
	[[ "$AUR_Helper" != pacman ]] || { printf "No AUR helper installed.\n" >&2; return 1; }
	if (( ${#argument_args[@]} )); then
		aur_exec -S -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	echo -e " ${CYAN}Fetching AUR & Repository databases via ${AUR_Helper}...${RESET}"
	local pkgs=()
	local inventory selection selection_rc
	if [[ "$AUR_Helper" == pamac ]]; then
		printf 'Search AUR packages: '
		local query
		read -r query || return
		[[ -n "$query" ]] || return 0
		pamac search -a "$query"
		printf 'Package names to build (space separated; blank cancels): '
		read -r -a pkgs || return
		(( ${#pkgs[@]} )) || return 0
		pamac build -- "${pkgs[@]}"
		return
	fi
	inventory="$("${AUR_Helper}" -Slq | sort -u)" || return
	if selection="$(printf '%s\n' "$inventory" | fzf \
		--multi \
		--reverse \
		--prompt="[Install AUR/Native] > " \
		--preview "${AUR_Helper} -Si {} 2>/dev/null | grep -v '^$' || echo 'Fetching data...'" \
		--preview-window=right:60%:wrap \
		--bind 'ctrl-a:select-all,ctrl-d:deselect-all,ctrl-t:toggle-all')"; then
		[[ -n "$selection" ]] && mapfile -t pkgs <<< "$selection"
	else
		selection_rc=$?
		(( selection_rc == 1 || selection_rc == 130 )) && return 0
		return "$selection_rc"
	fi

	if [[ ${#pkgs[@]} -gt 0 ]]; then
		4ndr0pac_tty_clean
		echo -e " ${BOLD}Installing: ${pkgs[*]}${RESET}"
		aur_exec -S "${pkgs[@]}"
	else
		echo -e " ${RED}No packages selected.${RESET}"
	fi
	echo ""
}

# ==============================================================================
# FUNC_R — Remove Packages & Dependencies (with full recovery loop)
# ==============================================================================
func_r() {
	if (( ${#argument_args[@]} )); then
		sudo pacman "${argument_flag[@]}" -Rns -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	echo -e " ${CYAN}Loading installed packages...${RESET}"
	local pkgs=()
	local inventory selection selection_rc
	inventory="$(pacman -Qq)" || return
	if selection="$(printf '%s\n' "$inventory" | fzf \
		--multi \
		--reverse \
		--prompt="[Remove] > " \
		--preview 'pacman -Qi {}' \
		--preview-window=right:60%:wrap \
		--bind 'ctrl-a:select-all,ctrl-d:deselect-all,ctrl-t:toggle-all')"; then
		[[ -n "$selection" ]] && mapfile -t pkgs <<< "$selection"
	else
		selection_rc=$?
		(( selection_rc == 1 || selection_rc == 130 )) && return 0
		return "$selection_rc"
	fi

	if [[ ${#pkgs[@]} -eq 0 ]]; then
		echo -e " ${RED}No packages selected.${RESET}"
		echo ""
		return 0
	fi

	4ndr0pac_tty_clean
	echo -e " ${BRED}Removing: ${pkgs[*]}${RESET}"

	if ! sudo pacman -Rns "${pkgs[@]}" --color always; then
		echo ""
		echo -e " ${BOLD}Package removal has failed.${RESET}"
		echo -e " ${BOLD}Choose one of the following options:${RESET}"
		echo ""
		echo -e "${BOLD}    1     Try again (re-select from failed list).${RESET}"
		echo -e "${BOLD}          Read the error message(s) above and deselect dependencies.${RESET}"
		echo ""
		echo -e "${BOLD}${RED}    2     Force remove without checking dependencies (-Rdd).${RESET}"
		echo -e "${BOLD}${RED}          Attention: This can break dependencies.${RESET}"
		echo ""
		echo -e "${BOLD}${RED}    3     Cascade remove — also removes packages that depend on selected (-Rsnc).${RESET}"
		echo -e "${BOLD}${RED}          Attention: This is recursive and can remove many packages.${RESET}"
		echo ""
		echo -e "${BOLD}   ENTER  Exit without removing any packages.${RESET}"
		echo ""
		read -r -n 1 -e answer

		case "${answer:-q}" in
		1)
			local pkg_backup=("${pkgs[@]}")
			while [[ ${#pkg_backup[@]} -gt 0 ]]; do
				local retry_pkgs=()
				mapfile -t retry_pkgs < <(printf '%s\n' "${pkg_backup[@]}" | fzf \
					--multi \
					--reverse \
					--prompt="[Retry Remove] > " \
					--preview 'pacman -Qi {} 2>/dev/null || echo "Not installed."' \
					--preview-window=right:60%:wrap)

				if [[ ${#retry_pkgs[@]} -eq 0 ]]; then
					break
				fi

				if ! sudo pacman -Rns "${retry_pkgs[@]}" --color always; then
					echo ""
					echo -e " ${BRED}Package removal failed again. Press ENTER to retry or Ctrl+C to abort.${RESET}"
					read -r || true
					pkg_backup=("${retry_pkgs[@]}")
				else
					pkg_backup=()
				fi
			done
			;;
		2) sudo pacman -Rdd "${pkgs[@]}" --color always ;;
		3) sudo pacman -Rsnc "${pkgs[@]}" --color always ;;
		*) echo -e " ${BOLD}Removal of packages has been cancelled.${RESET}" ;;
		esac
	fi
	echo ""
}

# ==============================================================================
# FUNC_L — List Installed Packages & Versions
# ==============================================================================
func_l() {
	_need fzf "Install 'fzf' (community repo) for interactive package listing." || return 1
	echo -e " ${CYAN}Displaying installed packages... (ESC to exit)${RESET}"
	pacman -Q --color always | fzf \
		--ansi \
		--reverse \
		--prompt="[Installed Packages] > " \
		--preview 'pacman -Qi {1}' \
		--preview-window=right:60%:wrap
	echo ""
}

# ==============================================================================
# FUNC_T — Dependency Tree (packages required BY target)
# ==============================================================================
func_t() {
	if (( ${#argument_args[@]} )); then
		pactree -c -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	if ! command -v pactree &>/dev/null; then
		echo -e " ${BRED}Error: 'pactree' is not installed. Please install 'pacman-contrib'.${RESET}"
		return 1
	fi
	local target
	target=$(pacman -Qq | fzf --reverse --prompt="[Dependencies OF] > " --preview 'pacman -Qi {}')
	if [[ -n "$target" ]]; then
		4ndr0pac_tty_clean
		echo -e " ${CYAN}Dependencies required by ${BOLD}$target${RESET}:"
		pactree -c "$target" | less -R
	fi
	echo ""
}

# ==============================================================================
# FUNC_V — Reverse Dependency Tree (packages that depend ON target)
# ==============================================================================
func_v() {
	if (( ${#argument_args[@]} )); then
		pactree -cr -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	if ! command -v pactree &>/dev/null; then
		echo -e " ${BRED}Error: 'pactree' is not installed. Please install 'pacman-contrib'.${RESET}"
		return 1
	fi
	local target
	target=$(pacman -Qq | fzf --reverse --prompt="[Packages depending ON] > " --preview 'pacman -Qi {}')
	if [[ -n "$target" ]]; then
		4ndr0pac_tty_clean
		echo -e " ${CYAN}Packages that require ${BOLD}$target${RESET}:"
		pactree -cr "$target" | less -R
	fi
	echo ""
}

# ==============================================================================
# FUNC_B — Roll Back System
# ==============================================================================
func_b() {
	_need fzf "Install 'fzf' (community repo) for the rollback transaction picker." || return 1
	local cache logpath cachePACAUR=""
	local line temp1 temp2 temp3
	local pacui_cache_packages pacui_cache_install pacui_aur_install=""
	local pacui_cache_downgrade pacui_cache_downgrade_counted pacui_tmp_downgrade
	local pacui_install pacui_downgrade
	local pacui_cache_upgrade pacui_cache_upgrade_counted pacui_tmp_upgrade
	local pacui_upgrade

	if ! cache="$(awk -F '=' '/CacheDir/ {gsub(" ","",$2); print $2}' /etc/pacman.conf)"; then
		echo -e " ${BRED}Failed to read CacheDir from /etc/pacman.conf.${RESET}"
		return 1
	fi
	cache="${cache:-/var/cache/pacman/pkg/}"
	if ! logpath="$(awk -F '=' '/^LogFile/ {gsub(" ","",$2); print $2}' /etc/pacman.conf)"; then
		echo -e " ${BRED}Failed to read LogFile from /etc/pacman.conf.${RESET}"
		return 1
	fi
	logpath="${logpath:-/var/log/pacman.log}"

	if [[ "$AUR_Helper" == "pacaur" ]]; then
		cachePACAUR="${AURDEST:-$HOME/.cache/pacaur/}"
	fi

	4ndr0pac_tty_clean

	local selection_rc=0
	if pacui_cache_packages="$(tail -8000 "$logpath" |
		grep "] installed\\|removed\\|upgraded\\|downgraded" |
		awk -F '[\\\\[\\\\]]' '{ print $2 " " $5 }' |
		awk '{ $1=$1 ":"; $2="  " $2; $3="\\t\\033[1m" $3 " \\033[0m"; print }' |
		fzf -i --multi --exact --no-sort --select-1 --ansi \
			--query="$argument_input" --cycle --tac --layout=reverse \
			--bind='pgdn:half-page-down,pgup:half-page-up' \
			--margin=1 --info=inline-right --no-separator \
			--header="Press TAB key to (un)select. ENTER to roll back. ESC to quit." \
			--prompt='Enter string to filter displayed list of recent Pacman changes > ' |
		sed 's/ ([^)]*)//g' |
		awk '{ print $(NF-1) " " $NF }')"; then
		selection_rc=0
	else
		selection_rc=$?
	fi
	if (( selection_rc != 0 )); then
		if (( selection_rc == 130 )); then
			return 0
		fi
		echo -e " ${BRED}Failed to build the rollback package selection.${RESET}"
		return "$selection_rc"
	fi

	4ndr0pac_tty_clean
	[[ -z "$pacui_cache_packages" ]] && return 0

	local pkgR_arr=()
	mapfile -t pkgR_arr < <(echo "${pacui_cache_packages}" | awk '/installed/ {print $2}' | sort -u)
	if [[ ${#pkgR_arr[@]} -gt 0 ]]; then
		sudo pacman "${argument_flag[@]}" -R "${pkgR_arr[@]}" --color always
	fi

	pacui_cache_install="$(echo "${pacui_cache_packages}" | awk '/removed/ {print $2}' || true)"
	if [[ -n "$pacui_cache_install" ]]; then
		if [[ "$AUR_Helper" == "pacaur" ]]; then
			pacui_aur_install="$(
				while IFS='' read -r line || [[ -n "$line" ]]; do
					find "$cachePACAUR" -maxdepth 2 -mindepth 2 -type f -printf "%T+\t%p\n" |
						grep -E '\.pkg\.tar\.(zst|xz|gz|bz2)$' | sort -rn | awk '{print $2}' |
						grep "${line}-" | sed -n '1p'
				done < <(echo "${pacui_cache_install}")
			)"
		fi

		pacui_install="$(
			while IFS='' read -r line || [[ -n "$line" ]]; do
				find "$cache" -name "${line}-[0-9a-z.-_]*.pkg.tar.*" | sort -r | sed -n '1p'
			done < <(echo "${pacui_cache_install}")
		)"

		local pkgI_arr=()
		if [[ -n "$pacui_aur_install" ]]; then
			mapfile -t pkgI_arr < <(printf "%s\n%s" "${pacui_install}" "${pacui_aur_install}" | sort -u | grep -v '^$')
		else
			mapfile -t pkgI_arr < <(echo "${pacui_install}" | sort -u | grep -v '^$')
		fi

		if [[ ${#pkgI_arr[@]} -gt 0 ]]; then
			sudo pacman "${argument_flag[@]}" -U "${pkgI_arr[@]}" --color always
		fi
	fi

	pacui_cache_downgrade="$(echo "${pacui_cache_packages}" | awk '/upgraded/ {print $2}' || true)"
	if [[ -n "$pacui_cache_downgrade" ]]; then
		pacui_tmp_downgrade="$(mktemp "$WORK_DIR/downgrade.XXXXXXXX")"
		trap 'rm -f "${pacui_tmp_downgrade}"' RETURN

		pacui_cache_downgrade_counted="$(echo "${pacui_cache_downgrade}" | sort | uniq -c)"

		pacui_downgrade="$(
			while read -r line && [[ -n "$line" ]]; do
				temp1="$(echo "$line" | awk '{print $1}')"
				temp2="$(echo "$line" | awk '{print $2}')"
				if [[ -n "$temp2" ]]; then
					find "$cache" -name "${temp2}-[0-9a-z.-_]*.pkg.tar.*" | sort -r >"${pacui_tmp_downgrade}"
					if [[ "$AUR_Helper" == "pacaur" ]]; then
						find "$cachePACAUR" -maxdepth 2 -mindepth 2 -type f -printf "%T+\t%p\n" |
							grep -E '\.pkg\.tar\.(zst|xz|gz|bz2)$' | sort -rn | awk '{print $2}' |
							grep "${temp2}-" >>"${pacui_tmp_downgrade}" || true
					fi
					temp3="$((temp1 + 1))p"
					grep "$(pacman -Q "$temp2" | awk '{print $2}')" -A 100 "${pacui_tmp_downgrade}" |
						sed -n "${temp3}" || true
				fi
			done < <(echo "${pacui_cache_downgrade_counted}")
		)"

		rm -f "${pacui_tmp_downgrade}"
		trap - RETURN

		local pkgD_arr=()
		mapfile -t pkgD_arr < <(echo "${pacui_downgrade}" | sort -u | grep -v '^$')
		if [[ ${#pkgD_arr[@]} -gt 0 ]]; then
			sudo pacman "${argument_flag[@]}" -U "${pkgD_arr[@]}" --color always
		fi
	fi

	pacui_cache_upgrade="$(echo "${pacui_cache_packages}" | awk '/downgraded/ {print $2}' || true)"
	if [[ -n "$pacui_cache_upgrade" ]]; then
		pacui_tmp_upgrade="$(mktemp "$WORK_DIR/upgrade.XXXXXXXX")"
		trap 'rm -f "${pacui_tmp_upgrade}"' RETURN

		pacui_cache_upgrade_counted="$(echo "${pacui_cache_upgrade}" | sort | uniq -c)"

		pacui_upgrade="$(
			while read -r line && [[ -n "$line" ]]; do
				temp1="$(echo "$line" | awk '{print $1}')"
				temp2="$(echo "$line" | awk '{print $2}')"
				if [[ -n "$temp2" ]]; then
					find "$cache" -name "${temp2}-[0-9a-z.-_]*.pkg.tar.*" | sort -r >"${pacui_tmp_upgrade}"
					if [[ "$AUR_Helper" == "pacaur" ]]; then
						find "$cachePACAUR" -maxdepth 2 -mindepth 2 -type f -printf "%T+\t%p\n" |
							grep -E '\.pkg\.tar\.(zst|xz|gz|bz2)$' | sort -rn | awk '{print $2}' |
							grep "${temp2}-" >>"${pacui_tmp_upgrade}" || true
					fi
					temp3="$((temp1 + 1))p"
					grep "$(pacman -Q "$temp2" | awk '{print $2}')" -B 100 "${pacui_tmp_upgrade}" |
						tac | sed -n "${temp3}" || true
				fi
			done < <(echo "${pacui_cache_upgrade_counted}")
		)"

		rm -f "${pacui_tmp_upgrade}"
		trap - RETURN

		local pkgU_arr=()
		mapfile -t pkgU_arr < <(echo "${pacui_upgrade}" | sort -u | grep -v '^$')
		if [[ ${#pkgU_arr[@]} -gt 0 ]]; then
			sudo pacman "${argument_flag[@]}" -U "${pkgU_arr[@]}" --color always
		fi
	fi
}

# ==============================================================================
# FUNC_FIX — Fix Pacman Errors
# ==============================================================================
_repair_keyring() {
	local installed pkg
	local anchor_dir="${1:-/usr/share/pacman/keyrings}"
	local keyrings=()
	installed="$(pacman -Qq)" || return
	while IFS= read -r pkg; do
		case "$pkg" in
			*-keyring)
				[[ -f "$anchor_dir/${pkg%-keyring}.gpg" ]] && keyrings+=("$pkg")
				;;
		esac
	done <<< "$installed"
	if (( ${#keyrings[@]} == 0 )); then
		printf 'No installed pacman trust anchors found; use verified distribution recovery media.\n' >&2
		return 1
	fi
	printf 'Repopulating installed trust anchors; signature verification stays enabled.\n'
	sudo pacman-key --init
	sudo pacman-key --populate "${keyrings[@]%-keyring}"
	sudo pacman "${argument_flag[@]}" -Syu "${keyrings[@]}"
	sudo pacman -Fy
}

_refresh_mirrors() {
	# Arch Linux ARM uses a different mirror layout. Keep its configured list.
	local machine
	machine="$(uname -m)" || return
	if [[ "$machine" != x86_64 ]]; then
		printf 'Keeping configured %s mirrors.\n' "$machine"
		return 0
	fi
	if command -v pacman-mirrors >/dev/null 2>&1; then
		sudo pacman-mirrors -f 0
	elif command -v reflector >/dev/null 2>&1; then
		# Stage output before replacing a working list.
		reflector --protocol https --age 6 --sort rate --connection-timeout 2 \
			--save "$WORK_DIR/mirrorlist"
		grep -q '^Server' "$WORK_DIR/mirrorlist"
		sudo cp -a -- /etc/pacman.d/mirrorlist "/etc/pacman.d/mirrorlist.4ndr0pac.$(date +%s).$$"
		sudo install -m 644 -- "$WORK_DIR/mirrorlist" /etc/pacman.d/mirrorlist
	else
		printf 'Keeping configured mirrors (no distribution mirror tool installed).\n'
	fi
}

func_fix() {
	_remove_db_lock
	printf 'Retrying a complete signed system upgrade with the configured mirrors.\n'
	local rc
	if sudo pacman "${argument_flag[@]}" -Syu; then
		sudo pacman -Fy
		return
	else
		rc=$?
	fi
	printf 'Upgrade failed (exit %s). Was this a keyring/signature error? [y/N] ' "$rc"
	local answer
	read -r answer || return "$rc"
	case "${answer,,}" in
		y|yes) _repair_keyring ;;
		*) return "$rc" ;;
	esac
}

# ==============================================================================
# FUNC_D — Rollback / Downgrade Package
# ==============================================================================
func_d() {
	if (( ${#argument_args[@]} )); then
		sudo downgrade -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	if ! command -v downgrade &>/dev/null; then
		echo -e " ${BRED}Error: 'downgrade' is not installed. Please install it from the AUR.${RESET}"
		echo -e " ${BOLD}Alternatively, use Roll Back System (option B) for cache-based downgrades.${RESET}"
		return 1
	fi
	local target
	target=$(pacman -Qq | fzf --reverse --prompt="[Downgrade Package] > " --preview 'pacman -Qi {}')
	if [[ -n "$target" ]]; then
		4ndr0pac_tty_clean
		echo -e " ${CYAN}Fetching downgrade history for ${BOLD}$target${RESET}..."
		sudo downgrade "$target"
	fi
	echo ""
}

# ==============================================================================
# FUNC_E — Edit System Configurations
# ==============================================================================
func_e() {
	_need fzf "Install 'fzf' (community repo) for the configuration picker." || return 1
	local editor="${EDITOR:-vim}"
	local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
	local configs=()

	[[ -f "$config_home/hypr/hyprland.lua" ]] && configs+=("Hyprland Lua             | $config_home/hypr/hyprland.lua")
	[[ -f "$config_home/hypr/hyprland.conf" ]] && configs+=("Hyprland Config          | $config_home/hypr/hyprland.conf")
	[[ -f "$config_home/hypr/hypridle.conf" ]] && configs+=("Hyprland Idle            | $config_home/hypr/hypridle.conf")
	[[ -f "$config_home/hypr/hyprlock.conf" ]] && configs+=("Hyprland Lock            | $config_home/hypr/hyprlock.conf")
	[[ -f "$config_home/hypr/hyprpaper.conf" ]] && configs+=("Hyprland Paper           | $config_home/hypr/hyprpaper.conf")
	[[ -f "$config_home/waybar/config" ]] && configs+=("Waybar Config            | $config_home/waybar/config")
	[[ -f "$config_home/waybar/style.css" ]] && configs+=("Waybar Styles            | $config_home/waybar/style.css")
	[[ -f "$config_home/wofi/config" ]] && configs+=("Wofi Config              | $config_home/wofi/config")
	[[ -f "$config_home/wofi/style.css" ]] && configs+=("Wofi Styles              | $config_home/wofi/style.css")
	[[ -f "$config_home/mako/config" ]] && configs+=("Mako Notifications       | $config_home/mako/config")
	[[ -f "$config_home/dunst/dunstrc" ]] && configs+=("Dunst Notifications      | $config_home/dunst/dunstrc")
	[[ -f "$config_home/weston.ini" ]] && configs+=("Weston Compositor        | $config_home/weston.ini")
	[[ -f "$config_home/kitty/kitty.conf" ]] && configs+=("Kitty Config             | $config_home/kitty/kitty.conf")
	[[ -f "$config_home/alacritty/alacritty.toml" ]] && configs+=("Alacritty Config         | $config_home/alacritty/alacritty.toml")
	[[ -f "$config_home/foot/foot.ini" ]] && configs+=("Foot Terminal            | $config_home/foot/foot.ini")
	[[ -f "$config_home/nvim/init.vim" ]] && configs+=("Neovim Init (vim)        | $config_home/nvim/init.vim")
	[[ -f "$config_home/nvim/init.lua" ]] && configs+=("Neovim Init (lua)        | $config_home/nvim/init.lua")
	[[ -f "$HOME/.zshrc" ]] && configs+=("Zsh Profile              | $HOME/.zshrc")
	[[ -f "$HOME/.bashrc" ]] && configs+=("Bash Profile             | $HOME/.bashrc")
	[[ -f "$config_home/fish/config.fish" ]] && configs+=("Fish Shell               | $config_home/fish/config.fish")
	[[ -f "$HOME/.xinitrc" ]] && configs+=("X Server Startup         | $HOME/.xinitrc")
	[[ -f "$HOME/.Xresources" ]] && configs+=("X Client Applications    | $HOME/.Xresources")
	[[ -f /etc/pacman.conf ]] && configs+=("Pacman Config            | /etc/pacman.conf")
	[[ -f /etc/makepkg.conf ]] && configs+=("Makepkg Config           | /etc/makepkg.conf")
	[[ -f /etc/pacman.d/mirrorlist ]] && configs+=("Pacman Mirrorlist        | /etc/pacman.d/mirrorlist")
	[[ -f /etc/pacman-mirrors.conf ]] && configs+=("Pacman-Mirrors Config    | /etc/pacman-mirrors.conf")
	[[ -f /etc/xdg/reflector/reflector.conf ]] && configs+=("Reflector Config         | /etc/xdg/reflector/reflector.conf")
	[[ -f /etc/pamac.conf ]] && configs+=("Pamac Config             | /etc/pamac.conf")
	[[ -f /etc/pakku.conf ]] && configs+=("Pakku Config             | /etc/pakku.conf")
	[[ -f "$config_home/yay/config.json" ]] && configs+=("Yay Config               | $config_home/yay/config.json")
	[[ -f "$config_home/paru/paru.conf" ]] && configs+=("Paru Config (user)       | $config_home/paru/paru.conf")
	[[ -f "${XDG_CONFIG_HOME:-$HOME/.config}/paru/paru.conf" ]] && configs+=("Paru Config (XDG)        | ${XDG_CONFIG_HOME:-$HOME/.config}/paru/paru.conf")
	[[ -f "$config_home/pikaur.conf" ]] && configs+=("Pikaur Config            | $config_home/pikaur.conf")
	[[ -f "$config_home/trizen/trizen.conf" ]] && configs+=("Trizen Config            | $config_home/trizen/trizen.conf")
	[[ -f "${XDG_CONFIG_DIRS:-/etc/xdg}/pacaur/config" ]] && configs+=("Pacaur Config            | ${XDG_CONFIG_DIRS:-/etc/xdg}/pacaur/config")
	[[ -f "$config_home/aurman/aurman_config" ]] && configs+=("Aurman Config (user)     | $config_home/aurman/aurman_config")
	[[ -f "${XDG_CONFIG_HOME:-$HOME/.config}/aurman/aurman_config" ]] && configs+=("Aurman Config (XDG)      | ${XDG_CONFIG_HOME:-$HOME/.config}/aurman/aurman_config")
	[[ -f /etc/environment ]] && configs+=("System Environment       | /etc/environment")
	[[ -f /etc/locale.conf ]] && configs+=("Locale Config            | /etc/locale.conf")
	[[ -f /etc/vconsole.conf ]] && configs+=("Virtual Console          | /etc/vconsole.conf")
	[[ -f /etc/hostname ]] && configs+=("Hostname                 | /etc/hostname")
	[[ -f /etc/hosts ]] && configs+=("Local DNS (hosts)        | /etc/hosts")
	[[ -f /etc/resolv.conf ]] && configs+=("DNS Servers              | /etc/resolv.conf")
	[[ -f /etc/fstab ]] && configs+=("Fstab (mount table)      | /etc/fstab")
	[[ -f /etc/crypttab ]] && configs+=("Crypttab (encrypted fs)  | /etc/crypttab")
	[[ -f /etc/sudoers ]] && configs+=("Sudoers                  | /etc/sudoers")
	[[ -f /etc/tlp ]] && configs+=("TLP Power Management     | /etc/tlp")
	[[ -f /etc/default/cpupower ]] && configs+=("CPU Power Management     | /etc/default/cpupower")
	[[ -f /etc/profile.d/freetype2.sh ]] && configs+=("FreeType2 / Infinality   | /etc/profile.d/freetype2.sh")
	[[ -f /etc/pulse/daemon.conf ]] && configs+=("PulseAudio Daemon        | /etc/pulse/daemon.conf")
	[[ -f /etc/pulse/default.pa ]] && configs+=("PulseAudio Modules       | /etc/pulse/default.pa")
	[[ -f /etc/asound.conf ]] && configs+=("ALSA Config              | /etc/asound.conf")
	[[ -f "$HOME/.gnupg/gpg.conf" ]] && configs+=("GnuPG User Settings      | $HOME/.gnupg/gpg.conf")
	[[ -f /etc/sddm.conf ]] && configs+=("SDDM Display Manager     | /etc/sddm.conf")
	[[ -f /etc/lightdm.conf ]] && configs+=("LightDM Display Manager  | /etc/lightdm.conf")
	[[ -f /etc/gdm/custom.conf ]] && configs+=("GDM Display Manager      | /etc/gdm/custom.conf")
	[[ -f /etc/lxdm/lxdm.conf ]] && configs+=("LXDM Display Manager     | /etc/lxdm/lxdm.conf")
	[[ -f /etc/mdm/mdm.conf ]] && configs+=("MDM Display Manager      | /etc/mdm/mdm.conf")
	[[ -f /etc/slim.conf ]] && configs+=("SLiM Display Manager     | /etc/slim.conf")
	[[ -f /etc/entrance/entrance.conf ]] && configs+=("Entrance Display Manager | /etc/entrance/entrance.conf")
	[[ -f /etc/conf.d/xdm ]] && configs+=("XDM Display Manager      | /etc/conf.d/xdm")
	[[ -d /usr/lib/NetworkManager/conf.d ]] && configs+=("NetworkManager Conf.d    | /usr/lib/NetworkManager/conf.d/")
	[[ -f /etc/updatedb.conf ]] && configs+=("Locate Database          | /etc/updatedb.conf")
	[[ -f /etc/systemd/swap.conf ]] && configs+=("Systemd Swap             | /etc/systemd/swap.conf")
	[[ -f /etc/systemd/homed.conf ]] && configs+=("Systemd Homed            | /etc/systemd/homed.conf")
	[[ -f /etc/systemd/logind.conf ]] && configs+=("Systemd Logind           | /etc/systemd/logind.conf")
	[[ -f /etc/systemd/journald.conf ]] && configs+=("Systemd Journald         | /etc/systemd/journald.conf")
	[[ -f /etc/systemd/coredump.conf ]] && configs+=("Systemd Coredump         | /etc/systemd/coredump.conf")
	[[ -f /etc/systemd/networkd.conf ]] && configs+=("Systemd Networkd         | /etc/systemd/networkd.conf")
	[[ -f /etc/systemd/oomd.conf ]] && configs+=("Systemd OOM              | /etc/systemd/oomd.conf")
	[[ -f /etc/systemd/resolved.conf ]] && configs+=("Systemd Resolved         | /etc/systemd/resolved.conf")
	[[ -f /etc/systemd/sleep.conf ]] && configs+=("Systemd Sleep            | /etc/systemd/sleep.conf")
	[[ -f /etc/systemd/system.conf ]] && configs+=("Systemd System           | /etc/systemd/system.conf")
	[[ -f /etc/systemd/timesyncd.conf ]] && configs+=("Systemd Timesyncd        | /etc/systemd/timesyncd.conf")
	[[ -f /etc/systemd/user.conf ]] && configs+=("Systemd User Units       | /etc/systemd/user.conf")
	[[ -d /etc/systemd/user ]] && configs+=("Systemd User Units Dir   | /etc/systemd/user/")
	[[ -d /usr/lib/systemd/system ]] && configs+=("Systemd System Units Dir | /usr/lib/systemd/system/")
	[[ -d /usr/lib/systemd/network ]] && configs+=("Systemd Network Units    | /usr/lib/systemd/network/")
	[[ -d /etc/udev/rules.d ]] && configs+=("Udev Rules               | /etc/udev/rules.d/")
	[[ -d /usr/lib/sysctl.d ]] && configs+=("Sysctl Parameters        | /usr/lib/sysctl.d/")
	[[ -d /etc/modules-load.d ]] && configs+=("Kernel Module Loading    | /etc/modules-load.d/")
	[[ -f /etc/mkinitcpio.conf ]] && configs+=("Mkinitcpio (initramfs)   | /etc/mkinitcpio.conf")
	[[ -f /etc/default/grub ]] && configs+=("GRUB Boot Loader         | /etc/default/grub")
	[[ -f /boot/grub/custom.cfg ]] && configs+=("GRUB Custom Entries      | /boot/grub/custom.cfg")
	[[ -f /boot/loader/loader.conf ]] && configs+=("Systemd-Boot Loader      | /boot/loader/loader.conf")
	[[ -f /etc/sdboot-manage.conf ]] && configs+=("Systemd-Boot Manager     | /etc/sdboot-manage.conf")
	[[ -d /boot/loader/entries ]] && configs+=("Systemd-Boot Entries     | /boot/loader/entries/")
	[[ -f /boot/refind_linux.conf ]] && configs+=("rEFInd Boot Loader       | /boot/refind_linux.conf")
	[[ -f /boot/EFI/refind/refind.conf ]] && configs+=("rEFInd EFI Config        | /boot/EFI/refind/refind.conf")
	[[ -f /boot/EFI/CLOVER/config.plist ]] && configs+=("Clover Boot Loader       | /boot/EFI/CLOVER/config.plist")
	[[ -f /boot/syslinux/syslinux.cfg ]] && configs+=("Syslinux Boot Loader     | /boot/syslinux/syslinux.cfg")
	[[ -d /etc/X11/xorg.conf.d ]] && configs+=("Xorg Config Dir          | /etc/X11/xorg.conf.d/")

	if [[ ${#configs[@]} -eq 0 ]]; then
		echo -e " ${RED}No configuration files found on this system.${RESET}"
		return 0
	fi

	local selection target_path
	selection=$(printf "%s\n" "${configs[@]}" | fzf \
		--reverse \
		--delimiter="|" \
		--with-nth=1 \
		--prompt="[Edit Config] > " \
		--preview 'bat --color=always {2} 2>/dev/null || cat {2} 2>/dev/null || ls {2} 2>/dev/null || echo "File/directory not found."')

	[[ -z "$selection" ]] && return 0
	target_path="${selection#*| }"

	if [[ "$target_path" == */ ]]; then
		local selected_file
		selected_file=$(find "$target_path" -maxdepth 1 -xtype f | sort | fzf \
			--reverse \
			--prompt="[Select File in $(basename "$target_path")] > " \
			--preview 'bat --color=always {} 2>/dev/null || cat {} 2>/dev/null || echo "Read permission denied."')
		[[ -z "$selected_file" ]] && return 0
		target_path="$selected_file"
	fi

	if [[ ! -f "$target_path" && "$target_path" == "$HOME"* ]]; then
		mkdir -p "$(dirname "$target_path")"
		touch "$target_path"
	fi

	if [[ "$target_path" == "/etc/sudoers" ]]; then
		sudo SUDO_EDITOR="${SUDO_EDITOR:-$editor}" visudo
	elif [[ -w "$target_path" ]]; then
		"$editor" "$target_path"
	else
		echo -e " ${CYAN}Root privileges required to edit $target_path${RESET}"
		sudo "$editor" "$target_path"
	fi

	case "$target_path" in
	/etc/default/grub | /boot/grub/custom.cfg)
		echo -e " ${CYAN}Regenerating GRUB config...${RESET}"
		sudo grub-mkconfig -o /boot/grub/grub.cfg
		;;
	/etc/mkinitcpio.conf)
		echo -e " ${BRED}Do you want to regenerate the initramfs and update grub.cfg? [y/N]${RESET}"
		read -r -n 1 -e answer
		case "${answer:-n}" in
		y | Y | yes | YES | Yes)
			sudo mkinitcpio -P && sudo grub-mkconfig -o /boot/grub/grub.cfg
			;;
		*)
			echo -e " ${BOLD}Changes in /etc/mkinitcpio.conf require manual initramfs regeneration.${RESET}"
			;;
		esac
		;;
	/etc/pacman.conf | /etc/pacman.d/mirrorlist)
		sudo pacman "${argument_flag[@]}" -Syyu
		;;
	/etc/pacman-mirrors.conf)
		sudo pacman-mirrors -f 0 && sudo pacman "${argument_flag[@]}" -Syyu
		;;
	/etc/pamac.conf)
		if ! pamac "${argument_flag[@]}" update --force-refresh; then echo -e " ${BRED}Pamac refresh failed after editing /etc/pamac.conf.${RESET}"; fi
		;;
	/etc/fstab | /etc/crypttab)
		if ! sudo mount -a; then echo -e " ${BRED}mount -a reported an error after editing the mount configuration.${RESET}"; fi
		;;
	/boot/loader/*)
		if ! sudo bootctl list; then echo -e " ${BRED}bootctl could not read the current boot entries.${RESET}"; fi
		;;
	esac

	if [[ "$target_path" == *"/waybar/"* ]]; then
		if ! killall -SIGUSR2 waybar 2>/dev/null; then echo -e " ${BRED}Waybar reload failed or Waybar is not running.${RESET}"; fi
	fi
	if [[ "$target_path" == *"/mako/"* ]]; then
		if ! makoctl reload 2>/dev/null; then echo -e " ${BRED}Mako reload failed or mako is not running.${RESET}"; fi
	fi
}

# ==============================================================================
# FUNC_INFO — Detailed Package Information
# ==============================================================================
func_info() {
	if (( ${#argument_args[@]} )); then
		pacman -Si -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	local target
	target=$(pacman -Slq | sort -u | fzf --reverse --prompt="[Package Info] > " --preview 'pacman -Si {1}')
	if [[ -n "$target" ]]; then
		4ndr0pac_tty_clean
		if pacman -Qq "$target" &>/dev/null; then
			pacman -Qi "$target" | less
		else
			pacman -Si "$target" | less
		fi
	fi
}

# ==============================================================================
# FUNC_F — Search Files in Packages
# ==============================================================================
func_f() {
	if (( ${#argument_args[@]} )); then
		pacman -F -- "${argument_args[@]}"
		return
	fi
	echo -n -e " ${CYAN}Enter filename/path to search (e.g., 'libutil.so'): ${RESET}"
	read -r search_term
	if [[ -n "$search_term" ]]; then
		4ndr0pac_tty_clean
		pacman -F -- "$search_term"
		echo ""
		echo -e " ${BOLD}Press ENTER to return...${RESET}"
		read -r || true
	fi
}

# ==============================================================================
# FUNC_FO — List Files Owned by Package
# ==============================================================================
func_fo() {
	if (( ${#argument_args[@]} )); then
		pacman -Ql -- "${argument_args[@]}"
		return
	fi
	_need fzf "Install 'fzf' (community repo) for interactive package selection." || return 1
	local target
	target=$(pacman -Qq | fzf --reverse --prompt="[List Files In] > " --preview 'pacman -Qi {1}')
	if [[ -n "$target" ]]; then
		4ndr0pac_tty_clean
		pacman -Ql "$target" | less
	fi
}

# ==============================================================================
# FUNC_LS — List Packages by Size
# ==============================================================================
func_ls() {
	_need fzf "Install 'fzf' (community repo) for interactive package listing." || return 1
	if ! command -v expac &>/dev/null; then
		echo -e " ${BRED}Error: 'expac' is not installed. Please install 'expac'.${RESET}"
		return 1
	fi
	4ndr0pac_tty_clean
	expac -H M -Q '%12m - \e[1m%n\e[0m' | sort -n -r | fzf \
		-i --multi --exact --no-sort --ansi --layout=reverse \
		--bind='pgdn:half-page-down,pgup:half-page-up' \
		--margin=1 --info=inline-right --no-separator \
		--preview-window='right,60%,wrap' \
		--header="Navigate with PageUp/PageDown. ESC to quit." \
		--prompt='Enter string to filter list > ' \
		--preview 'pacman -Qi {4} --color always'
}

# ==============================================================================
# FUNC_UA — Force Update AUR
# ==============================================================================
func_ua() {
	if [[ "$AUR_Helper" == "pacman" ]]; then
		echo -e " ${BRED}No AUR helper has been found. Please install yay, paru, or another AUR helper.${RESET}"
		return 1
	fi
	case "$AUR_Helper" in
	yay) yay "${argument_flag[@]}" -Syu --devel --needed ;;
	pikaur) pikaur "${argument_flag[@]}" -Syu --devel --needed ;;
	aurman) aurman "${argument_flag[@]}" -Syu --devel --needed ;;
	pakku) pakku "${argument_flag[@]}" -Syu --needed ;;
	trizen) trizen "${argument_flag[@]}" -Syu --devel --needed ;;
	paru) paru "${argument_flag[@]}" -Syu --devel --needed --color always ;;
	pacaur) pacaur "${argument_flag[@]}" -Syua --devel --needed --color always ;;
	pamac) pamac "${argument_flag[@]}" update -a --devel ;;
	*)
		echo -e " ${BRED}AUR helper '$AUR_Helper' does not support --devel. Falling back to standard update.${RESET}"
		aur_exec -Syu
		;;
	esac
}

# ==============================================================================
# FUNC_LA — List Installed from AUR
# ==============================================================================
func_la() {
	_need fzf "Install 'fzf' (community repo) for interactive package listing." || return 1
	4ndr0pac_tty_clean
	echo -e " ${CYAN}Listing packages installed from AUR or manually...${RESET}"
	pacman -Qqm | fzf \
		-i --multi --exact --no-sort --layout=reverse \
		--bind='pgdn:half-page-down,pgup:half-page-up' \
		--margin=1 --info=inline-right --no-separator \
		--preview-window='right,60%,wrap' \
		--header="List of manually installed packages. ESC to quit." \
		--prompt='Enter string to filter list > ' \
		--preview 'pacman -Qi {} --color always'
}

# ==============================================================================
# FUNC_CACHYOS — CachyOS Repository & Kernel Manager
# ==============================================================================
func_cachyos() {
	[[ "$(uname -m)" == x86_64 ]] || { printf "This repository workflow supports x86_64 only.\n" >&2; return 2; }
	_cachyos_check_repo() {
		if sudo grep -qE '\[(cachyos|cachyos-v3|cachyos-core-v3|cachyos-extra-v3|cachyos-testing-v3|cachyos-v4|cachyos-core-v4|cachyos-extra-v4|cachyos-znver4|cachyos-core-znver4|cachyos-extra-znver4)\]' /etc/pacman.conf; then isInstalled=0; else isInstalled=$?; fi
		if sudo grep -E '(cachyos|cachyos-v3|cachyos-core-v3|cachyos-extra-v3|cachyos-testing-v3|cachyos-v4|cachyos-core-v4|cachyos-extra-v4|cachyos-znver4|cachyos-core-znver4|cachyos-extra-znver4)' /etc/pacman.conf | grep -v '#\[' | grep -q '\['; then isCommented=0; else isCommented=$?; fi
	}

	_cachyos_run_script() {
		local action="${1:---add}"
		local tmpdir
		tmpdir="$(mktemp -d "$WORK_DIR/cachyos.XXXXXXXX")"
		trap 'sudo rm -rf "${tmpdir}"' RETURN
		echo -e " ${CYAN}Downloading CachyOS repo installer...${RESET}"
		if ! curl --fail --location https://mirror.cachyos.org/cachyos-repo.tar.xz -o "${tmpdir}/cachyos-repo.tar.xz"; then
			echo -e " ${BRED}Download failed. Check your internet connection.${RESET}"
			return 1
		fi
		echo -e " ${CYAN}Extracting...${RESET}"
		tar -xf "${tmpdir}/cachyos-repo.tar.xz" -C "${tmpdir}"
		echo -e " ${CYAN}Running cachyos-repo.sh ${action}...${RESET}"
		if [[ "$action" == "--remove" ]]; then
			sudo bash "${tmpdir}/cachyos-repo/cachyos-repo.sh" --remove
		else
			sudo bash "${tmpdir}/cachyos-repo/cachyos-repo.sh"
		fi
	}

	_cachyos_setup_repos() {
		_cachyos_check_repo
		if [[ "$isInstalled" -ne 0 ]]; then
			echo -e " ${CYAN}Installing CachyOS repo...${RESET}"
			_cachyos_run_script --add
		else
			echo -e " ${BOLD}CachyOS repo is already installed.${RESET}"
		fi
	}

	_cachyos_set_default_kernel() {
		_cachyos_check_repo
		if [[ "$isInstalled" -eq 0 && "$isCommented" -eq 0 ]]; then
			echo -e " ${CYAN}Installing CachyOS kernels...${RESET}"
			sudo pacman -S --needed --noconfirm linux-cachyos-lts linux-cachyos-lts-headers linux-cachyos linux-cachyos-headers
			if [[ ! -f /etc/default/grub ]]; then
				echo -e " ${BRED}Error: /etc/default/grub not found. Is GRUB installed?${RESET}"
				return 1
			fi
			local oldDefault newDefault escapedOld
			oldDefault="$(grep '^GRUB_DEFAULT=' /etc/default/grub | head -n 1)"
			newDefault='GRUB_DEFAULT="Advanced options for Arch Linux>Arch Linux, with Linux linux-cachyos-lts"'
			# v1.6: an empty match made sed fail ('no previous regular expression').
			if [[ -n "$oldDefault" ]]; then
				escapedOld="$(echo "$oldDefault" | sed 's/[\/&]/\\&/g')"
				sudo sed -i "s/${escapedOld}/${newDefault}/" /etc/default/grub
			else
				echo -e " ${BRED}No GRUB_DEFAULT= line found — append this line to /etc/default/grub manually:${RESET}"
				echo -e " ${BOLD}${newDefault}${RESET}"
			fi
			echo -e " ${CYAN}Regenerating GRUB config...${RESET}"
			sudo grub-mkconfig -o /boot/grub/grub.cfg
			echo -e " ${BOLD}CachyOS-LTS is now the default kernel. Reboot to activate.${RESET}"
		else
			echo -e " ${BRED}CachyOS repos are not installed. Please install them first (option 1).${RESET}"
		fi
	}

	_cachyos_reset_default_kernel() {
		if [[ ! -f /etc/default/grub ]]; then
			echo -e " ${BRED}Error: /etc/default/grub not found.${RESET}"
			return 1
		fi
		local oldDefault escapedOld
		oldDefault="$(grep '^GRUB_DEFAULT=' /etc/default/grub | head -n 1)"
		if echo "$oldDefault" | grep -q 'linux-cachyos-lts'; then
			escapedOld="$(echo "$oldDefault" | sed 's/[\/&]/\\&/g')"
			sudo sed -i "s/${escapedOld}/GRUB_DEFAULT=0/" /etc/default/grub
			echo -e " ${CYAN}Regenerating GRUB config...${RESET}"
			sudo grub-mkconfig -o /boot/grub/grub.cfg
			echo -e " ${BOLD}Default kernel reset to stock (GRUB_DEFAULT=0). Reboot to activate.${RESET}"
		else
			echo -e " ${BOLD}CachyOS is not currently the default kernel. Nothing to reset.${RESET}"
		fi
	}

	_cachyos_remove_repos() {
		_cachyos_check_repo
		if [[ "$isInstalled" -eq 0 ]]; then
			echo -e " ${CYAN}Removing CachyOS repo...${RESET}"
			_cachyos_run_script --remove
		else
			echo -e " ${BOLD}CachyOS repo is not installed. Nothing to remove.${RESET}"
		fi
	}

	4ndr0pac_tty_clean
	echo -e " ${BOLD}${CYAN}--- CachyOS Repository & Kernel Manager ---${RESET}"
	echo -e "  ${BOLD}1${RESET}) Install CachyOS repos"
	echo -e "  ${BOLD}2${RESET}) Set CachyOS-LTS as default kernel"
	echo -e "  ${BOLD}3${RESET}) Install CachyOS repos AND set CachyOS-LTS as default kernel"
	echo -e "  ${BOLD}4${RESET}) Remove CachyOS repos and reset default kernel to stock"
	echo -e "  ${BOLD}5${RESET}) Reset default kernel to stock only"
	echo -e "  ${BOLD}Q${RESET}) Cancel"
	echo ""
	echo -n -e " ${BOLD}${INV} Choice [1-5/Q]: ${RESET} "
	read -r cachyos_choice

	case "${cachyos_choice:-q}" in
	1) _cachyos_setup_repos ;;
	2) _cachyos_set_default_kernel ;;
	3) _cachyos_setup_repos; _cachyos_set_default_kernel ;;
	4) _cachyos_remove_repos; _cachyos_reset_default_kernel ;;
	5) _cachyos_reset_default_kernel ;;
	q | Q) echo -e " ${BOLD}Cancelled.${RESET}" ;;
	*) echo -e " ${BRED}Invalid choice.${RESET}" ;;
	esac
	echo ""
}

# ==============================================================================
# FUNC_CHAOTIC — Chaotic-AUR Repository Installer
# ==============================================================================
func_chaotic() {
	[[ "$(uname -m)" == x86_64 ]] || { printf "This repository workflow supports x86_64 only.\n" >&2; return 2; }
	if grep -q '\[chaotic-aur\]' /etc/pacman.conf 2>/dev/null; then
		echo -e " ${BOLD}Chaotic-AUR repository is already installed.${RESET}"
		return 0
	fi
	echo -e " ${CYAN}Installing Chaotic-AUR repository...${RESET}"
	# v1.6: fail fast with a clean message instead of a confusing cascade.
	sudo pacman-key --recv-key 3056513887B78AEB --keyserver keyserver.ubuntu.com ||
		{
			echo -e " ${BRED}Failed to fetch the Chaotic-AUR signing key (keyserver unreachable?). Aborting — nothing was changed.${RESET}"
			return 1
		}
	sudo pacman-key --lsign-key 3056513887B78AEB ||
		{
			echo -e " ${BRED}Failed to locally sign the Chaotic-AUR key. Aborting — nothing was changed.${RESET}"
			return 1
		}
	sudo pacman -U --noconfirm 'https://cdn-mirror.chaotic.cx/chaotic-aur/chaotic-keyring.pkg.tar.zst' ||
		{
			echo -e " ${BRED}Failed to install chaotic-keyring. Aborting — /etc/pacman.conf was NOT modified.${RESET}"
			return 1
		}
	sudo pacman -U --noconfirm 'https://cdn-mirror.chaotic.cx/chaotic-aur/chaotic-mirrorlist.pkg.tar.zst' ||
		{
			echo -e " ${BRED}Failed to install chaotic-mirrorlist. Aborting — /etc/pacman.conf was NOT modified.${RESET}"
			return 1
		}
	printf "\n[chaotic-aur]\nInclude = /etc/pacman.d/chaotic-mirrorlist\n" | sudo tee -a /etc/pacman.conf >/dev/null
	sudo pacman -Syu --noconfirm
	echo -e " ${BOLD}Chaotic-AUR repository installed and enabled.${RESET}"
	echo ""
}

# ==============================================================================
# FUNC_CLEANUP — System Cleanup
# ==============================================================================
func_cleanup() {
	echo -e " ${CYAN}Performing system cleanup...${RESET}\n"
	sudo pacman -Sc --noconfirm

	local orphans=()
	_query_orphans orphans

	if [[ ${#orphans[@]} -gt 0 ]]; then
		echo -e " ${BRED}The following orphaned packages will be removed:${RESET}"
		printf '  %s\n' "${orphans[@]}"
		if ! sudo pacman -Rns "${orphans[@]}" --noconfirm; then
			echo -e " ${BRED}Orphan removal failed; cleanup was not completed.${RESET}"
			return 1
		fi
	else
		echo " no orphaned packages found."
	fi

	# v1.6: destructive step now requires confirmation and preserves pacman.log
	# (Roll Back depends on it). The old code truncated every log silently.
	echo -n -e " Purge /tmp & /var/tmp files unused 5+ days and truncate system logs (pacman.log preserved)? [y/N]: "
	local cleanup_failed=false
	read -r -n 1 -e log_response
	case "${log_response:-n}" in
	y | Y)
		if [[ -d /var/tmp ]] && ! sudo find /var/tmp -type f -atime +5 -delete; then
			echo -e " ${BRED}Failed to purge stale /var/tmp files.${RESET}"
			cleanup_failed=true
		fi
		if [[ -d /tmp ]] && ! sudo find /tmp -type f -atime +5 -delete; then
			echo -e " ${BRED}Failed to purge stale /tmp files.${RESET}"
			cleanup_failed=true
		fi
		if [[ -d /var/log ]] && ! sudo find /var/log -type f -name "*.log" ! -name "pacman.log" -exec truncate -s 0 {} +; then
			echo -e " ${BRED}Failed to truncate one or more system logs.${RESET}"
			cleanup_failed=true
		fi
		if [[ "$cleanup_failed" == false ]]; then
			echo -e "\n ${BOLD}Temp and log cleanup completed (pacman.log preserved).${RESET}"
		fi
		;;
	*) echo -e "\n ${BOLD}Skipping temp/log cleanup.${RESET}" ;;
	esac

	if [[ "$(cat /proc/1/comm)" == "systemd" ]]; then
		sudo journalctl --vacuum-time=3d
	fi

	echo -n -e " Flush localized user cache files and empty trash? [y/N]: "
	read -r -n 1 -e clean_response
	case "${clean_response:-n}" in
	y | Y)
		if [[ -d "$HOME/.cache" ]] && ! find "$HOME/.cache/" -type f -atime +5 -delete; then
			echo -e " ${BRED}Failed to purge stale user cache files.${RESET}"
			cleanup_failed=true
		fi
		if [[ -d "$HOME/.local/share/Trash" ]] && ! find "$HOME/.local/share/Trash" -mindepth 1 -delete; then
			echo -e " ${BRED}Failed to empty user trash.${RESET}"
			cleanup_failed=true
		fi
		if [[ "$cleanup_failed" == false ]]; then
			echo -e "\n ${BOLD}Cache and trash cleanup completed.${RESET}"
		fi
		;;
	*) echo -e "\n ${BOLD}Skipping user cache clean operations.${RESET}" ;;
	esac
	if [[ "$cleanup_failed" == true ]]; then
		return 1
	fi
}

# ==============================================================================
# FUNC_TOPGRADE — Install and Run Topgrade
# ==============================================================================
func_topgrade() {
	if [[ -d "$HOME/.cargo/bin" ]]; then export PATH="$HOME/.cargo/bin:$PATH"; fi
	if ! command -v topgrade &>/dev/null; then
		echo -e " ${CYAN}topgrade not found. Installing via ${AUR_Helper}...${RESET}"
		if [[ "$AUR_Helper" == "pacman" ]]; then
			echo -e " ${BRED}No AUR helper detected. topgrade is an AUR package.${RESET}"
			return 1
		fi
		aur_exec -S --needed --noconfirm topgrade
	fi
	if command -v topgrade &>/dev/null; then
		topgrade
	else
		echo -e " ${BRED}topgrade executable could not be mapped to user PATH environments.${RESET}"
		return 127
	fi
}

# ==============================================================================
# FUNC_REMOVE_DE — Detect and Uninstall Desktop Environments / Window Managers
# ==============================================================================
func_remove_de() {
	_need fzf "Install 'fzf' (community repo) for interactive DE selection." || return 1
	local de_table=("GNOME|gnome-shell" "KDE Plasma|startplasma-x11" "XFCE|xfce4-session" "Cinnamon|cinnamon-session" "MATE|mate-session" "Budgie|budgie-desktop" "LXQt|lxqt-session" "LXDE|lxsession" "i3|i3" "Sway|sway" "DWM|dwm" "Awesome|awesome" "BSPWM|bspwm" "Openbox|openbox" "Fluxbox|fluxbox" "niri|niri" "river|river" "Hyprland|Hyprland" "miracle-wm|miracle-wm")
	local installed_names=()
	for entry in "${de_table[@]}"; do
		if command -v "${entry##*|}" &>/dev/null; then installed_names+=("${entry%%|*}"); fi
	done

	if [[ ${#installed_names[@]} -eq 0 ]]; then
		echo -e " ${BOLD}No supported desktop environments detected.${RESET}"
		return 0
	fi

	local selected
	selected=$(printf '%s\n' "${installed_names[@]}" | fzf --reverse --prompt="[Select DE/WM to uninstall] > ")
	[[ -z "$selected" ]] && return 0

	# v1.6: arrays + quoting — the old unquoted $packages/$config_dirs broke
	# (and could mis-target rm -rf) when $HOME contains spaces.
	local packages=() config_dirs=()
	case "$selected" in
	"GNOME")
		packages=(gnome gnome-extra)
		config_dirs=("$HOME/.config/gnome-shell" "$HOME/.local/share/gnome-shell" "$HOME/.config/dconf")
		;;
	"KDE Plasma")
		packages=(plasma kde-applications)
		config_dirs=("$HOME/.config/plasma-org.kde.plasma.desktop-appletsrc" "$HOME/.config/plasmarc" "$HOME/.kde")
		;;
	"XFCE")
		packages=(xfce4 xfce4-goodies)
		config_dirs=("$HOME/.config/xfce4" "$HOME/.local/share/xfce4")
		;;
	"Cinnamon")
		packages=(cinnamon)
		config_dirs=("$HOME/.cinnamon" "$HOME/.config/cinnamon")
		;;
	"MATE")
		packages=(mate mate-extra)
		config_dirs=("$HOME/.config/mate" "$HOME/.local/share/mate")
		;;
	"Hyprland")
		packages=(hyprland)
		config_dirs=("$HOME/.config/hypr")
		;;
	*)
		packages=("${selected,,}")
		config_dirs=("$HOME/.config/${selected,,}")
		;;
	esac

	echo -n -e " Remove ${BOLD}$selected${RESET} and archive its configurations? [y/N]: "
	read -r -n 1 -e confirm
	if [[ "$confirm" =~ ^[yY] ]]; then
		if ! sudo pacman -Rns "${packages[@]}" --noconfirm; then
			echo -e " ${BRED}Failed to remove $selected. Configuration files were retained.${RESET}"
			return 1
		fi
		local _dir backup
		backup="${XDG_STATE_HOME:-$HOME/.local/state}/4ndr0pac"
		mkdir -p -- "$backup"
		backup="$(mktemp -d "$backup/desktop-configs.XXXXXXXX")"
		for _dir in "${config_dirs[@]}"; do
			if [[ -e "$_dir" || -L "$_dir" ]]; then
				mkdir -p -- "$backup/$(dirname "${_dir#"$HOME"/}")"
				mv -- "$_dir" "$backup/${_dir#"$HOME"/}"
			fi
		done
		printf 'Configuration backup: %s\n' "$backup"
	fi
}

# ==============================================================================
# FUNC_ANALYZE — v1.6: Read-Only System Health Report (directive 's')
# ==============================================================================
func_analyze() {
	4ndr0pac_tty_clean
	echo -e " ${BOLD}${CYAN}--- 4ndr0pac: SYSTEM HEALTH ANALYSIS (read-only) ---${RESET}"
	echo -e " ${CYAN}Nothing is installed, removed, or modified by this directive.${RESET}"
	echo ""

	if command -v checkupdates &>/dev/null; then
		local updates=()
		mapfile -t updates < <(checkupdates 2>/dev/null || true)
		echo -e " Pending repo updates:  ${BOLD}${#updates[@]}${RESET}"
	else
		echo -e " Pending repo updates:  ${BOLD}unknown${RESET} ${CYAN}(checkupdates from pacman-contrib not installed)${RESET}"
	fi

	if command -v pacman &>/dev/null; then
		echo -e " Installed packages:    $(pacman -Qq 2>/dev/null | wc -l)"
		echo -e " AUR/foreign packages:  $(pacman -Qqm 2>/dev/null | wc -l || true)"
		local orphan_count
		orphan_count="$(pacman -Qqdt 2>/dev/null | wc -l || true)"
		if ((orphan_count > 0)); then
			echo -e " Orphaned packages:     ${BRED}${orphan_count}${RESET} (removable via Maintain/Cleanup)"
		else
			echo -e " Orphaned packages:     0"
		fi
	fi

	local dbpath
	if ! dbpath="$(awk -F '=' '/^DBPath/ {gsub(" ","",$2); print $2}' /etc/pacman.conf)"; then
		echo -e " ${BRED}Failed to read DBPath from /etc/pacman.conf.${RESET}"
		return 1
	fi
	dbpath="${dbpath:-/var/lib/pacman/}"
	if [[ -f "${dbpath}db.lck" ]]; then
		echo -e " Pacman db lock:        ${BRED}present${RESET} ${CYAN}(only remove it when pacman is not running)${RESET}"
	fi

	if command -v systemctl &>/dev/null; then
		local failed_count
		failed_count="$(LC_ALL=C systemctl list-units --state=failed --no-legend 2>/dev/null | wc -l || true)"
		if ((failed_count > 0)); then
			echo -e " Failed systemd units:  ${BRED}${failed_count}${RESET}"
			LC_ALL=C systemctl list-units --state=failed --no-legend 2>/dev/null | head -n 10
		else
			echo -e " Failed systemd units:  0"
		fi
	fi

	if command -v df &>/dev/null; then
		echo ""
		echo -e " ${CYAN}Disk usage (key filesystems):${RESET}"
		df -h / /boot /home /var 2>/dev/null | awk '!seen[$1]++' || df -h / 2>/dev/null || true
	fi

	echo ""
	echo -e " ${CYAN}Cache & journal footprint:${RESET}"
	du -sh /var/cache/pacman/pkg 2>/dev/null || true
	if command -v journalctl &>/dev/null; then
		journalctl --disk-usage 2>/dev/null || true
	fi

	local logpath
	if ! logpath="$(awk -F '=' '/^LogFile/ {gsub(" ","",$2); print $2}' /etc/pacman.conf)"; then
		echo -e " ${BRED}Failed to read LogFile from /etc/pacman.conf.${RESET}"
		return 1
	fi
	logpath="${logpath:-/var/log/pacman.log}"
	if [[ -f "$logpath" ]]; then
		echo ""
		echo -e " Last pacman transaction: ${BOLD}$(tail -n 1 "$logpath" | awk -F'[][]' '{print $2}')${RESET}"
	fi
	echo ""
}

# ==============================================================================
# FUNC_HELP — Help Documentation
# ==============================================================================
func_help() {
	4ndr0pac_tty_clean
	cat <<'HELPEOF' | less -R
4ndr0pac - MANUAL (v1.6.0)

CORE COMMANDS:
  1/u Update        - Full system sync (Native + AUR + Flatpak + Snap).
  2/m Maintain      - Mirror sort, cache clean, orphan removal, consistency, pacdiff.
  3/i Install       - Search and install from official repositories.
  4/a AUR           - Search and install from the AUR (active helper shown in menu).
  5/r Remove        - Recursive removal with retry/force/cascade recovery.
  6/l List          - Interactive viewer for installed packages.
  7/tree Deps (OF)  - Visual tree of what a package requires.
  8/v Deps (ON)     - Visual tree of what requires a package.
  9/e Edit          - Full system + Wayland/Hyprland configuration manager.
  s   Analyze       - READ-ONLY health report: updates, orphans, disks, failed units.
  b   Roll Back     - Reverse installs/upgrades/removals from pacman.log.
  z   Fix Errors    - Repair mirrors, DB lock, keyring, GPG, and update failures.

ADMIN TOOLS:
  x   By Size       - List installed packages sorted by installation size.
  w   Force AUR     - Force rebuild of all AUR packages including devel (--devel).
  n   List AUR      - Show all manually installed and AUR packages.
  c   CachyOS       - Manage CachyOS repos and set/reset the CachyOS-LTS kernel.
  g   Chaotic AUR   - Install the Chaotic-AUR third-party repository.
  k   Cleanup       - Deep cleanup: cache, orphans, logs (pacman.log kept), trash.
  t   Topgrade      - Install and run topgrade (meta-updater for everything).
  y   Remove DE     - Detect and uninstall a desktop environment or window manager.

EXTRAS:
  p   Package Info  - Detailed info for any repo or installed package.
  f   Find File     - Search which package owns a file.
  o   Files In Pkg  - List all files installed by a package.
  d   Downgrade     - Downgrade a package via 'downgrade' tool.
  h   Help          - This manual.

CLI (one directive, then exit — this is how the Python frontend calls it):
  4ndr0pac.sh <command> [words...]          e.g. 4ndr0pac.sh s
  4ndr0pac.sh flag=--noconfirm <command>    forward pacman flag(s), comma-separated
  4ndr0pac.sh diff <file1> <file2>          side-by-side diff
  4ndr0pac.sh version                       print version

NOTE (v1.6): 't' now selects Topgrade (it never reached it before);
dependency trees are 'tree'/'7' (OF) and 'v'/'8' (ON).
HELPEOF
}

# ==============================================================================
# FUNC_MENU — Main UI Menu
# ==============================================================================
func_menu() {
	echo -e " ${BOLD}${CYAN}--- 4ndr0pac: ARCH LINUX PACKAGE MANAGER (GOD MODE) [${AUR_Helper}] ---${RESET}"
	echo -e "  ${BOLD}1${RESET}) Update System         ${BOLD}6${RESET}) List Installed"
	echo -e "  ${BOLD}2${RESET}) Maintain System       ${BOLD}7${RESET}) Dependency Tree (OF)"
	echo -e "  ${BOLD}3${RESET}) Install (Native)      ${BOLD}8${RESET}) Dependency Tree (ON)"
	echo -e "  ${BOLD}4${RESET}) Install (AUR)         ${BOLD}9${RESET}) Edit Configurations"
	echo -e "  ${BOLD}5${RESET}) Remove Packages       ${BOLD}0${RESET}) Exit"
	echo -e " ---------------------------------------------------------------"
	echo -e "  ${BOLD}B${RESET}) Roll Back System      ${BOLD}Z${RESET}) Fix Pacman Errors"
	echo -e "  ${BOLD}X${RESET}) Packages by Size      ${BOLD}W${RESET}) Force Update AUR"
	echo -e "  ${BOLD}N${RESET}) List AUR Installed    ${BOLD}D${RESET}) Downgrade Package"
	echo -e " ---------------------------------------------------------------"
	echo -e "  ${BOLD}C${RESET}) CachyOS Repo/Kernel   ${BOLD}G${RESET}) Chaotic AUR"
	echo -e "  ${BOLD}K${RESET}) System Cleanup        ${BOLD}T${RESET}) Topgrade"
	echo -e "  ${BOLD}Y${RESET}) Remove Desktop        ${BOLD}S${RESET}) System Analyze"
	echo -e " ---------------------------------------------------------------"
	echo -e "  ${BOLD}P${RESET}) Package Info          ${BOLD}F${RESET}) Find File Owner"
	echo -e "  ${BOLD}O${RESET}) Files in Package      ${BOLD}H${RESET}) Manual / Help"
	echo ""
	echo -n -e " ${BOLD}${INV} Selection: ${RESET} "
}

# ==============================================================================
# CLEANUP
# ==============================================================================
4ndr0pac_clean() {
	local cleanup_rc=0
	if rm -rf -- "$WORK_DIR"; then
		return 0
	else
		cleanup_rc=$?
		printf 'Failed to remove owned temporary directory: %s\n' "$WORK_DIR" >&2
		return "$cleanup_rc"
	fi
}

[[ "${BASH_SOURCE[0]}" == "$0" ]] || return 0
detect_aur_helper

# Each invocation owns exactly one private directory; never sweep shared prefixes.
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/4ndr0pac.XXXXXXXX")"
readonly WORK_DIR
trap 'original_rc=$?; if 4ndr0pac_clean; then exit "$original_rc"; else cleanup_rc=$?; (( original_rc != 0 )) && exit "$original_rc"; exit "$cleanup_rc"; fi' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# ==============================================================================
# CLI ARGUMENT DISPATCH
# ==============================================================================
# flag= / --flag= tokens are collected before the directive in the argument
# list into argument_flag (comma-separated values allowed). The old code set
# the variable and then 'exec "$0" ...' — exec replaces the process image, so
# the flag was always silently lost.
_pre_args=()
for _a in "$@"; do
	if (( ${#_pre_args[@]} == 0 )) && [[ "$_a" == flag=* || "$_a" == --flag=* ]]; then
		_v="${_a#*flag=}"
		if [[ -n "$_v" ]]; then
			IFS=',' read -r -a _fl <<<"$_v"
			argument_flag+=("${_fl[@]}")
		fi
	else
		_pre_args+=("$_a")
	fi
done
set -- "${_pre_args[@]}"
unset _a _v _fl _pre_args

if [[ $# -gt 0 ]]; then
	key="${1,,}"
	key="${key##-}"
	key="${key##-}"
	shift
	argument_input="${*:-}"
	argument_args=("$@")

	case "$key" in
	1 | u | update) func_u ;;
	2 | m | maintain) func_m ;;
	3 | i | install) func_i ;;
	4 | a | aur) func_a ;;
	5 | r | remove) func_r ;;
	6 | l | list) func_l ;;
	7 | tree | tree-of) func_t ;;
	8 | v | rtree | rev-tree) func_v ;;
	9 | e | edit) func_e ;;
	b | rollback) func_b ;;
	z | fix) func_fix ;;
	x | ls | listsize) func_ls ;;
	w | ua | force-aur) func_ua ;;
	n | la | list-aur) func_la ;;
	d | down | downgrade) func_d ;;
	p | info) func_info ;;
	f | find | find-file) func_f ;;
	o | fo | files-in-pkg) func_fo ;;
	c | cachyos) func_cachyos ;;
	g | chaotic) func_chaotic ;;
	k | cleanup | clean) func_cleanup ;;
	t | topgrade) func_topgrade ;;
	y | remove-de | de) func_remove_de ;;
	h | help) func_help ;;
	s | analyze | health) func_analyze ;;
	version) echo -e " 4ndr0pac backend v1.6.2 (bash) — frontend: 4ndr0pac (python) v1.6.2" ;;
	diff) func_diff ;;
	*)
		printf 'Unknown option: %s\n' "$key" >&2
		exit 2
		;;
	esac
	exit $?
fi

# ==============================================================================
# MAIN LOOP — Interactive UI
# ==============================================================================
main_loop() {
	while true; do
		4ndr0pac_tty_clean
		func_menu
		read -r choice || exit $(($? > 128 ? $? : 0))

		case "$choice" in
			0|q|Q) return 0 ;;
		esac
		local rc=0
		if bash "$BACKEND_PATH" "$choice"; then
			printf 'Task complete.\n'
		else
			rc=$?
			printf 'Task failed (exit %s); returning to menu.\n' "$rc" >&2
		fi

		if [[ "$choice" != "0" && "$choice" != "q" && "$choice" != "Q" ]]; then
			echo -n -e "${CYAN}Press ENTER for Menu...${RESET}"
			read -r || true
		fi
	done
}

main_loop
