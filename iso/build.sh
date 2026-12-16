#!/usr/bin/env bash
# Build the Enishi OS live/installer ISO on a CachyOS machine.
#
#   sudo pacman -S --needed archiso git squashfs-tools grub
#   ./iso/build.sh              (asks for sudo for mkarchiso)
#
# Output: out/cachyos-enishi-os-<date>-x86_64.iso (+ .sha256)
# The name starts with "cachyos-" on purpose: hop (github.com/Arjun-Ingole/hop) recognises a
# downloaded ISO by its name, and this one boots exactly like CachyOS's, which hop knows.
#
# Layout: CachyOS's official archiso profile (pinned below, GPL-3.0) + the Enishi overlay:
#   iso/airootfs/          files for the live system (installer patch, welcome app, autologin)
#   iso/packages-*.txt     package list changes for the live system
#   desktop/               the Enishi desktop itself (also used by install.sh)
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
step() { printf '\n\033[38;2;229;56;59m⛩ %s\033[0m\n' "$*"; }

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

step "Pinned packages (iso/pins.txt)"
PINS=$WORK/pins
mkdir -p "$PINS"
for url in $(strip "$K/iso/pins.txt"); do
    f=$PINS/$(basename "$url")
    curl -sSfL -o "$f" "$url" && curl -sSfL -o "$f.sig" "$url.sig"
    $SUDO pacman-key --verify "$f.sig" "$f" >/dev/null 2>&1 || { echo "Bad or missing signature: $url"; exit 1; }
    echo "$(basename "$f")"
