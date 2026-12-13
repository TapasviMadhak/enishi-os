#!/usr/bin/env python3
"""Turn CachyOS's online Calamares installer into the Kitsune OS installer.

Run as root by calamares-online.sh AFTER it updates cachyos-calamares and copies settings_online.conf,
because that update rewrites /etc/calamares. Safe to run more than once.

  * the Kitsune desktop (desktop/packages.txt) is a hidden, always-selected netinstall group,
    and the "Desktop" picker page is skipped
  * the package list comes from this ISO, not CachyOS's online list (which has no Kitsune group)
  * after the bootloader step: copy /usr/share/kitsune into the new system, run `kitsune-setup all`
  * Kitsune branding (name, logo, colors); CachyOS's slideshow stays
"""
import os
import re
import shutil

ETC = "/etc/calamares"
KIT = "/usr/share/kitsune"
MARK = "# kitsune-os"


def edit(path, fn):
    with open(path) as f:
        s = f.read()
    new = fn(s)
    if new != s:
        with open(path, "w") as f:
            f.write(new)


def settings(s):
    if MARK in s:
        return s
    s = s.replace("instances:\n", f"""instances:
{MARK}
- id:       kitsune_copy
  module:   shellprocess
  config:   shellprocess_kitsune_copy.conf

- id:       kitsune_setup
  module:   shellprocess
  config:   shellprocess_kitsune_setup.conf
""", 1)
    s = re.sub(r"\n\s*- packagechooser@desktop\n", "\n", s)
    anchor = "  - shellprocess@greetd\n"
    assert anchor in s, "settings.conf layout changed: no shellprocess@greetd step"
    s = s.replace(anchor, anchor + "  - shellprocess@kitsune_copy\n  - shellprocess@kitsune_setup\n", 1)
    s = re.sub(r"^branding: .*$", "branding: kitsune", s, flags=re.M)
    return s


def netinstall_conf(s):
    # only the local list: CachyOS's online copy has no Kitsune group
    return re.sub(r"groupsUrl:\n(\s+- .*\n)+", "groupsUrl:\n - file:///etc/calamares/modules/netinstall.yaml\n", s)


def netinstall_yaml(s):
    if MARK in s:
        return s
    pkgs = [ln.strip() for ln in open(os.path.join(KIT, "packages.txt"))
            if ln.strip() and not ln.lstrip().startswith("#")]
    group = f"""{MARK}
- name: "Kitsune OS desktop (hidden)"
  description: "Hyprland desktop, Kitsune apps, Gaming mode and the CachyOS gaming stack"
  hidden: true
  selected: true
  critical: true
  packages:
""" + "".join(f"    - {p}\n" for p in pkgs)
    return s.rstrip("\n") + "\n" + group


SHELL_COPY = f"""# Kitsune OS: copy the desktop files from the live system into the new one
---
dontChroot: true
timeout: 120
script:
  - "mkdir -p @@ROOT@@/usr/share"
  - "rm -rf @@ROOT@@/usr/share/kitsune"
  - "cp -r {KIT} @@ROOT@@/usr/share/kitsune"
  - "install -Dm755 /usr/bin/kitsune-setup @@ROOT@@/usr/bin/kitsune-setup"
i18n:
  name: "Copying the Kitsune OS desktop..."
"""
SHELL_SETUP = """# Kitsune OS: system files, services, and the desktop for every user
---
dontChroot: false
timeout: 300
script:
  - "/usr/bin/kitsune-setup all"
i18n:
  name: "Setting up the Kitsune OS desktop..."
"""


def branding():
    src, dst = "/usr/share/calamares/branding/cachyos", "/usr/share/calamares/branding/kitsune"
    if not os.path.isdir(src):
        return
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    for f in ("logo.png", "icon.png", "welcome.png"):
        p = os.path.join(KIT, "calamares/branding", f)
        if os.path.exists(p):
            shutil.copy(p, os.path.join(dst, f))

    def desc(s):
        s = re.sub(r"^componentName:.*$", "componentName:  kitsune", s, flags=re.M)
        for key, val in (("productName", "Kitsune OS"), ("shortProductName", "Kitsune"),
                         ("versionedName", "Kitsune OS"), ("shortVersionedName", "Kitsune"),
                         ("bootloaderEntryName", "Kitsune")):
            s = re.sub(rf"^(\s*{key}:\s*).*$", rf"\g<1>{val}", s, flags=re.M)
        s = re.sub(r'(SidebarBackgroundCurrent:\s*)"#[0-9A-Fa-f]+"', r'\1"#FF8A3D"', s)
        s = re.sub(r'(SidebarBackground:\s*)"#[0-9A-Fa-f]+"', r'\1"#1A0E1F"', s)
        return s
    edit(os.path.join(dst, "branding.desc"), desc)


def main():
    edit(f"{ETC}/settings.conf", settings)
    edit(f"{ETC}/modules/netinstall.conf", netinstall_conf)
    edit(f"{ETC}/modules/netinstall.yaml", netinstall_yaml)
    with open(f"{ETC}/modules/shellprocess_kitsune_copy.conf", "w") as f:
        f.write(SHELL_COPY)
    with open(f"{ETC}/modules/shellprocess_kitsune_setup.conf", "w") as f:
        f.write(SHELL_SETUP)
    branding()
    print("Kitsune OS installer ready")


if __name__ == "__main__":
    main()
