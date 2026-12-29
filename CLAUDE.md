# Enishi OS (`enishi-os`)

Enishi OS (縁, *enishi* — red thread of fate in a vermilion *ensō* brush circle) is an open-source Linux distribution built on **CachyOS** + a hand-made **Hyprland** desktop (`uwsm`-managed) with custom GTK4/Python apps and one-key Gaming mode.

- **Repo:** `https://github.com/TapasviMadhak/enishi-os`
- **Author:** Tapasvi Madhak (`tapasvimadhak.works`)
- **License:** GPL-3.0 (code), CC BY 4.0 (wallpapers & logo)

> **CRITICAL — Git / Push Boundary:**
> **`site/` is NOT part of this GitHub repository and must NEVER be committed or pushed here.** Only Enishi OS desktop files, system files, installer/ISO build configs, assets, and tools belong in this repo. The website lives in `site/` locally (ignored by `.gitignore`) and is deployed separately (Vercel → `enishi.tapasvimadhak.works`). See `site/CLAUDE.md` for website context.

---

## Repository Structure

```text
desktop/
  home/                 User desktop (~/.config, ~/.local) copied to /etc/skel and user homes
    .config/hypr/       Lua-based Hyprland config (hyprland.lua, hl.config / hl.bind / hl.dsp.*)
    .config/matugen/    Dynamic color templates (Waybar, Hyprland, Hyprlock, SwayNC, rofi, kitty, GTK, Qt, yazi, btop)
    .local/bin/         CLI/session scripts (desktopctl, wallpaper, gaming-mode, enishi-firstrun, bar-restart, etc.)
    .local/share/
      desktop-studio/   GTK4/libadwaita Python apps: appearance.py, settings.py, desktopctl.py,
                        widgets.py, lockscreen.py, panel.py, launcher.py, welcome.py, pets.py, pixelart.py, jtime.py
                        + native/ (C GTK4 + layer-shell fast-paths: desktop-panel.c, desktop-launcher.c, Makefile)
      hypr-keybinds/    Shortcut editor (keybinds.py, defaults.json) → generates config/keybinds.lua
      wallpaper-engine/ Image/GIF/video wallpaper picker (awww + mpvpaper)
  system/               Root-owned files installed to /
    etc/sudoers.d/50-desktop-admin         Passwordless wheel sudo for /usr/local/bin/desktop-admin only
    etc/systemd/system/                    desktop-admin-restore.service
    usr/lib/enishi/modules.json            Optional modules (gaming, firefox, lts, printing)
    usr/local/bin/desktop-admin            Validated root helper (performance/fans/charge/logind/greeter-sync)
  wallpapers/           Official Enishi wallpapers (enishi-dusk, ember, forest, night, sakura)
  packages.txt          Core desktop packages (official CachyOS/Arch repos only)
  enishi-setup          System/user installer (`system`, `user [NAME]`, `all`)
iso/
  build.sh              Clones pinned CachyOS-Live-ISO into vendor/, overlays Enishi, runs mkarchiso
  pins.txt              Arch Linux Archive package pins (e.g. kpmcore matching Calamares)
  packages-{add,remove,live-skip}.txt
  airootfs/             Live ISO overlay + Calamares patcher (usr/share/enishi/calamares/patch.py)
tools/
  import-from-home.py   Syncs maintainer's ~/.config & ~/.local into desktop/home/
  forked.txt            Hardware-generic files NEVER overwritten by import-from-home.py (port by hand)
  test-iso.sh, vm.py    QEMU/QMP/QGA test VM automation
  make-{logo,ascii-logo,wallpapers}.py
install.sh              In-place installer for an existing CachyOS system
assets/                 README logos (light/dark) and desktop screenshot
```

---

## Key Architecture & Gotchas

### 1. Lua Hyprland Config
- Hyprland uses **Lua** (`~/.config/hypr/hyprland.lua`), NOT classic `.conf` syntax.
- Dispatch commands use Lua expressions, e.g. `hyprctl dispatch 'hl.dsp.focus({ workspace = 4 })'`, NOT `hyprctl dispatch workspace 4`.
- `config/keybinds.lua`, `config/settings.lua`, and `config/gaming.lua` are generated files.

### 2. Boot Login Screen (`noctalia-greeter`) vs Session Lock Screen (`hyprlock`)
- **On boot after shutdown:** `greetd` launches `noctalia-greeter-session` (as user `greeter`), reading `/var/lib/noctalia-greeter/greeter.toml` + `sync.toml` + `wallpaper.png`.
- **When locking inside a session (`SUPER+ALT+L` / `hypridle`):** `hyprlock` reads `~/.config/hypr/hyprlock.conf`, `hyprlock-colors.conf`, and `~/.cache/current_wallpaper`.
- **Automatic sync:** `desktopctl.py` (`sync_greeter()` / `desktopctl greeter`) stages `sync.toml` (all 16 palette roles, theme mode, UI font, lock-screen blur/dim/background) + `wallpaper.png` into `/tmp/enishi-greeter-*` and invokes `sudo -n /usr/local/bin/desktop-admin greeter-sync <dir>`, which delegates to `/usr/bin/noctalia-greeter-apply-appearance`.
- In `wallpaper`'s `apply_theme()`, `$LOCKBG` (`~/.cache/current_wallpaper`) is written atomically via `${LOCKBG}.tmp` and `mv` before calling `desktopctl greeter` to avoid racing with `desktopctl colors --no-greeter`.

