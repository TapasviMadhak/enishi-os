#!/usr/bin/env python3
"""Turn CachyOS's online Calamares installer into the Enishi OS installer.

Run as root by calamares-online.sh AFTER it updates cachyos-calamares and copies settings_online.conf,
because that update rewrites /etc/calamares. Safe to run more than once.

  * the Enishi desktop (desktop/packages.txt) is a hidden, always-selected netinstall group,
    and the "Desktop" picker page is skipped
  * optional modules (/usr/lib/enishi/modules.json: Gaming, the backup LTS kernel) are listed first on
    the Packages page, switched off, and so are Firefox and the rest: a lighter, faster install
  * the package list comes from this ISO, not CachyOS's online list (which has no Enishi group)
  * after the bootloader step: copy /usr/share/enishi into the new system, run `enishi-setup all`
  * Enishi branding (name, logo, colors, slideshow) and an enishi-<cpu> computer name
"""
import json
import os
import re
import shutil

ETC = "/etc/calamares"
KIT = "/usr/share/enishi"
MARK = "# enishi-os"
MODULES = "/usr/lib/enishi/modules.json"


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
- id:       enishi_copy
  module:   shellprocess
  config:   shellprocess_enishi_copy.conf

- id:       enishi_setup
  module:   shellprocess
  config:   shellprocess_enishi_setup.conf
""", 1)
    s = re.sub(r"\n\s*- packagechooser@desktop\n", "\n", s)
    anchor = "  - shellprocess@greetd\n"
    assert anchor in s, "settings.conf layout changed: no shellprocess@greetd step"
    s = s.replace(anchor, anchor + "  - shellprocess@enishi_copy\n  - shellprocess@enishi_setup\n", 1)
    s = re.sub(r"^branding: .*$", "branding: enishi", s, flags=re.M)
    return s


def netinstall_conf(s):
    # only the local list: CachyOS's online copy has no Enishi group
    return re.sub(r"groupsUrl:\n(\s+- .*\n)+", "groupsUrl:\n - file:///etc/calamares/modules/netinstall.yaml\n", s)


def netinstall_yaml(s):
    if s.startswith(MARK):
        return s
    s = s.split(MARK)[0]                     # an older Enishi patch appended its group at the end
    import yaml
    groups = yaml.safe_load(s)
    mods = json.load(open(MODULES)) if os.path.exists(MODULES) else []
    optional = {p for m in mods for p in m["packages"]}
    for g in groups:
        name = g.get("name", "")
        if name == "CachyOS kernels (hidden)":          # the LTS kernel becomes the "Backup kernel" choice
            g["packages"] = [p for p in g["packages"] if p not in optional]
        elif name.startswith("Firefox"):                # Brave is the browser; Firefox is one tick away
            g["selected"] = False
            g["description"] = "A second web browser: Brave is already included"
    front = [{
        "name": f"{m['name']}: {m['summary']}" if m["id"] == "gaming" else m["name"],
        "description": f"{m['summary']}. {m['size'].capitalize()} to download: leave it off to install "
                       f"faster, and add it any time later from the Welcome app.",
        "hidden": False, "selected": False, "critical": False,
        "packages": m["packages"],
    } for m in mods if m.get("installer")]
    pkgs = [ln.strip() for ln in open(os.path.join(KIT, "packages.txt"))
            if ln.strip() and not ln.lstrip().startswith("#")]
    desktop = {
        "name": "Enishi OS desktop (hidden)",
        "description": "Hyprland desktop, Enishi apps and Gaming mode",
        "hidden": True, "selected": True, "critical": True,
        "packages": pkgs,
    }
    return MARK + "\n" + yaml.safe_dump(front + groups + [desktop], sort_keys=False, allow_unicode=True, width=200)


SHELL_COPY = f"""# Enishi OS: copy the desktop files from the live system into the new one
---
dontChroot: true
timeout: 120
script:
  - "mkdir -p ${{ROOT}}/usr/share"
  - "rm -rf ${{ROOT}}/usr/share/enishi"
  - "cp -r {KIT} ${{ROOT}}/usr/share/enishi"
  - "install -Dm755 /usr/bin/enishi-setup ${{ROOT}}/usr/bin/enishi-setup"
