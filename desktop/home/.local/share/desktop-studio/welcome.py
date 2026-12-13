#!/usr/bin/env python3
"""Welcome to Enishi OS: first steps, and optional modules (Gaming, Firefox, backup kernel, printing).

Enishi installs light so nobody waits for downloads they may never use. Everything in
/usr/lib/enishi/modules.json can be added here with one click: pacman runs in a terminal window,
so you can see what it does and type your password there.
Opens once after the first login (enishi-firstrun); later from the app grid ("Welcome").
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

MODULES = os.environ.get("ENISHI_MODULES", "/usr/lib/enishi/modules.json")
HOME = os.path.expanduser("~")
BIN = os.path.join(HOME, ".local/bin")

CSS = b"""
.hero { font-size: 28px; font-weight: 800; }
.sub { font-size: 14px; opacity: .8; }
.module-size { font-size: 12px; opacity: .65; }
.installed { color: @success_color; font-weight: 600; }
"""


def installed(m):
    return subprocess.run(["pacman", "-Q", m.get("check", m["packages"][0])],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def load_modules():
    try:
        with open(MODULES) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def install_script(m):
    """A small bash script for the terminal window: install, then the module's after-steps."""
    pk = " ".join(shlex.quote(p) for p in m["packages"])
    lines = [
        "printf '\\033[38;2;229;56;59m⛩  Adding %s (%s)\\033[0m\\n\\n' " + shlex.quote(m["name"]) + " " + shlex.quote(m["size"]),
        "echo 'pacman asks for your password, then shows what it will download. Press Enter to accept.'",
        "echo 'Downloads may look stuck now and then: wait, it will be worth it.'; echo",
        f"if sudo pacman -Syu --needed {pk}; then",
    ]
    for svc in m.get("services", []):
        lines.append(f"    sudo systemctl enable --now {shlex.quote(svc)}")
    if m["id"] == "gaming":
        lines.append(f"    {shlex.quote(BIN)}/enishi-firstrun --gpu   # games on the NVIDIA GPU of hybrid laptops")
        lines.append("    echo; echo 'Steam, Lutris and Heroic are in your apps (SUPER+Z).'")
        lines.append("    echo 'In Steam, set a game'\"'\"'s launch options to: gamemoderun %command%'")
        lines.append("    echo 'and Gaming mode turns itself on while you play.'")
    if m["id"] == "lts":
        lines.append("    echo; echo 'The backup kernel shows up in the boot menu from the next restart.'")
    lines += [
        "    echo; printf '\\033[1mDone.\\033[0m '",
        "else",
        "    echo; printf '\\033[1mNothing was changed.\\033[0m '",
        "fi",
        "read -rp 'Press Enter to close this window. '",
    ]
    fd, path = tempfile.mkstemp(prefix="enishi-module-", suffix=".sh",
                                dir=os.environ.get("XDG_RUNTIME_DIR") or None)
    with os.fdopen(fd, "w") as f:
        f.write("#!/usr/bin/env bash\n" + "\n".join(lines) + "\n")
    return path


class ModuleRow(Adw.ActionRow):
    def __init__(self, win, m):
        super().__init__(title=m["name"], subtitle=f"{m['summary']} · {m['size']}")
        self.win, self.m = win, m
        self.add_prefix(Gtk.Image.new_from_icon_name(m.get("icon", "package-x-generic-symbolic")))
        self.stack = Gtk.Stack(valign=Gtk.Align.CENTER)
        self.btn = Gtk.Button(label="Install")
        self.btn.add_css_class("suggested-action" if m["id"] == "gaming" else "flat")
        self.btn.connect("clicked", self.install)
        busy = Gtk.Box(spacing=8)
        busy.append(Gtk.Spinner(spinning=True))
        busy.append(Gtk.Label(label="Installing…"))
        done = Gtk.Label(label="Installed ✓")
        done.add_css_class("installed")
        self.stack.add_named(self.btn, "install")
        self.stack.add_named(busy, "busy")
        self.stack.add_named(done, "done")
        self.add_suffix(self.stack)
        self.refresh()

    def refresh(self):
        self.stack.set_visible_child_name("done" if installed(self.m) else "install")

    def install(self, *_):
        script = install_script(self.m)
        try:
            proc = subprocess.Popen(["kitty", "--class", "enishi-modules", "--title", f"Adding {self.m['name']}",
                                     "bash", script])
        except OSError as e:
            self.win.toast(f"Couldn't open a terminal: {e}")
            return
        self.stack.set_visible_child_name("busy")

        def finished(pid, status):
            try:
                os.unlink(script)
            except OSError:
                pass
            self.refresh()
            if installed(self.m):
                self.win.toast(f"{self.m['name']} is installed")
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, finished)


class Win(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Welcome to Enishi OS", default_width=680, default_height=720)
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar(show_title=False))
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        clamp = Adw.Clamp(maximum_size=600)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, margin_top=6, margin_bottom=28,
                      margin_start=24, margin_end=24)
        clamp.set_child(box)
        scroll.set_child(clamp)
        view.set_content(scroll)
        self.toasts.set_child(view)
        self.set_content(self.toasts)

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        svg = "/usr/share/icons/hicolor/scalable/apps/enishi.svg"
        logo = Gtk.Image.new_from_file(svg) if os.path.exists(svg) else Gtk.Image.new_from_icon_name("enishi")
        logo.set_pixel_size(96)
        head.append(logo)
        t = Gtk.Label(label="Welcome to Enishi OS")
        t.add_css_class("hero")
        head.append(t)
        s = Gtk.Label(label="縁: the bond that ties lives together. Your desktop is ready; "
                            "here is how to find your way, and what else you can add.",
                      wrap=True, justify=Gtk.Justification.CENTER)
        s.add_css_class("sub")
        head.append(s)
        box.append(head)

        steps = Adw.PreferencesGroup(title="First steps")
        for title, keys, cmd in (
                ("Your apps", "SUPER+Z", None),
                ("Every keyboard shortcut", "SUPER+F1", None),
                ("Settings: Wi-Fi, sound, display, power", "SUPER+,", "settings-app"),
                ("Appearance: themes, widgets, lock screen", "", "appearance"),
                ("Gaming mode: fastest, no distractions", "SUPER+SHIFT+G", None)):
            row = Adw.ActionRow(title=title, subtitle=keys)
            if cmd:
                b = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
                b.add_css_class("flat")
                b.connect("clicked", lambda _b, c=cmd: subprocess.Popen([os.path.join(BIN, c)], start_new_session=True))
                row.add_suffix(b)
            steps.add(row)
        box.append(steps)

        mods = load_modules()
        if mods:
            grp = Adw.PreferencesGroup(
                title="Add more",
                description="Enishi installs light, so you didn't wait for downloads you might never use. "
                            "Add any of these now or later: Welcome is in your apps. "
                            "Gaming mode already works without them.")
            self.rows = [ModuleRow(self, m) for m in mods]
            for r in self.rows:
                grp.add(r)
            box.append(grp)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=4))


def main():
    if os.path.isdir("/run/archiso") and os.path.exists("/usr/local/bin/enishi-welcome"):
        os.execv("/usr/local/bin/enishi-welcome", ["enishi-welcome"])   # live USB: the installer's welcome
    app = Adw.Application(application_id="dev.local.Welcome")

    def activate(a):
        if a.get_active_window():
            a.get_active_window().present()
            return
        p = Gtk.CssProvider()
        p.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, 800)
        Win(a).present()
    app.connect("activate", activate)
    return app.run(sys.argv[:1])


if __name__ == "__main__":
    os.environ.pop("LD_PRELOAD", None)
    sys.exit(main())