done
if compgen -G "$PINS/*.pkg.tar.zst" >/dev/null; then
    repo-add -q "$PINS/enishi-pins.db.tar.gz" "$PINS"/*.pkg.tar.zst
    # pacman takes a package from the first repo that has it: put this one above [cachyos]
    awk -v repo="[enishi-pins]\nSigLevel = PackageRequired\nServer = file://$PINS\n" \
        '!done && /^\[/ && $0 != "[options]" { printf "%s\n", repo; done = 1 } { print }' \
        "$P/pacman.conf" > "$P/pacman.conf.new" && mv "$P/pacman.conf.new" "$P/pacman.conf"
fi

# ---------------------------------------------------------------- size
# GitHub release files must be under 2 GiB. The live image keeps one kernel (the LTS one was only a
# fallback; an install can still pick any kernel) and leaves out docs, man pages, translations and
# the cursor variants the desktop doesn't use. The NVIDIA driver is left out in packages-remove.txt.
rm -f "$A/etc/mkinitcpio.d/linux.preset"                          # the LTS kernel's archiso preset
sed -i 's/linux-cachyos-lts/linux-cachyos/g' "$P"/grub/*.cfg "$P"/syslinux/*.cfg "$P"/efiboot/loader/entries/*.conf
python3 - "$P/grub/grub.cfg" <<'PY'
import re, sys
p = sys.argv[1]; s = open(p).read()
s = re.sub(r'menuentry "CachyOS LTS Kernel" .*?\n}\n\n?', '', s, flags=re.S)       # now a copy of the default
s = s.replace('menuentry "CachyOS LTS Kernel (CLI)"', 'menuentry "CachyOS (text mode, no desktop)"')
open(p, "w").write(s)
PY
sed -i '/^\[options\]/a\
NoExtract = usr/share/doc/* usr/share/man/* usr/share/info/* usr/share/gtk-doc/* usr/share/help/*\
NoExtract = usr/share/locale/* !usr/share/locale/en/* !usr/share/locale/en_GB/* !usr/share/locale/locale.alias\
NoExtract = usr/share/icons/Bibata-Modern-Amber* usr/share/icons/Bibata-Modern-Classic* usr/share/icons/Bibata-Original-* usr/share/icons/Bibata-Modern-Ice-Right/*' "$P/pacman.conf"

# ---------------------------------------------------------------- airootfs
step "Live system files"
rm -rf "$A/etc/plasmalogin.conf" "$A/etc/plasmalogin.conf.d" "$A/etc/skel/.config/systemd/user/plasma-login-kwin_wayland.service.d" \
       "$A/etc/pacman.d/hooks/90-cachyos-live-kwin-keyboard.hook"
for f in powerdevilrc kded5rc kscreenlockerrc kwalletrc plasma-welcomerc powermanagementprofilesrc; do rm -f "$A/etc/skel/.config/$f"; done

cp -r "$K/desktop/system/." "$A/"                              # desktop-admin, sudoers rule, icon
install -Dm755 "$K/desktop/enishi-setup" "$A/usr/bin/enishi-setup"
mkdir -p "$A/usr/share/enishi"                                 # copied into the installed system by Calamares
cp -r "$K/desktop/home" "$K/desktop/system" "$K/desktop/wallpapers" "$K/desktop/packages.txt" "$A/usr/share/enishi/"
mkdir -p "$LIVE"                                                # liveuser's desktop (skel can't hold it: packages own files there)
cp -r "$K/desktop/home/." "$LIVE/"
mkdir -p "$LIVE/.config/autostart"
printf '[Desktop Entry]\nType=Application\nName=CachyOS Hello (Enishi Welcome opens instead)\nHidden=true\n' \
    > "$LIVE/.config/autostart/cachyos-hello.desktop"
cp -r "$K/iso/airootfs/." "$A/"                                # installer patch, welcome app, autologin, os-release

ln -sf /usr/lib/systemd/system/greetd.service "$A/etc/systemd/system/display-manager.service"
ln -sf /dev/null "$A/etc/systemd/system/cachyos-rate-mirrors.timer"
ln -sf /dev/null "$A/etc/systemd/system/archlinux-keyring-wkd-sync.timer"
curl -sSfL https://github.com/CachyOS/CachyOS-PKGBUILDS/raw/master/cachyos-mirrorlist/cachyos-mirrorlist \
    -o "$A/etc/pacman.d/cachyos-mirrorlist"
echo "ZPOOL_VDEV_NAME_PATH=1" > "$A/etc/environment"
echo enishi > "$A/etc/hostname"
# a stalled mirror must time out so pacman moves on to the next one (the installer copies this file)
sed -i '/^DisableDownloadTimeout/d' "$A/etc/pacman.conf"
[ -f "$A/etc/bluetooth/main.conf" ] && sed -i 's/^#\?RemoteNameRequestRetryDelay\s*=.*/RemoteNameRequestRetryDelay = 5/' "$A/etc/bluetooth/main.conf" || true
date +%y%m%d > "$A/etc/version-tag"
echo desktop > "$A/etc/edition-tag"
printf 'Enishi OS %s (based on CachyOS)\nhttps://github.com/TapasviMadhak/enishi-os\n' "$DATE" > "$A/etc/enishi-release"
cat > "$A/etc/motd" <<'EOF'
Enishi OS live system: CachyOS + Hyprland, built for gaming.
The desktop starts on its own. Type `uwsm start -- hyprland-uwsm.desktop` if it doesn't.
Install: open "Install Enishi OS" from the app grid (SUPER+Z) or run /usr/local/bin/calamares-online.sh
https://github.com/TapasviMadhak/enishi-os
EOF

# ---------------------------------------------------------------- profiledef: name + file modes
step "Branding"
sed -i \
    -e 's/^iso_name=.*/iso_name="cachyos-enishi-os"/' \
    -e 's/^iso_label=.*/iso_label="ENISHI_$(date --date="@${SOURCE_DATE_EPOCH:-$(date +%s)}" +%Y%m)"/' \
    -e 's|^iso_publisher=.*|iso_publisher="Enishi OS <https://github.com/TapasviMadhak/enishi-os>"|' \
    -e 's/^iso_application=.*/iso_application="Enishi OS Live\/Installer (based on CachyOS)"/' \
    "$P/profiledef.sh"