i18n:
  name: "Copying the Enishi OS desktop..."
"""
SHELL_SETUP = """# Enishi OS: system files, services, and the desktop for every user
---
dontChroot: false
timeout: 300
script:
  - "/usr/bin/enishi-setup all"
i18n:
  name: "Setting up the Enishi OS desktop..."
"""


def initialize_pacman(s):
    """After CachyOS's rate-mirrors (which orders mirrors by response time), measure real download speed
    and keep the fastest: one slow mirror must not turn the install into an hour."""
    if "enishi-rank-mirrors" in s:
        return s
    anchor = re.search(r' - command: "bash /etc/calamares/scripts/update-mirrorlist"\n(   .*\n)*', s)
    assert anchor, "shellprocess_initialize_pacman.conf layout changed: no update-mirrorlist step"
    step = (' - command: "bash /usr/local/bin/enishi-rank-mirrors"\n'
            '   timeout: 300\n'
            '   verbose: true\n')
    return s[:anchor.end()] + step + s[anchor.end():]


def branding():
    src, dst = "/usr/share/calamares/branding/cachyos", "/usr/share/calamares/branding/enishi"
    if not os.path.isdir(src):
        return
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    for f in ("logo.png", "icon.png", "welcome.png", "slide0.png", "slide1.png", "slide2.png", "slide3.png", "slide4.png"):
        p = os.path.join(KIT, "calamares/branding", f)
        if os.path.exists(p):
            shutil.copy(p, os.path.join(dst, f))

    def desc(s):
        s = re.sub(r"^componentName:.*$", "componentName:  enishi", s, flags=re.M)
        for key, val in (("productName", "Enishi OS"), ("shortProductName", "Enishi"),
                         ("versionedName", "Enishi OS"), ("shortVersionedName", "Enishi"),
                         ("bootloaderEntryName", "Enishi")):
            s = re.sub(rf"^(\s*{key}:\s*).*$", rf"\g<1>{val}", s, flags=re.M)
        # an image slideshow needs no QML (and no slideshowAPI)
        s = re.sub(r'^slideshow:.*$', 'slideshow: [ "slide0.png", "slide1.png", "slide2.png", "slide3.png", "slide4.png" ]', s, flags=re.M)
        s = re.sub(r'^slideshowAPI:.*\n', '', s, flags=re.M)
        s = re.sub(r'(SidebarBackgroundCurrent:\s*)"#[0-9A-Fa-f]+"', r'\1"#E5383B"', s)
        s = re.sub(r'(SidebarBackground:\s*)"#[0-9A-Fa-f]+"', r'\1"#140C10"', s)
        return s
    edit(os.path.join(dst, "branding.desc"), desc)


def main():
    edit(f"{ETC}/settings.conf", settings)
    edit(f"{ETC}/modules/netinstall.conf", netinstall_conf)
    edit(f"{ETC}/modules/netinstall.yaml", netinstall_yaml)
    with open(f"{ETC}/modules/shellprocess_enishi_copy.conf", "w") as f:
        f.write(SHELL_COPY)
    with open(f"{ETC}/modules/shellprocess_enishi_setup.conf", "w") as f:
        f.write(SHELL_SETUP)
    edit(f"{ETC}/modules/shellprocess_initialize_pacman.conf", initialize_pacman)
    edit(f"{ETC}/modules/users.conf", lambda s: re.sub(r'(template:\s*)"cachyos-', r'\1"enishi-', s))
    branding()
    print("Enishi OS installer ready")


if __name__ == "__main__":
    main()