### 3. `desktop-admin` & Multi-Hardware Backends
- `desktop/system/usr/local/bin/desktop-admin` auto-detects backends: `msi-gf63` → `msi-ec` → ACPI `platform_profile` → `power-profiles-daemon`.
- Because `50-desktop-admin` grants passwordless root execution to `%wheel`, **every subcommand and argument must be strictly validated** (allowlisted actions, numeric ranges, regexes, path & ownership checks).
- Note: On the maintainer's laptop (MSI GF63 Thin 11SC), `/usr/local/bin/desktop-admin` may be a local GF63-specific variant — check `diff` before overwriting the live system binary.

### 4. Maintainer Workflow (Live PC ↔ Repo)
- Many files under `desktop/home/` mirror `~/.config/` and `~/.local/` on the maintainer's PC.
- When fixing desktop bugs, check whether changes need to be applied to **both** the live system (`~/.local/...`, `/usr/local/bin/...`) and `desktop/`.
- Files listed in `tools/forked.txt` are genericized for public release and are skipped by `tools/import-from-home.py` — port changes to them manually.

### 5. ISO Build Constraints
- **File name MUST start with `cachyos-`** (`cachyos-enishi-os-<date>-x86_64.iso`) so **hop** (USB-less Windows dual-boot) recognizes it as a CachyOS ISO.
- **Size MUST stay under 2 GiB** for single-file GitHub Releases (single `linux-cachyos` kernel on live image, `NoExtract` rules, Japanese Source Han Sans instead of `noto-fonts-cjk`).
- `iso/build.sh` verifies all Calamares shared libraries with `readelf` against `iso/pins.txt` (`kpmcore` ABI match).
- **Do not run `./iso/build.sh`** unless explicitly requested — ISO builds take 15–40 minutes and download ~3 GB.
- **Local builds removed:** Build artifacts in `~/Projects` (such as `build/` and `out/`) have been removed to save disk space; do not assume pre-built ISOs or `build/` caches exist locally.

### 7. Performance Fast-Paths (Native C Panels/Launcher + `GSK_RENDERER=cairo`)
- All lightweight GTK4 wrappers (`panel`, `launcher`, `settings-app`, `appearance`, `keybinds`, `wallpaper-engine`, `welcome`, `game-setup`, `widgets`) default to `GSK_RENDERER=${GSK_RENDERER:-cairo}` to avoid ~1.1–1.3 s GL/Vulkan shader cold-start on hybrid GPU laptops and cut RAM usage.
- `desktop/home/.local/share/desktop-studio/native/` holds portable (`-O2`, no `-march=native`) C GTK4 + `gtk4-layer-shell` implementations of **all 6 bar panels** (`desktop-panel.c`) and the **app grid** (`desktop-launcher.c`).
  - Hardware-generic: `desktop-panel.c` and `panel.py` scan `/sys/class/hwmon` (`coretemp`, `k10temp`, `zenpower`, `cpu_thermal`) and any `Battery` under `/sys/class/power_supply/`, read `/proc` + `statvfs` directly, and talk to `PowerProfiles`/BlueZ over in-process D-Bus.
  - Both avoid `Papirus-Dark`'s ~210–232 ms first icon-theme parse: `desktop-panel.c` uses a CSS pill `GtkToggleButton` instead of `GtkSwitch`, and `desktop-launcher.c` uses `GtkEntry` + lazy options popover + pre-rasterized 96×96 PNG cache (`~/.cache/desktop-studio/launcher-icons/`).
  - Compiled binaries are gitignored. `desktop/enishi-setup` builds and installs them (`PREFIX=/usr/local/bin` in `system`, or `$home/.local/bin` in `user`) whenever `gcc`, `make`, and `pkg-config` are available.
  - `desktop/packages.txt` includes `json-glib`, `gcc`, `make`, and `pkgconf`; `gcc` and `make` are listed in `iso/packages-live-skip.txt` to keep the live ISO under 2 GiB (live session uses the optimized Python fallback).
  - `panel` and `launcher` wrappers check `~/.local/bin/` and `$PATH` (`/usr/local/bin/`), and support `PANEL_PYTHON=1` / `LAUNCHER_PYTHON=1` fallback. Both C binaries call `unsetenv("LD_PRELOAD")` before spawning child apps.
- `appearance.py` lazy-builds inactive tabs; `wallpaper_engine.py` lazy-builds Discover/Settings and generates thumbnails with 4 threads; `power-watch` caches `settings.json` by mtime (keeping its generic `BATS`/`ADAPTERS`/`ac_online()` logic from `tools/forked.txt`).

### 8. Desktop Pets Relation to Overpaws
- `desktop/home/.local/share/desktop-studio/pets.py` + `pixelart.py` are Enishi's built-in Hyprland layer-shell pets (Coco, Mochi, Yuzu).
- The standalone multi-distro project lives in `../overpaws/` (`https://github.com/TapasviMadhak/overpaws`). Keep art/behavior improvements in mind across both when relevant.