# the airootfs copy drops file modes: list every executable and private file
sed -i '/^file_permissions=(/a\
  ["/etc/sudoers.d/50-desktop-admin"]="0:0:440"\
  ["/usr/local/bin/desktop-admin"]="0:0:755"\
  ["/usr/local/bin/enishi-welcome"]="0:0:755"\
  ["/usr/bin/enishi-setup"]="0:0:755"\
  ["/usr/lib/systemd/system-sleep/desktop-admin"]="0:0:755"\
  ["/usr/share/enishi/calamares/patch.py"]="0:0:755"\
  ["/usr/share/enishi/home/.local/bin/"]="0:0:755"\
  ["/usr/share/enishi/system/usr/local/bin/"]="0:0:755"\
  ["/usr/share/enishi/system/usr/lib/systemd/system-sleep/"]="0:0:755"\
  ["/home/liveuser/.local/bin/"]="1000:1000:755"' "$P/profiledef.sh"

# boot menus: Enishi names and splash; kernel lines (and hop's archisosearchuuid edit) unchanged
sed -i -e 's/menuentry "CachyOS/menuentry "Enishi OS/' -e 's/Welcome to CachyOS/Welcome to Enishi OS/' \
       -e "s/CACHYOS_VERSION=\".*\"/CACHYOS_VERSION=\"$DATE\"/" "$P/grub/grub.cfg" "$P/grub/loopback.cfg"
sed -i 's/CachyOS/Enishi OS/g' "$P"/syslinux/*.cfg
sed -i -E 's/^title(\s+)CachyOS/title\1Enishi OS/' "$P"/efiboot/loader/entries/*.conf
cp "$K/iso/art/grub-splash.png" "$P/grub/splash.png"
cp "$K/iso/art/grub-splash.png" "$P/syslinux/splash.png"
cp "$K/iso/art/syslinux-splash.png" "$P/syslinux/splash1.png"

# ---------------------------------------------------------------- build
step "mkarchiso (needs root; takes 15–40 minutes and downloads ~3 GB)"
$SUDO mkarchiso -v -w "$WORK/work" -o "$OUT" "$P"
ISO=$(ls -t "$OUT"/cachyos-enishi-os-*.iso | head -1)
$SUDO chown "$OWNER" "$ISO" "$OUT"

# The installer must be able to start: every library Calamares links to has to be in the image.
step "Checking the installer's libraries"
ROOTFS=$WORK/work/x86_64/airootfs
missing=$(for f in "$ROOTFS/usr/bin/calamares" $(find "$ROOTFS/usr/lib/calamares" "$ROOTFS/usr/lib" -maxdepth 4 \
              \( -path "*/calamares/*" -o -name 'libcalamares*' \) -name '*.so*' -type f 2>/dev/null); do
    readelf -d "$f" 2>/dev/null | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p' | while read -r lib; do
        [ -e "$ROOTFS/usr/lib/$lib" ] || echo "  $lib (needed by ${f#"$ROOTFS"})"
    done
done | sort -u)
if [ -n "$missing" ]; then
    echo "The installer would not start, these libraries are missing:"; echo "$missing"
    echo "Fix iso/pins.txt (see the notes in it) and build again."
    exit 1
fi
echo "ok"
(cd "$OUT" && sha256sum "$(basename "$ISO")" > "$(basename "$ISO").sha256")
cp "$WORK/work/iso/arch/pkglist.x86_64.txt" "$ISO.pkgs.txt" 2>/dev/null || true
size=$(stat -c %s "$ISO")
step "Done: $ISO ($((size / 1024 / 1024)) MiB)"
(( size < 2147483648 )) || echo "⚠ Over 2 GiB: GitHub releases can't hold it in one file (see iso/README.md)."
$SUDO chown -R "$OWNER" "$OUT"
