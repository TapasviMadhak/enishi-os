#!/usr/bin/env bash
# Draw the artwork from the logo and wallpapers: installer branding, GRUB + syslinux splash, README logo.
# (Run tools/make-wallpapers.py first if the wallpapers changed.)
set -euo pipefail
K=$(cd "$(dirname "$0")/.." && pwd)
SVG=$K/desktop/system/usr/share/icons/hicolor/scalable/apps/enishi.svg
FONT=/usr/share/fonts/inter/InterVariable.ttf
BOLD=$(mktemp --suffix=.ttf)   # ImageMagick can't pick a weight in a variable font: cut a static one
trap 'rm -f "$BOLD"' EXIT
python3 -m fontTools.varLib.instancer -q -o "$BOLD" "$FONT" wght=800
B=$K/iso/airootfs/usr/share/enishi/calamares/branding
A=$K/iso/art
mkdir -p "$B" "$A"
banner() {   # banner <wallpaper> <WxH> <out> <logo px> <title pt>
    local w=${2%x*} h=${2#*x}
    magick "$1" -resize "$2^" -gravity center -extent "$2" \
        \( -background none -density 400 "$SVG" -resize "$4x$4" \) -gravity center -geometry +0-$((h/9)) -composite -density 72 \
        -font "$BOLD" -fill white -pointsize "$5" -gravity center -annotate +0+$((h/7)) "Enishi OS" \
        -font "$FONT" -fill '#FFE6B8' -pointsize $(( $5 * 2 / 5 )) -annotate +0+$((h/7 + $5)) "CachyOS · Hyprland · Gaming mode" \
        "$3"
}
magick -background none -density 400 "$SVG" -resize 64x64 "$B/logo.png"
magick -background none -density 400 "$SVG" -resize 128x128 "$B/icon.png"
banner "$K/desktop/wallpapers/enishi-dusk.png" 900x516 "$B/welcome.png" 150 44
banner "$K/desktop/wallpapers/enishi-ember.png" 1920x1080 "$A/grub-splash.png" 260 84
banner "$K/desktop/wallpapers/enishi-ember.png" 640x480 "$A/syslinux-splash.png" 110 30
# installer slideshow (plain PNGs: CachyOS's JPEG XL slides need a Qt plugin the live image doesn't have)
slide() {   # slide <wallpaper> <out> <title> <text>
    # Calamares shows slides at their own size: 840x420 fits the installer on a 1366x768 screen
    magick "$1" -resize "840x420^" -gravity center -extent 840x420 \
        -fill '#0F0A0BB0' -draw "rectangle 0,231 840,420" \
        -font "$BOLD" -fill white -pointsize 38 -gravity northwest -annotate +48+262 "$3" \
        -font "$FONT" -fill '#FFE2C4' -pointsize 19 -annotate +50+322 "$4" \
        -fill '#E5383BE6' -draw "rectangle 0,0 840,40" \
        -font "$BOLD" -fill white -pointsize 17 -gravity north -annotate +0+9 \
        "This may look stuck, but wait: it will be worth it." "$2"
}
slide "$K/desktop/wallpapers/enishi-sakura.png" "$B/slide0.png" "Downloading the newest Enishi" "Every package comes fresh from the internet, so this takes a while on a slow\nconnection. Keep the computer plugged in and online, and let it run."
slide "$K/desktop/wallpapers/enishi-dusk.png"   "$B/slide1.png" "Gaming mode, one key away" "Super + Shift + G, or automatic with gamemoderun %%command%% in Steam"
slide "$K/desktop/wallpapers/enishi-forest.png" "$B/slide2.png" "Gaming, whenever you want it" "Steam, Lutris, Heroic and Proton are one click away in the Welcome app\n(or tick Gaming on the Packages page). Gaming mode is already built in."
slide "$K/desktop/wallpapers/enishi-night.png"  "$B/slide3.png" "Make it yours" "Appearance: 25 themes, bar styles, fonts, wallpapers and desktop pets"
slide "$K/desktop/wallpapers/enishi-ember.png"  "$B/slide4.png" "Super + F1 shows every shortcut" "Super + Z for your apps, Super + , for Settings"

# logo for the README: ivory kanji for GitHub's dark mode, ink kanji for light mode
python3 "$K/tools/make-logo.py" plain "$K/assets/logo-dark.svg"
python3 "$K/tools/make-logo.py" ink "$K/assets/logo-light.svg"
echo "art ok"
