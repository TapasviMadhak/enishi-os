#!/usr/bin/env bash
# Boot the newest ISO in a QEMU virtual machine (UEFI, 3D-accelerated virtio GPU).
#
#   tools/test-iso.sh            window on your desktop
#   tools/test-iso.sh --headless no window; control/screenshot through the QMP socket below
#   tools/test-iso.sh --disk     also attach an empty 40 GB disk to try the installer
#   tools/test-iso.sh --installed  boot the system installed on that disk (no ISO)
#
# Needs qemu-desktop (or qemu-full), edk2-ovmf, and virglrenderer for the 3D GPU.
set -euo pipefail
K=$(cd "$(dirname "$(realpath "$0")")/.." && pwd)
ISO=${ISO:-$(ls -t "$K"/out/*.iso | head -1)}
RUN=${XDG_RUNTIME_DIR:-/tmp}/enishi-vm
mkdir -p "$RUN"
cp -n /usr/share/edk2/x64/OVMF_VARS.4m.fd "$RUN/vars.fd" 2>/dev/null || true

display=(-display gtk,gl=on)
disk=()
media=(-cdrom "$ISO" -boot d)
for a in "$@"; do
    case "$a" in
        --headless) display=(-display egl-headless,gl=on -vnc 127.0.0.1:7) ;;
        --disk) # on the real drive: $RUN is a small RAM folder and an install fills it
                D=${XDG_CACHE_HOME:-$HOME/.cache}/enishi-vm; mkdir -p "$D"
                [ -f "$D/disk.qcow2" ] || qemu-img create -q -f qcow2 "$D/disk.qcow2" 40G
                disk=(-drive "file=$D/disk.qcow2,if=virtio,format=qcow2") ;;
        --installed) # boot what the installer put on that disk, without the ISO
                disk=(-drive "file=${XDG_CACHE_HOME:-$HOME/.cache}/enishi-vm/disk.qcow2,if=virtio,format=qcow2")
                media=() ;;
    esac
done

echo "ISO:  $ISO"
echo "QMP:  $RUN/qmp.sock   (screendump: tools/vm.py shot out.png)"
exec qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 4 -m 6G \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/edk2/x64/OVMF_CODE.4m.fd \
    -drive if=pflash,format=raw,file="$RUN/vars.fd" \
    "${media[@]}" "${disk[@]}" \
    -device virtio-vga-gl,xres=1280,yres=800 -device virtio-tablet -device virtio-keyboard \
    -nic user,model=virtio-net-pci \
    -audiodev none,id=snd -device intel-hda -device hda-duplex,audiodev=snd \
    -device virtio-serial -chardev "socket,path=$RUN/qga.sock,server=on,wait=off,id=qga0" \
    -device virtserialport,chardev=qga0,name=org.qemu.guest_agent.0 \
    -qmp "unix:$RUN/qmp.sock,server,nowait" "${display[@]}"
