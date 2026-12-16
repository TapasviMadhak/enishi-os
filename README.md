<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" width="128" alt="Enishi OS logo: the kanji 縁 inside a red brush circle">
  </picture>
</p>

<h1 align="center">Enishi OS</h1>

<p align="center">
  <b>CachyOS speed · a hand-made Hyprland desktop · one-key Gaming mode on any PC</b><br>
  Free and open source. <a href="https://enishi.tapasvimadhak.works">Website</a> · <a href="https://github.com/TapasviMadhak/enishi-os/releases/latest">Download</a>
</p>

<p align="center"><img src="assets/screenshots/desktop.jpg" width="820" alt="The Enishi OS desktop with widgets, dynamic colors and desktop pets"></p>

<p align="center">
  <img src="assets/screenshots/pixel-world.jpg" width="405" alt="Enishi OS — Pixel World with Washi paper widgets">
  <img src="assets/screenshots/kanagawa-wave.jpg" width="405" alt="Enishi OS — Great Wave with Kanagawa theme and Kanji clock"><br>
  <img src="assets/screenshots/rainy-market.jpg" width="405" alt="Enishi OS — Live Rainy Market video wallpaper with side rail">
  <img src="assets/screenshots/ferrari-rain.jpg" width="405" alt="Enishi OS — Live Ferrari rain wallpaper with Red August theme">
</p>

Enishi OS is **CachyOS** with a ready-made desktop on top. CachyOS is an
Arch-based system with kernels and packages tuned for speed, and its gaming stack (Steam, Proton,
Lutris, Heroic) is one click away, so **gaming just works**. Enishi adds a polished Hyprland desktop with
its own apps, so you don't have to spend a weekend writing config files.

Enishi installs light: Gaming, Firefox, a backup kernel and printing are **optional modules**. Tick them
on the installer's Packages page, or add them later with one click in the **Welcome** app (`SUPER+Z` → Welcome).
Gaming mode itself is always there.

**The name.** 縁 (*enishi*) is the Japanese word for the bond of fate that ties people's lives
together: the people you were meant to meet. It is often pictured as the *red thread of fate*
(赤い糸), which is where the red brush circle around the kanji comes from. The circle itself is an
*ensō* (円相), the single brush stroke of Zen that stands for wholeness.

## What you get

