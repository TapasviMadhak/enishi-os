#!/usr/bin/env bash
# Draw the artwork from the logo and wallpapers: installer branding, GRUB + syslinux splash, website images.
# (Run tools/make-wallpapers.py first if the wallpapers changed.)
set -euo pipefail
K=$(cd "$(dirname "$0")/.." && pwd)
SVG=$K/desktop/system/usr/share/icons/hicolor/scalable/apps/oni.svg
FONT=/usr/share/fonts/inter/InterVariable.ttf
BOLD=$(mktemp --suffix=.ttf)   # ImageMagick can't pick a weight in a variable font: cut a static one
trap 'rm -f "$BOLD"' EXIT
python3 -m fontTools.varLib.instancer -q -o "$BOLD" "$FONT" wght=800
B=$K/iso/airootfs/usr/share/oni/calamares/branding
A=$K/iso/art
mkdir -p "$B" "$A"
banner() {   # banner <wallpaper> <WxH> <out> <logo px> <title pt>
    local w=${2%x*} h=${2#*x}
    magick "$1" -resize "$2^" -gravity center -extent "$2" \
        \( -background none -density 400 "$SVG" -resize "$4x$4" \) -gravity center -geometry +0-$((h/9)) -composite -density 72 \
        -font "$BOLD" -fill white -pointsize "$5" -gravity center -annotate +0+$((h/7)) "Oni OS" \
        -font "$FONT" -fill '#FFE6B8' -pointsize $(( $5 * 2 / 5 )) -annotate +0+$((h/7 + $5)) "CachyOS · Hyprland · Gaming mode" \
        "$3"
}
magick -background none -density 400 "$SVG" -resize 64x64 "$B/logo.png"
magick -background none -density 400 "$SVG" -resize 128x128 "$B/icon.png"
banner "$K/desktop/wallpapers/oni-dusk.png" 900x516 "$B/welcome.png" 150 44
banner "$K/desktop/wallpapers/oni-ember.png" 1920x1080 "$A/grub-splash.png" 260 84
banner "$K/desktop/wallpapers/oni-ember.png" 640x480 "$A/syslinux-splash.png" 110 30
# installer slideshow (plain PNGs: CachyOS's JPEG XL slides need a Qt plugin the live image doesn't have)
slide() {   # slide <wallpaper> <out> <title> <text>
    # Calamares shows slides at their own size: 840x420 fits the installer on a 1366x768 screen
    magick "$1" -resize "840x420^" -gravity center -extent 840x420 \
        -fill '#0F0A0BB0' -draw "rectangle 0,231 840,420" \
        -font "$BOLD" -fill white -pointsize 38 -gravity northwest -annotate +48+262 "$3" \
        -font "$FONT" -fill '#FFE2C4' -pointsize 19 -annotate +50+322 "$4" "$2"
}
slide "$K/desktop/wallpapers/oni-dusk.png"   "$B/slide1.png" "Gaming mode, one key away" "Super + Shift + G, or automatic with gamemoderun %%command%% in Steam"
slide "$K/desktop/wallpapers/oni-forest.png" "$B/slide2.png" "Steam, Heroic and Lutris are ready" "Proton, MangoHud and GameMode come installed. Sign in and play."
slide "$K/desktop/wallpapers/oni-night.png"  "$B/slide3.png" "Make it yours" "Appearance: 25 themes, bar styles, fonts, wallpapers and desktop pets"
slide "$K/desktop/wallpapers/oni-ember.png"  "$B/slide4.png" "Super + F1 shows every shortcut" "Super + Z for your apps, Super + , for Settings"

# website
D=$K/docs/assets
mkdir -p "$D/wallpapers"
for f in "$K"/desktop/wallpapers/oni-*.png; do
    magick "$f" -resize 1600x -quality 82 "$D/wallpapers/$(basename "${f%.png}").jpg"
done
cp "$SVG" "$D/logo.svg"
magick -background none -density 400 "$SVG" -resize 64x64 "$D/favicon.png"
banner "$K/desktop/wallpapers/oni-dusk.png" 1200x630 "$D/og.png" 190 64
magick "$D/og.png" -quality 86 "$D/og.jpg" && rm "$D/og.png"
echo "art ok"
