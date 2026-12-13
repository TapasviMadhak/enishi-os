#!/usr/bin/env python3
"""Turn CachyOS's online Calamares installer into the Oni OS installer.

Run as root by calamares-online.sh AFTER it updates cachyos-calamares and copies settings_online.conf,
because that update rewrites /etc/calamares. Safe to run more than once.

  * the Oni desktop (desktop/packages.txt) is a hidden, always-selected netinstall group,
    and the "Desktop" picker page is skipped
  * the package list comes from this ISO, not CachyOS's online list (which has no Oni group)
  * after the bootloader step: copy /usr/share/oni into the new system, run `oni-setup all`
  * Oni branding (name, logo, colors, slideshow) and an oni-<cpu> computer name
"""
import os
import re
import shutil

ETC = "/etc/calamares"
KIT = "/usr/share/oni"
MARK = "# oni-os"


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
- id:       oni_copy
  module:   shellprocess
  config:   shellprocess_oni_copy.conf

- id:       oni_setup
  module:   shellprocess
  config:   shellprocess_oni_setup.conf
""", 1)
    s = re.sub(r"\n\s*- packagechooser@desktop\n", "\n", s)
    anchor = "  - shellprocess@greetd\n"
    assert anchor in s, "settings.conf layout changed: no shellprocess@greetd step"
    s = s.replace(anchor, anchor + "  - shellprocess@oni_copy\n  - shellprocess@oni_setup\n", 1)
    s = re.sub(r"^branding: .*$", "branding: oni", s, flags=re.M)
    return s


def netinstall_conf(s):
    # only the local list: CachyOS's online copy has no Oni group
    return re.sub(r"groupsUrl:\n(\s+- .*\n)+", "groupsUrl:\n - file:///etc/calamares/modules/netinstall.yaml\n", s)


def netinstall_yaml(s):
    if MARK in s:
        return s
    pkgs = [ln.strip() for ln in open(os.path.join(KIT, "packages.txt"))
            if ln.strip() and not ln.lstrip().startswith("#")]
    group = f"""{MARK}
- name: "Oni OS desktop (hidden)"
  description: "Hyprland desktop, Oni apps, Gaming mode and the CachyOS gaming stack"
  hidden: true
  selected: true
  critical: true
  packages:
""" + "".join(f"    - {p}\n" for p in pkgs)
    return s.rstrip("\n") + "\n" + group


SHELL_COPY = f"""# Oni OS: copy the desktop files from the live system into the new one
---
dontChroot: true
timeout: 120
script:
  - "mkdir -p ${{ROOT}}/usr/share"
  - "rm -rf ${{ROOT}}/usr/share/oni"
  - "cp -r {KIT} ${{ROOT}}/usr/share/oni"
  - "install -Dm755 /usr/bin/oni-setup ${{ROOT}}/usr/bin/oni-setup"
i18n:
  name: "Copying the Oni OS desktop..."
"""
SHELL_SETUP = """# Oni OS: system files, services, and the desktop for every user
---
dontChroot: false
timeout: 300
script:
  - "/usr/bin/oni-setup all"
i18n:
  name: "Setting up the Oni OS desktop..."
"""


def branding():
    src, dst = "/usr/share/calamares/branding/cachyos", "/usr/share/calamares/branding/oni"
    if not os.path.isdir(src):
        return
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    for f in ("logo.png", "icon.png", "welcome.png", "slide1.png", "slide2.png", "slide3.png", "slide4.png"):
        p = os.path.join(KIT, "calamares/branding", f)
        if os.path.exists(p):
            shutil.copy(p, os.path.join(dst, f))

    def desc(s):
        s = re.sub(r"^componentName:.*$", "componentName:  oni", s, flags=re.M)
        for key, val in (("productName", "Oni OS"), ("shortProductName", "Oni"),
                         ("versionedName", "Oni OS"), ("shortVersionedName", "Oni"),
                         ("bootloaderEntryName", "Oni")):
            s = re.sub(rf"^(\s*{key}:\s*).*$", rf"\g<1>{val}", s, flags=re.M)
        # an image slideshow needs no QML (and no slideshowAPI)
        s = re.sub(r'^slideshow:.*$', 'slideshow: [ "slide1.png", "slide2.png", "slide3.png", "slide4.png" ]', s, flags=re.M)
        s = re.sub(r'^slideshowAPI:.*\n', '', s, flags=re.M)
        s = re.sub(r'(SidebarBackgroundCurrent:\s*)"#[0-9A-Fa-f]+"', r'\1"#E5383B"', s)
        s = re.sub(r'(SidebarBackground:\s*)"#[0-9A-Fa-f]+"', r'\1"#140C10"', s)
        return s
    edit(os.path.join(dst, "branding.desc"), desc)


def main():
    edit(f"{ETC}/settings.conf", settings)
    edit(f"{ETC}/modules/netinstall.conf", netinstall_conf)
    edit(f"{ETC}/modules/netinstall.yaml", netinstall_yaml)
    with open(f"{ETC}/modules/shellprocess_oni_copy.conf", "w") as f:
        f.write(SHELL_COPY)
    with open(f"{ETC}/modules/shellprocess_oni_setup.conf", "w") as f:
        f.write(SHELL_SETUP)
    edit(f"{ETC}/modules/users.conf", lambda s: re.sub(r'(template:\s*)"cachyos-', r'\1"oni-', s))
    branding()
    print("Oni OS installer ready")


if __name__ == "__main__":
    main()