| | |
|---|---|
| 🎮 **Gaming mode** (`SUPER+SHIFT+G`) | Fastest performance profile, no animations/blur, Do Not Disturb, paused video wallpaper, screen never sleeps. Turns itself on for any game started with `gamemoderun %command%` and off when it quits. |
| 🕹 **EZ Game Setup** (`game-setup`) | Native GTK4 installer & library manager for Windows game `setup.exe` installers (including **FitGirl Repack** & **DODI Repack**). Automates Wine prefix setup, detects the installed game `.exe` and Steam AppID, configures `umu-run` + Proton + hybrid NVIDIA offload, and creates both a terminal command (`~/.local/bin/<game>`) and an App Grid shortcut with automatic Gaming mode & workspace switching. |
| 🐾 **Desktop pets ([Overpaws](https://github.com/TapasviMadhak/overpaws))** | Built-in pixel-art companions (**Coco**, **Mochi**, and **Yuzu**) in *Appearance → Pets* — one tiny Python process (~60 MB RAM, 1–2% CPU) that follows your cursor, naps, plays fetch, and hides automatically in Gaming mode. Also available standalone for any Linux distro at [TapasviMadhak/overpaws](https://github.com/TapasviMadhak/overpaws). |
| 🖼 **Wallpaper Engine** (`SUPER+SHIFT+W`) | Browse, search, and download static 4K & live video wallpapers right inside the app from multiple free sources (Wallhaven, DesktopHut, MotionBGs, Yande.re, Wikimedia), with multi-select bulk delete and automatic desktop re-theming. |
| 🔋 **Performance + battery** | Silent / Balanced / Performance / Gaming modes and a battery charge limit (stop at 80 % for a longer battery life), in Settings → Performance and Power. |
| ⛩ **Enishi apps** | Settings, Appearance studio (themes, bar styles, fonts, desktop widgets, lock screen layouts), app grid, bar panels (media, sound, Wi-Fi, Bluetooth, calendar, system), Wallpaper Engine, EZ Game Setup, shortcut editor, and desktop pets. |
| 🕰 **Widgets + lock screen** | Clock (stacked, digital, analog, rings, words, kanji 九時半…), system and gaming stats, now playing, weather, calendar and a sticky note, in 7 styles from glass to washi paper. They only show on an empty desktop, never over your apps. The lock screen has 5 layouts (Centered, Poster, Kanji, Card, Minimal) with automatic greeter & wallpaper sync. |
| 🎨 **Dynamic colors** | The whole desktop recolors itself from your wallpaper (matugen), or pick one of 25 themes. |
| ⚡ **CachyOS underneath** | BORE-scheduler kernels, x86-64-v3/v4 optimized packages, proton-cachyos, NVIDIA drivers set up by the installer. |

### Hardware support for Gaming mode and charging

Enishi detects your hardware on its own and uses the best control it finds:

| Your computer | Performance modes | Max fans (Cooler Boost) | CPU power limits | Charge limit |
|---|:-:|:-:|:-:|:-:|
| **MSI GF63 Thin 11SC / 11UC** (the laptop Enishi was built on) | ✅ EC shift modes, like MSI Center | ✅ | ✅ tuned 39 W / 45 W | ✅ |
| Other **MSI** laptops with the `msi-ec` driver | ✅ eco / comfort / sport / turbo | ✅ | – | ✅ |
| Lenovo, ThinkPad, ASUS, HP, Dell, Acer, Framework… (ACPI platform profile) | ✅ firmware profiles | – | – | ✅ where the battery supports it* |
| Any other PC, desktops included | ✅ power-profiles-daemon | – | – | – |

\* `charge_control_end_threshold` (ThinkPad, ASUS, MSI, Huawei, Samsung, many others) or Lenovo IdeaPad conservation mode.

Gaming mode's desktop part (no animations, Do Not Disturb, paused wallpaper, GameMode hook) works everywhere.
On laptops with an Intel/AMD + NVIDIA pair, Enishi also starts Steam, Heroic, Lutris and Faugus games on the NVIDIA GPU automatically.

## Install

You need a 64-bit PC with UEFI, 4 GB of RAM (8+ for games), 30 GB of disk and an internet connection while installing.

### Option A: next to Windows, no USB stick (hop)

[hop](https://github.com/Arjun-Ingole/hop) is a small Windows app that makes room on your disk and starts a Linux installer for you.

1. Download the Enishi ISO from [Releases](https://github.com/TapasviMadhak/enishi-os/releases/latest). **Keep its file name** (`cachyos-enishi-os-…iso`): hop recognises it by the name, and Enishi boots exactly like CachyOS.
2. In Windows, download and open [hop.exe](https://github.com/Arjun-Ingole/hop/releases/latest/download/hop.exe) (SmartScreen: *More info → Run anyway*).
3. Choose **Use an ISO you already have**, pick the Enishi ISO, drag the slider to give Enishi at least 30 GB, click **Install** and restart.
4. Turn **Secure Boot off** in your firmware settings if hop asks (CachyOS doesn't support it yet).
5. Enishi starts live. Click **Install Enishi OS**. On **Bootloader** pick **GRUB**; on **Partitions** pick **Manual partitioning**, use the free space hop made for `/` (ext4) and Windows' EFI partition for `/boot/efi` (don't format it). Fill in your name and password, then **Install**. (Want Steam & co. right away? Tick **Gaming** on the **Packages** page.)

Back in Windows you can **Undo** with hop to give the space back.

### Option B: from a USB stick

Write the ISO to a USB stick with [Ventoy](https://www.ventoy.net), [Rufus](https://rufus.ie) (DD mode), Fedora Media Writer or `dd`, boot from it, and click **Install Enishi OS**.

### Option C: already on CachyOS

```bash
git clone https://github.com/TapasviMadhak/enishi-os
cd enishi-os
./install.sh            # --games to add Steam & co. now, --greeter for the Enishi login screen
```

Then log out and pick **Hyprland (uwsm-managed)** on the login screen. Your old configs are backed up to `~/.enishi-backup-<date>/`.

## First steps

| Keys | |
|---|---|
| `SUPER+Z` | app grid |
| `SUPER+Space` | search |
| `SUPER+Enter` | terminal |
| `SUPER+,` | Settings |
| `SUPER+SHIFT+T` | Appearance (themes, bar, fonts, pets) |
| `SUPER+SHIFT+W` | wallpapers |
| `SUPER+SHIFT+G` | Gaming mode |
| `SUPER+G` / `SUPER+I` | Steam / Heroic (with the Gaming module) |
| `SUPER+F1` | every shortcut (and change them) |

For games: add the **Gaming** module in Welcome, then Steam → game → Properties → Launch options → `gamemoderun mangohud %command%` (Gaming mode + FPS overlay, `Right Shift+F12` toggles it).

## Build it yourself

```bash
sudo pacman -S --needed archiso git
./iso/build.sh          # → out/cachyos-enishi-os-<date>-x86_64.iso
```

How it fits together:

```
desktop/home/        the desktop: ~/.config and ~/.local of an Enishi user
desktop/system/      root parts: desktop-admin (performance/fan/charge helper), sudoers rule, services
desktop/packages.txt everything the desktop needs (official CachyOS/Arch repos only)
desktop/enishi-setup  installs the above (used by install.sh, the ISO and the installer)
iso/                 the ISO: CachyOS's archiso profile (pinned) + Enishi overlay + installer patch
assets/              logo and screenshots for this page
tools/               wallpaper generator, import script for the maintainer's own desktop
```

## Credits and license

- Built on [CachyOS](https://cachyos.org) and its [live ISO profile](https://github.com/CachyOS/CachyOS-Live-ISO) (GPL-3.0). Enishi OS is an independent community project, **not affiliated with or endorsed by CachyOS**.
- MSI embedded-controller register map from the [msi-ec](https://github.com/BeardOverflow/msi-ec) project.
- Dual boot without a USB stick thanks to [hop](https://github.com/Arjun-Ingole/hop).
- [Hyprland](https://hypr.land), Waybar, SwayNC, rofi, matugen, awww, mpvpaper and many more.
- Enishi OS code: GPL-3.0 (see `LICENSE`). Wallpapers and logo: CC BY 4.0, © Tapasvi Madhak.

## Contributing & About

Enishi OS is an open-source project built in my free time — please feel free to contribute, open pull requests, and [report any issues](https://github.com/TapasviMadhak/enishi-os/issues) you may find!

See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md) for community and security guidelines.

Made by **Tapasvi Madhak**: [tapasvimadhak.works](https://tapasvimadhak.works) · [GitHub](https://github.com/TapasviMadhak)
