#!/usr/bin/env bash
# Build the Kitsune OS live/installer ISO on a CachyOS machine.
#
#   sudo pacman -S --needed archiso git squashfs-tools grub
#   ./iso/build.sh              (asks for sudo for mkarchiso)
#
# Output: out/cachyos-kitsune-os-<date>-x86_64.iso (+ .sha256)
# The name starts with "cachyos-" on purpose: hop (github.com/Arjun-Ingole/hop) recognises a
# downloaded ISO by its name, and this one boots exactly like CachyOS's, which hop knows.
#
# Layout: CachyOS's official archiso profile (pinned below, GPL-3.0) + the Kitsune overlay:
#   iso/airootfs/          files for the live system (installer patch, welcome app, autologin)
#   iso/packages-*.txt     package list changes for the live system
#   desktop/               the Kitsune desktop itself (also used by install.sh)
set -euo pipefail
K=$(cd "$(dirname "$(realpath "$0")")/.." && pwd)
VENDOR_REPO=https://github.com/CachyOS/CachyOS-Live-ISO.git
VENDOR_COMMIT=${VENDOR_COMMIT:-03b8f5e}
VENDOR=$K/vendor/CachyOS-Live-ISO
WORK=${WORK:-$K/build}
OUT=${OUT:-$K/out}
P=$WORK/profile
A=$P/airootfs
LIVE=$A/home/liveuser
DATE=$(date +%Y.%m.%d)
step() { printf '\n\033[38;2;255;138;61m🦊 %s\033[0m\n' "$*"; }

# works as a normal user (asks for sudo) or under sudo (git still runs as you)
if [ "$(id -u)" = 0 ]; then SUDO=""; else SUDO="sudo"; fi
as_user() { if [ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ]; then sudo -u "$SUDO_USER" "$@"; else "$@"; fi; }
OWNER=$(id -u "${SUDO_USER:-$(id -un)}"):$(id -g "${SUDO_USER:-$(id -un)}")

command -v mkarchiso >/dev/null || { echo "mkarchiso missing: sudo pacman -S --needed archiso" >&2; exit 1; }

step "CachyOS archiso profile @ $VENDOR_COMMIT"
if [ ! -d "$VENDOR/.git" ]; then as_user git clone "$VENDOR_REPO" "$VENDOR"; fi
as_user git -C "$VENDOR" cat-file -e "$VENDOR_COMMIT^{commit}" 2>/dev/null || as_user git -C "$VENDOR" fetch -q origin
as_user git -C "$VENDOR" checkout -q "$VENDOR_COMMIT"

step "Preparing profile in $P"
$SUDO rm -rf "$WORK"
mkdir -p "$WORK" "$OUT"
cp -r "$VENDOR/archiso" "$P"
# download through this machine's ranked mirror lists, and let a stalled mirror time out
# (CachyOS's profile pins mirror.cachyos.org and disables download timeouts, which can hang forever)
sed -i -e 's|^Server = https://mirror.cachyos.org/repo/\$arch/\$repo|Include = /etc/pacman.d/cachyos-mirrorlist|' \
       -e '/^DisableDownloadTimeout/d' "$P/pacman.conf"

# ---------------------------------------------------------------- packages
step "Package list"
strip() { grep -vE '^\s*(#|$)' "$@" | sed 's/\s*#.*//; s/\s\+$//'; }
{
    strip "$P/packages_desktop.x86_64" | grep -vxFf <(strip "$K/iso/packages-remove.txt")
    strip "$K/iso/packages-add.txt"
    strip "$K/desktop/packages.txt" | grep -vxFf <(strip "$K/iso/packages-live-skip.txt")
} | sort -u > "$P/packages.x86_64"
echo "$(wc -l < "$P/packages.x86_64") packages"

# ---------------------------------------------------------------- airootfs
step "Live system files"
rm -rf "$A/etc/plasmalogin.conf" "$A/etc/plasmalogin.conf.d" "$A/etc/skel/.config/systemd/user/plasma-login-kwin_wayland.service.d" \
       "$A/etc/pacman.d/hooks/90-cachyos-live-kwin-keyboard.hook"
for f in powerdevilrc kded5rc kscreenlockerrc kwalletrc plasma-welcomerc powermanagementprofilesrc; do rm -f "$A/etc/skel/.config/$f"; done

cp -r "$K/desktop/system/." "$A/"                              # desktop-admin, sudoers rule, icon
install -Dm755 "$K/desktop/kitsune-setup" "$A/usr/bin/kitsune-setup"
mkdir -p "$A/usr/share/kitsune"                                 # copied into the installed system by Calamares
cp -r "$K/desktop/home" "$K/desktop/system" "$K/desktop/wallpapers" "$K/desktop/packages.txt" "$A/usr/share/kitsune/"
mkdir -p "$LIVE"                                                # liveuser's desktop (skel can't hold it: packages own files there)
cp -r "$K/desktop/home/." "$LIVE/"
mkdir -p "$LIVE/.config/autostart"
printf '[Desktop Entry]\nType=Application\nName=CachyOS Hello (Kitsune Welcome opens instead)\nHidden=true\n' \
    > "$LIVE/.config/autostart/cachyos-hello.desktop"
