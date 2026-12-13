#!/usr/bin/env python3
"""Copy the maintainer's live desktop (~/.config, ~/.local) into desktop/home/, minus personal data.

    python3 tools/import-from-home.py            copy + clean
    python3 tools/import-from-home.py --dry-run  only list what would change

Files listed in tools/forked.txt were rewritten for the public release (generic hardware
support, no personal paths). They are never overwritten here: port changes to them by hand.
"""
import fnmatch
import os
import re
import shutil
import sys

HOME = os.path.expanduser("~")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = os.path.join(REPO, "desktop", "home")
DRY = "--dry-run" in sys.argv

# (source relative to $HOME, glob patterns to skip inside it)
INCLUDE = [
    (".local/share/desktop-studio", ["__pycache__", "*.bak*", "launcher-usage.json"]),
    (".local/share/hypr-keybinds", ["__pycache__"]),
    (".local/share/wallpaper-engine", ["__pycache__"]),
    (".config/hypr", ["hypridle.conf", "config/gaming.lua", "config/settings.lua", "config/keybinds.lua"]),
    (".config/desktop-studio", ["settings.json"]),   # Settings app defaults apply instead
    (".config/wallpaper-engine", []),
    (".config/swaync", []),
    (".config/rofi", []),
    (".config/kitty", []),
    (".config/fish/config.fish", []),
    (".config/starship.toml", []),
    (".config/matugen", []),
    (".config/MangoHud", []),
    (".config/gtk-3.0/settings.ini", []),
    (".config/gtk-4.0/settings.ini", []),
    (".config/qt6ct/qt6ct.conf", []),
    (".config/uwsm/env", []),
    (".config/yazi", []),
    (".config/btop/btop.conf", []),
    (".config/autostart", []),
    (".config/systemd/user/power-watch.service", []),
    (".config/systemd/user/wallpaper-slideshow.service", []),
    (".config/systemd/user/wallpaper-slideshow.timer", []),
]
BIN_SKIP = {"gh", "watchdogs", "launchpad"}            # personal or unused
APPS = ["appearance.desktop", "desktop-settings.desktop", "gaming-mode.desktop", "keybinds.desktop",
        "killproc.desktop", "wallpaper-engine.desktop"]

# text replacements applied to every copied text file
SUBS = [
    (re.compile(re.escape(HOME)), "~"),
]


def forked():
    p = os.path.join(REPO, "tools", "forked.txt")
    if not os.path.exists(p):
        return set()
    return {ln.strip() for ln in open(p) if ln.strip() and not ln.startswith("#")}


def skip(rel, pats):
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(os.path.basename(rel), p) for p in pats)


def copy(src, rel_dest, keep):
    if rel_dest in keep:
        print(f"  keep (forked)  {rel_dest}")
        return
    dst = os.path.join(DEST, rel_dest)
    print(f"  copy           {rel_dest}")
    if DRY:
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        text = open(src, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError):
        shutil.copy2(src, dst)
        return
    for rx, rep in SUBS:
        text = rx.sub(rep, text)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text)
    shutil.copymode(src, dst)


def main():
    keep = forked()
    for rel, pats in INCLUDE:
        src = os.path.join(HOME, rel)
        if os.path.isfile(src):
            copy(src, rel, keep)
            continue
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if not skip(os.path.relpath(os.path.join(root, d), src), pats)]
            for f in files:
                full = os.path.join(root, f)
                if skip(os.path.relpath(full, src), pats) or os.path.islink(full):
                    continue
                copy(full, os.path.join(rel, os.path.relpath(full, src)), keep)
    for f in sorted(os.listdir(os.path.join(HOME, ".local/bin"))):
        full = os.path.join(HOME, ".local/bin", f)
        if f in BIN_SKIP or not os.path.isfile(full):
            continue
        with open(full, "rb") as fh:
            if not fh.read(2) == b"#!":
                continue                                   # binaries (gh, …) are not ours
        copy(full, f".local/bin/{f}", keep)
    for f in APPS:
        full = os.path.join(HOME, ".local/share/applications", f)
        if os.path.exists(full):
            copy(full, f".local/share/applications/{f}", keep)
    if not DRY:   # keybinds.lua is generated from keybinds.json
        import subprocess
        subprocess.run([sys.executable, os.path.join(DEST, ".local/share/hypr-keybinds/keybinds.py"), "--generate"],
                       env={**os.environ, "HOME": DEST}, check=True)
    print("done" + (" (dry run)" if DRY else ""))


if __name__ == "__main__":
    main()
