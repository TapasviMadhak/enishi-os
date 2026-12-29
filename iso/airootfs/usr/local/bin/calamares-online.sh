#!/bin/bash
# Enishi OS installer launcher: CachyOS's calamares-online.sh plus the Enishi patch step.

main() {
    # Remove current keyring first, to complete initiate it
    sudo rm -rf /etc/pacman.d/gnupg
    # We are using this, because archlinux is signing the keyring often with a newly created keyring
    # This results into a failed installation for the user.
    # Installing archlinux-keyring fails due not being correctly signed
    # Mitigate this by installing the latest archlinux-keyring on the ISO, before starting the installation
    # The issue could also happen, when the installation does rank the mirrors and then a "faulty" mirror gets used
    sudo pacman -Sy --noconfirm archlinux-keyring cachyos-keyring
    # Also populate the keys, before starting the Installer, to avoid above issue
    sudo pacman-key --init
    sudo pacman-key --populate archlinux cachyos
    # Also use timedatectl to sync the time with the hardware clock
    # There has been a bunch of reports, that the keyring was created in the future
    # Syncing appears to fix it
    timedatectl set-ntp true

    local progname="$(basename "$0")"
    local log="/home/liveuser/enishi-install.log"
    local mode="online"  # TODO: keep this line for now

    local SYSTEM=""

    if [ -d /sys/firmware/efi ]; then
        SYSTEM="UEFI SYSTEM"
    else
        SYSTEM="BIOS/MBR SYSTEM"
    fi

    local ISO_VERSION="$(cat /etc/version-tag)"
    echo "USING ISO VERSION: ${ISO_VERSION}"

    # NOTE: in order to keep both releases working, we need to bump with -next postfix for both
    # calamares and installer libs
    sudo pacman -Sy --noconfirm cachyos-calamares cachyos-installer-libs

    # Get Hardware Informations
    inxi -F > "$log"

    cat <<EOF >> "$log"
########## $log by $progname
########## Started (UTC): $(date -u "+%x %X")
########## ISO version: $ISO_VERSION
########## System: $SYSTEM
EOF

    sudo cp "/usr/share/calamares/settings_${mode}.conf" /etc/calamares/settings.conf

    # Enishi OS: install the Enishi desktop (and skip the desktop picker), Enishi branding
    sudo python3 /usr/share/enishi/calamares/patch.py || { echo "Enishi installer patch failed, see above"; read -r; exit 1; }

    # Enishi OS: Calamares needs the kpmcore library it was built against. When Arch updates kpmcore before
    # CachyOS rebuilds Calamares (or the other way round) a library goes missing: update kpmcore to match.
    local libs
    libs="/usr/bin/calamares $(find /usr/lib/calamares /usr/lib -maxdepth 3 -name 'libcalamares*.so*' 2>/dev/null)"
    # shellcheck disable=SC2086
    if ldd $libs 2>/dev/null | grep -q "libkpmcore.*not found"; then
        echo "Updating kpmcore to match the installer..."
        sudo pacman -S --noconfirm kpmcore
    fi
    # shellcheck disable=SC2086
    if ldd $libs 2>/dev/null | grep -q "libboost_.*not found"; then
        echo "Updating boost-libs to match the installer..."
        sudo pacman -S --noconfirm boost-libs
    fi
    # shellcheck disable=SC2086
    if ldd $libs 2>/dev/null | grep -q "not found"; then
        ldd $libs 2>/dev/null | grep "not found" | sort -u
        echo; echo "The installer is missing the libraries above. Please report this at https://github.com/TapasviMadhak/enishi-os/issues"
        read -r; exit 1
    fi

    # Not pkexec-wrapper: it passes WAYLAND_DISPLAY as a bare name, which root can only resolve on KDE.
    # Hand over the full socket path so Calamares opens on Hyprland.
    pkexec env HOME="$HOME" DISPLAY="$DISPLAY" WAYLAND_DISPLAY="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" \
        QT_QPA_PLATFORM="wayland;xcb" XDG_CURRENT_DESKTOP="$XDG_CURRENT_DESKTOP" XDG_SESSION_TYPE="$XDG_SESSION_TYPE" \
        dbus-launch calamares -D6 >> "$log" 2>&1
    local rc=$?
    if [ $rc -ne 0 ]; then
        echo; echo "The installer stopped with an error ($rc). Last lines of $log:"; tail -n 15 "$log"
        echo; echo "Press Enter to close."; read -r
    fi
    exit $rc
}

main "$@"
