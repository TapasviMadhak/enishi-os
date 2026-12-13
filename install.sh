#!/usr/bin/env bash
# Kitsune OS on top of an existing CachyOS install.
#
#   git clone https://github.com/TapasviMadhak/kitsune-os && cd kitsune-os && ./install.sh
#
#   --no-games      skip Steam, Lutris, Heroic, Proton, MangoHud, … (cachyos-gaming-*)
#   --greeter       make greetd + noctalia-greeter the login screen (starts Hyprland)
#   --yes           don't ask before continuing
#
# What it does: installs the packages in desktop/packages.txt with pacman, installs Kitsune's
# system files (power/gaming helper, services), and copies the desktop into your home. Anything
# it replaces in your home is backed up to ~/.kitsune-backup-<date>/ first.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

games=1 greeter=0 yes=0
for a in "$@"; do
    case "$a" in
        --no-games) games=0 ;;
        --greeter) greeter=1 ;;
        --yes|-y) yes=1 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) echo "unknown option: $a" >&2; exit 1 ;;
    esac
done

orange() { printf '\033[38;2;255;138;61m%s\033[0m\n' "$*"; }
orange "
   /\\   /\\      Kitsune OS
  /  \\_/  \\     CachyOS + Hyprland, built for gaming
  \\ ^   ^ /
   \\  ▾  /
    \\___/
"

[ "$(id -u)" != 0 ] || { echo "Run this as your normal user (it asks for sudo when needed)." >&2; exit 1; }
. /etc/os-release
case "${ID:-}" in
    cachyos) ;;
    arch|endeavouros|garuda)
        echo "This is ${PRETTY_NAME:-Arch}, not CachyOS. Kitsune needs the CachyOS repositories (proton-cachyos,"
        echo "awww, matugen, …). Add them first: https://wiki.cachyos.org/features/optimized_repos/" >&2
        exit 1 ;;
    *) echo "Kitsune OS installs on CachyOS only (this is ${PRETTY_NAME:-unknown})." >&2; exit 1 ;;
esac

mapfile -t pkgs < <(grep -vE '^\s*(#|$)' desktop/packages.txt)
if [ $games = 0 ]; then
    mapfile -t pkgs < <(printf '%s\n' "${pkgs[@]}" | grep -vE '^(cachyos-gaming-meta|cachyos-gaming-applications|lib32-gamemode)$')
fi

echo "This will:"
echo "  • install ${#pkgs[@]} packages with pacman (and update the system)"
echo "  • add Kitsune's performance/gaming helper and services (needs sudo)"
echo "  • copy the Kitsune desktop into $HOME (old files backed up to ~/.kitsune-backup-…)"
[ $greeter = 1 ] && echo "  • switch the login screen to greetd + noctalia-greeter"
if [ $yes = 0 ]; then
    read -rp "Continue? [y/N] " ok
    [[ "$ok" =~ ^[Yy] ]] || exit 0
fi

sudo pacman -Syu --needed --noconfirm "${pkgs[@]}"
sudo ./desktop/kitsune-setup system --src ./desktop
./desktop/kitsune-setup user --src ./desktop
if [ -x /usr/bin/fish ] && [ "$(getent passwd "$USER" | cut -d: -f7)" != /usr/bin/fish ]; then
    sudo chsh -s /usr/bin/fish "$USER" || true
fi

if [ $greeter = 1 ]; then
    sudo cp -f /usr/share/noctalia-greeter/config.toml /etc/greetd/config.toml
    sudo usermod -d /var/lib/noctalia-greeter -s /usr/bin/nologin greeter 2>/dev/null || true
    sudo systemctl disable display-manager.service 2>/dev/null || true
    sudo systemctl enable greetd.service
fi

orange "
Done! Log out, pick \"Hyprland (uwsm-managed)\" on the login screen, and log in.
The first login sets Kitsune up for this computer (screen scale, GPU, Gaming mode).

  SUPER+Z apps · SUPER+F1 every shortcut · SUPER+, Settings · SUPER+SHIFT+G Gaming mode"
