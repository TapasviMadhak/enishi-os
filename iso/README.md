# Building the Enishi OS ISO

```bash
sudo pacman -S --needed archiso git
./iso/build.sh                       # → out/cachyos-enishi-os-<date>-x86_64.iso + .sha256
```

`build.sh` clones CachyOS's official [live ISO profile](https://github.com/CachyOS/CachyOS-Live-ISO)
at a pinned commit into `vendor/`, copies it to `build/profile`, applies the Enishi overlay and runs
`mkarchiso`. Nothing in `vendor/` is edited. Needs about 20 GB free in `build/`, which you can delete afterwards.

| File | What it does |
|---|---|
| `packages-remove.txt` | taken out of CachyOS's live list (the KDE live session and a few big tools) |
| `packages-add.txt` | extra packages for the live system |
| `packages-live-skip.txt` | in `desktop/packages.txt` but not on the ISO (Steam & co.): the installer downloads them |
| `airootfs/` | live-only files: greetd autologin into Hyprland, the welcome window, the installer launcher and `usr/share/enishi/calamares/patch.py` |
| `art/`, `make-art.sh` | GRUB/syslinux splash and installer artwork, drawn from the logo and wallpapers |

## How the installer works

The live system keeps CachyOS's **online** Calamares installer: it downloads current packages, so an
install is never older than the repositories. `calamares-online.sh` updates Calamares, then runs
`patch.py`, which:

1. adds a hidden, always-selected **Enishi OS desktop** package group (from `desktop/packages.txt`) and skips the Desktop picker;
2. uses only the ISO's own package list (CachyOS's online list has no Enishi group);
3. after the bootloader step copies `/usr/share/enishi` into the new system and runs `enishi-setup all`
   (system files, services, `/etc/skel`, and the desktop for the new user);
4. switches the branding to Enishi (name, logo, colors, boot entry `Enishi`).

## Why the file name starts with `cachyos-`

[hop](https://github.com/Arjun-Ingole/hop) installs Linux next to Windows without a USB stick. For an ISO
you bring, it decides how to boot it **from the file name** (`engine/Catalog.ps1`, `Get-KnownIso`):
`cachyos-*` gets CachyOS's boot handling (it rewrites `archisosearchuuid=` in `boot/grub/grub.cfg` to
its own partition label). The Enishi ISO keeps CachyOS's layout (`arch/`, `airootfs.sfs`, GRUB config),
so that handling works unchanged. Any other name would be treated as an Ubuntu ISO and fail to start.

## Size

GitHub release files must be under 2 GiB. `build.sh` warns when the ISO is bigger. To keep it small, the live
image (not the installed system) leaves out:

- the LTS kernel: every boot entry uses `linux-cachyos`; an install can still choose any kernel
- the NVIDIA driver: the live session runs on nouveau, and the installer adds the right driver with `chwd`
- docs, man pages, translations other than English, and the Bibata cursor variants the desktop doesn't use
  (`NoExtract` in the build's pacman.conf), plus `gcc` and the CachyOS wallpaper pack
- `noto-fonts-cjk` (300 MB): the live session uses the 30 MB Japanese Source Han Sans instead

To shrink it further, add packages to `packages-remove.txt` or `packages-live-skip.txt`.

## Installer libraries

The installer (CachyOS's Calamares) is updated from the repos when it starts, and it must match the
`kpmcore` library in the image. When Arch updates kpmcore before CachyOS rebuilds Calamares, `iso/pins.txt`
takes the matching kpmcore from the Arch Linux Archive, and `build.sh` refuses to finish if any library the
installer needs is missing. `calamares-online.sh` also updates kpmcore on the live system when Calamares
was rebuilt first.
