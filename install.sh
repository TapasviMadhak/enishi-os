#!/usr/bin/env bash
# Enishi OS on top of an existing CachyOS install.
#
#   git clone https://github.com/TapasviMadhak/enishi-os && cd enishi-os && ./install.sh
#
#   --games         also install the Gaming module: Steam, Lutris, Heroic, Proton, MangoHud (about 1 GB)
#                   (or add it later from the Welcome app; Gaming mode itself is always included)
#   --greeter       make greetd + noctalia-greeter the login screen (starts Hyprland)
#   --yes           don't ask before continuing
#
# What it does: installs the packages in desktop/packages.txt with pacman, installs Enishi's
# system files (power/gaming helper, services), and copies the desktop into your home. Anything
# it replaces in your home is backed up to ~/.enishi-backup-<date>/ first.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")"

games=0 greeter=0 yes=0
for a in "$@"; do
    case "$a" in
        --games) games=1 ;;
        --no-games) games=0 ;;   # the default now; kept for old instructions
        --greeter) greeter=1 ;;
        --yes|-y) yes=1 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) echo "unknown option: $a" >&2; exit 1 ;;
    esac
done

orange() { printf '\033[38;2;229;56;59m%s\033[0m\n' "$*"; }
orange "
  ⛩  Enishi OS
     CachyOS + Hyprland, made to look good out of the box
"

[ "$(id -u)" != 0 ] || { echo "Run this as your normal user (it asks for sudo when needed)." >&2; exit 1; }
. /etc/os-release
case "${ID:-}" in
    cachyos) ;;
    arch|endeavouros|garuda)
        echo "This is ${PRETTY_NAME:-Arch}, not CachyOS. Enishi needs the CachyOS repositories (proton-cachyos,"
        echo "awww, matugen, …). Add them first: https://wiki.cachyos.org/features/optimized_repos/" >&2
        exit 1 ;;
    *) echo "Enishi OS installs on CachyOS only (this is ${PRETTY_NAME:-unknown})." >&2; exit 1 ;;
esac

mapfile -t pkgs < <(grep -vE '^\s*(#|$)' desktop/packages.txt)
if [ $games = 1 ]; then
    mapfile -t -O "${#pkgs[@]}" pkgs < <(python3 -c 'import json; [print(p) for m in json.load(open("desktop/system/usr/lib/enishi/modules.json")) if m["id"] == "gaming" for p in m["packages"]]')
fi

echo "This will:"
echo "  • install ${#pkgs[@]} packages with pacman (and update the system)"
echo "  • add Enishi's performance/gaming helper and services (needs sudo)"
echo "  • copy the Enishi desktop into $HOME (old files backed up to ~/.enishi-backup-…)"
[ $greeter = 1 ] && echo "  • switch the login screen to greetd + noctalia-greeter"
if [ $yes = 0 ]; then
    read -rp "Continue? [y/N] " ok
    [[ "$ok" =~ ^[Yy] ]] || exit 0
fi

sudo pacman -Syu --needed --noconfirm "${pkgs[@]}"
sudo ./desktop/enishi-setup system --src ./desktop
./desktop/enishi-setup user --src ./desktop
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
The first login sets Enishi up for this computer (screen scale, GPU, Gaming mode).

  SUPER+Z apps · SUPER+F1 every shortcut · SUPER+, Settings · SUPER+SHIFT+G Gaming mode
  Steam & co. (and other extras) are one click away in the Welcome app."
