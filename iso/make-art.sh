#!/usr/bin/env bash
# Draw the ISO/installer artwork from the logo and wallpapers: installer welcome, GRUB + syslinux splash.
set -euo pipefail
K=$(cd "$(dirname "$0")/.." && pwd)
SVG=$K/desktop/system/usr/share/icons/hicolor/scalable/apps/kitsune.svg
FONT=/usr/share/fonts/inter/InterVariable.ttf
B=$K/iso/airootfs/usr/share/kitsune/calamares/branding
A=$K/iso/art
mkdir -p "$B" "$A"
banner() {   # banner <wallpaper> <WxH> <out> <logo px> <title pt>
    local w=${2%x*} h=${2#*x}
    magick "$1" -resize "$2^" -gravity center -extent "$2" \
        \( -background none -density 400 "$SVG" -resize "$4x$4" \) -gravity center -geometry +0-$((h/9)) -composite -density 72 \
        -font "$FONT" -weight 800 -fill white -pointsize "$5" -gravity center -annotate +0+$((h/7)) "Kitsune OS" \
        -weight 400 -fill '#FFE6B8' -pointsize $(( $5 * 2 / 5 )) -annotate +0+$((h/7 + $5)) "CachyOS · Hyprland · Gaming mode" \
        "$3"
}
magick -background none -density 400 "$SVG" -resize 64x64 "$B/logo.png"
magick -background none -density 400 "$SVG" -resize 128x128 "$B/icon.png"
banner "$K/desktop/wallpapers/kitsune-dusk.png" 900x516 "$B/welcome.png" 150 44
banner "$K/desktop/wallpapers/kitsune-night.png" 1920x1080 "$A/grub-splash.png" 260 84
banner "$K/desktop/wallpapers/kitsune-night.png" 640x480 "$A/syslinux-splash.png" 110 30
echo "art ok"