cp -r "$K/iso/airootfs/." "$A/"                                # installer patch, welcome app, autologin, os-release

ln -sf /usr/lib/systemd/system/greetd.service "$A/etc/systemd/system/display-manager.service"
ln -sf /dev/null "$A/etc/systemd/system/cachyos-rate-mirrors.timer"
ln -sf /dev/null "$A/etc/systemd/system/archlinux-keyring-wkd-sync.timer"
curl -sSfL https://github.com/CachyOS/CachyOS-PKGBUILDS/raw/master/cachyos-mirrorlist/cachyos-mirrorlist \
    -o "$A/etc/pacman.d/cachyos-mirrorlist"
echo "ZPOOL_VDEV_NAME_PATH=1" > "$A/etc/environment"
date +%y%m%d > "$A/etc/version-tag"
echo desktop > "$A/etc/edition-tag"
printf 'Kitsune OS %s (based on CachyOS)\nhttps://github.com/TapasviMadhak/kitsune-os\n' "$DATE" > "$A/etc/kitsune-release"
cat > "$A/etc/motd" <<'EOF'
Kitsune OS live system: CachyOS + Hyprland, built for gaming.
The desktop starts on its own. Type `uwsm start -- hyprland-uwsm.desktop` if it doesn't.
Install: open "Install Kitsune OS" from the app grid (SUPER+Z) or run /usr/local/bin/calamares-online.sh
https://github.com/TapasviMadhak/kitsune-os
EOF

# ---------------------------------------------------------------- profiledef: name + file modes
step "Branding"
sed -i \
    -e 's/^iso_name=.*/iso_name="cachyos-kitsune-os"/' \
    -e 's/^iso_label=.*/iso_label="KITSUNE_$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y%m)"/' \
    -e 's|^iso_publisher=.*|iso_publisher="Kitsune OS <https://github.com/TapasviMadhak/kitsune-os>"|' \
    -e 's/^iso_application=.*/iso_application="Kitsune OS Live\/Installer (based on CachyOS)"/' \
    "$P/profiledef.sh"
# the airootfs copy drops file modes: list every executable and private file
sed -i '/^file_permissions=(/a\
  ["/etc/sudoers.d/50-desktop-admin"]="0:0:440"\
  ["/usr/local/bin/desktop-admin"]="0:0:755"\
  ["/usr/local/bin/kitsune-welcome"]="0:0:755"\
  ["/usr/bin/kitsune-setup"]="0:0:755"\
  ["/usr/lib/systemd/system-sleep/desktop-admin"]="0:0:755"\
  ["/usr/share/kitsune/calamares/patch.py"]="0:0:755"\
  ["/usr/share/kitsune/home/.local/bin/"]="0:0:755"\
  ["/usr/share/kitsune/system/usr/local/bin/"]="0:0:755"\
  ["/usr/share/kitsune/system/usr/lib/systemd/system-sleep/"]="0:0:755"\
  ["/home/liveuser/.local/bin/"]="1000:1000:755"' "$P/profiledef.sh"

# boot menus: Kitsune names and splash; kernel lines (and hop's archisosearchuuid edit) unchanged
sed -i -e 's/menuentry "CachyOS/menuentry "Kitsune OS/' -e 's/Welcome to CachyOS/Welcome to Kitsune OS/' \
       -e "s/CACHYOS_VERSION=\".*\"/CACHYOS_VERSION=\"$DATE\"/" "$P/grub/grub.cfg" "$P/grub/loopback.cfg"
sed -i 's/CachyOS/Kitsune OS/g' "$P"/syslinux/*.cfg
sed -i -E 's/^title(\s+)CachyOS/title\1Kitsune OS/' "$P"/efiboot/loader/entries/*.conf
cp "$K/iso/art/grub-splash.png" "$P/grub/splash.png"
cp "$K/iso/art/grub-splash.png" "$P/syslinux/splash.png"
cp "$K/iso/art/syslinux-splash.png" "$P/syslinux/splash1.png"

# ---------------------------------------------------------------- build
step "mkarchiso (needs root; takes 15–40 minutes and downloads ~3 GB)"
$SUDO mkarchiso -v -w "$WORK/work" -o "$OUT" "$P"
ISO=$(ls -t "$OUT"/cachyos-kitsune-os-*.iso | head -1)
$SUDO chown "$OWNER" "$ISO" "$OUT"
(cd "$OUT" && sha256sum "$(basename "$ISO")" > "$(basename "$ISO").sha256")
cp "$WORK/work/iso/arch/pkglist.x86_64.txt" "$ISO.pkgs.txt" 2>/dev/null || true
size=$(stat -c %s "$ISO")
step "Done: $ISO ($((size / 1024 / 1024)) MiB)"
(( size < 2147483648 )) || echo "⚠ Over 2 GiB: GitHub releases can't hold it in one file (see iso/README.md)."
$SUDO chown -R "$OWNER" "$OUT"
