#!/usr/bin/env python3
"""App launcher / app grid with categories, search, pinned & frequent apps.

Layouts: fullscreen (launchpad), centered, drawer (left side). Options via the ⚙ button.
Run through ~/.local/bin/launcher (preloads gtk4-layer-shell). Running it again closes it.
"""
import json
import os
os.environ.pop("LD_PRELOAD", None)  # layer-shell is already loaded; apps we launch must not inherit it (crashes Electron/GTK3 apps)
import signal
import subprocess
import sys

RUN = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "desktop-panels")
os.makedirs(RUN, exist_ok=True)
PIDF = os.path.join(RUN, "launcher.pid")
try:  # toggle
    os.kill(int(open(PIDF).read()), signal.SIGTERM)
    os.remove(PIDF)
    sys.exit(0)
except (OSError, ValueError):
    pass
open(PIDF, "w").write(str(os.getpid()))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LS  # noqa: E402

HOME = os.path.expanduser("~")
DATA = os.path.join(HOME, ".local/share/desktop-studio")
CONF = os.path.join(HOME, ".config/desktop-studio/launcher.json")
USAGE = os.path.join(DATA, "launcher-usage.json")
DEFAULTS = {"layout": "fullscreen", "icon_size": "medium", "view": "grid", "categories": True, "pinned": []}
SIZES = {"small": 40, "medium": 56, "large": 76}

CATS = [  # (key, label, icon glyph, desktop categories)
    ("all", "All apps", 0xF0D7C, None),
    ("pinned", "Pinned", 0xF0403, None),
    ("frequent", "Frequent", 0xF0E5F, None),
    ("internet", "Internet", 0xF059F, {"Network", "WebBrowser", "Email", "Chat", "InstantMessaging", "P2P"}),
    ("dev", "Development", 0xF0169, {"Development", "IDE", "Debugger", "RevisionControl"}),
    ("media", "Music & video", 0xF075A, {"AudioVideo", "Audio", "Video", "Music", "Player", "Recorder"}),
    ("graphics", "Graphics", 0xF02E9, {"Graphics", "Photography", "2DGraphics", "3DGraphics", "Viewer", "RasterGraphics"}),
    ("office", "Office", 0xF0219, {"Office", "WordProcessor", "Spreadsheet", "Presentation", "Calendar"}),
    ("games", "Games", 0xF0EB5, {"Game"}),
    ("security", "Security", 0xF0483, {"Security"}),
    ("settings", "Settings", 0xF0493, {"Settings", "DesktopSettings", "HardwareSettings"}),
    ("system", "System", 0xF0379, {"System", "Monitor", "TerminalEmulator", "PackageManager"}),
    ("utils", "Utilities", 0xF0AD7, {"Utility", "Accessories", "FileManager", "TextEditor", "Calculator", "FileTools"}),
    ("other", "Other", 0xF01D8, None),
]
PRIORITY = ["settings", "games", "security", "dev", "internet", "media", "graphics", "office", "system", "utils"]


def load_json(path, default):
    try:
        d = json.load(open(path))
        return {**default, **d} if isinstance(default, dict) else d
    except Exception:  # noqa: BLE001
        return default


def save_json(path, d):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(d, open(path, "w"), indent=1)


def categorize(app):
    cats = set((app.get_categories() or "").split(";"))
    for key in PRIORITY:
        spec = next(c for c in CATS if c[0] == key)[3]
        if cats & spec:
            return key
    return "other"


def font_css(css):
    """Swap the default fonts in a CSS string for the ones picked in Appearance → Fonts."""
    try:
        f = json.load(open(os.path.join(HOME, ".cache/desktop-studio/fonts.json")))
    except (OSError, ValueError):
        return css
    return css.replace('"Inter"', f'"{f["ui"]}"').replace('"JetBrainsMono Nerd Font Propo"', f'"{f["bar"]}"') \
              .replace('"JetBrainsMono Nerd Font"', f'"{f["icon"]}"')


CSS = """
window.launcher { background: transparent; }
.backdrop { background: alpha(@surface_container_lowest, 0.72); }
.backdrop.solid { background: alpha(@surface, 0.975); }
.sheet { background: alpha(@surface, 0.97); border: 1px solid alpha(@outline_variant, 0.8);
         border-radius: 26px; padding: 18px; font-family: "Inter", sans-serif; color: @on_surface; }
.sheet.fullscreen { background: transparent; border: none; padding: 28px 40px; }
.search { background: alpha(@surface_container_high, 0.95); color: @on_surface; border-radius: 16px;
          border: 1px solid alpha(@outline_variant, 0.9); min-height: 44px; padding: 0 14px; font-size: 15px; }
.search:focus-within { border-color: @primary; }
.side { background: alpha(@surface_container, 0.75); border-radius: 18px; padding: 8px; }
.catbtn { background: transparent; border: none; box-shadow: none; border-radius: 12px; padding: 7px 12px;
          color: @on_surface_variant; font-weight: 600; }
.catbtn:hover { background: alpha(@primary, 0.12); color: @on_surface; }
.catbtn.on { background: @primary; color: @on_primary; }
.catglyph { font-family: "JetBrainsMono Nerd Font"; font-size: 15px; min-width: 22px; }
.count { font-size: 11px; opacity: 0.7; }
.chip { background: alpha(@surface_container_high, 0.8); border-radius: 99px; padding: 4px 12px; border: none; box-shadow: none; color: @on_surface_variant; font-weight: 600; }
.chip.on { background: @primary; color: @on_primary; }
.app { background: transparent; border: none; box-shadow: none; border-radius: 18px; padding: 10px 4px; color: @on_surface; }
.app:hover, flowboxchild:focus .app, row:focus .app { background: alpha(@primary, 0.14); }
flowboxchild, flowboxchild:selected, flowboxchild:focus { background: transparent; outline: none; border-radius: 18px; }
flowboxchild:selected .app { background: alpha(@primary, 0.22); }
.appname { font-size: 12.5px; font-weight: 500; }
.applist .appname { font-size: 14px; }
.appdesc { font-size: 11.5px; color: @on_surface_variant; }
.pin { color: @tertiary; font-size: 11px; }
.heading { font-size: 22px; font-weight: 800; }
.sub { color: @on_surface_variant; }
.empty { color: @on_surface_variant; font-size: 15px; }
scrollbar { background: transparent; }
scrollbar slider { background: alpha(@primary, 0.55); min-width: 6px; border-radius: 99px; }
scrollbar slider:hover { background: @primary; }
list, row { background: transparent; }
popover contents { background: @surface_container_high; color: @on_surface; border-radius: 14px; }
.opt-title { font-weight: 700; color: @primary; font-size: 12px; margin-top: 6px; }
"""


class Launcher:
    def __init__(self, app):
        self.app = app
        self.conf = load_json(CONF, DEFAULTS)
        self.usage = load_json(USAGE, {})
        self.cat = "all"
        self.apps = []
        for a in Gio.AppInfo.get_all():
            if a.should_show() and a.get_id():
                self.apps.append(a)
        self.apps.sort(key=lambda a: a.get_display_name().lower())
        self.catof = {a.get_id(): categorize(a) for a in self.apps}
        if self.conf["pinned"]:
            self.cat = "all"

    # ----------------------------------------------------------------- window
    def build(self):
        win = Gtk.ApplicationWindow(application=self.app)
        win.add_css_class("launcher")
        LS.init_for_window(win)
        LS.set_namespace(win, "desktop-launcher")
        LS.set_layer(win, LS.Layer.OVERLAY)
        LS.set_keyboard_mode(win, LS.KeyboardMode.EXCLUSIVE)
        LS.set_exclusive_zone(win, -1)
        for e in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(win, e, True)
        self.win = win

        layout = self.conf["layout"]
        overlay = Gtk.Overlay()
        backdrop = Gtk.Box(hexpand=True, vexpand=True)
        backdrop.add_css_class("backdrop")
        if layout == "fullscreen":
            backdrop.add_css_class("solid")
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self.quit())
        backdrop.add_controller(click)
        overlay.set_child(backdrop)

        sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        sheet.add_css_class("sheet")
        sheet.add_controller(Gtk.GestureClick())  # swallow clicks so the backdrop doesn't close
        if layout == "fullscreen":
            sheet.add_css_class("fullscreen")
            sheet.set_hexpand(True)
            sheet.set_vexpand(True)
            sheet.set_margin_top(30)
        elif layout == "centered":
            sheet.set_halign(Gtk.Align.CENTER)
            sheet.set_valign(Gtk.Align.CENTER)
            sheet.set_size_request(980, 660)
        else:  # drawer
            sheet.set_halign(Gtk.Align.START)
            sheet.set_valign(Gtk.Align.FILL)
            sheet.set_size_request(470, -1)
            for side in ("top", "bottom", "start"):
                getattr(sheet, f"set_margin_{side}")(10)
        overlay.add_overlay(sheet)
        win.set_child(overlay)

        # top row: search + count + options
        top = Gtk.Box(spacing=10)
        if layout == "fullscreen":
            top.set_halign(Gtk.Align.CENTER)
            top.set_size_request(640, -1)
        self.search = Gtk.SearchEntry(placeholder_text="Search apps…  (just start typing)", hexpand=True)
        self.search.add_css_class("search")
        self.search.connect("search-changed", lambda *_: self.refresh())
        self.search.connect("activate", lambda *_: self.launch_first())
        self.search.connect("stop-search", lambda *_: self.quit())
        top.append(self.search)
        opts = Gtk.MenuButton(icon_name="emblem-system-symbolic", tooltip_text="App grid options", valign=Gtk.Align.CENTER)
        opts.set_popover(self.options_popover())
        top.append(opts)
        sheet.append(top)

        body = Gtk.Box(spacing=16, vexpand=True)
        show_side = self.conf["categories"] and layout != "drawer"
        if self.conf["categories"] and layout == "drawer":
            chips_sc = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
            self.chips = Gtk.Box(spacing=6)
            chips_sc.set_child(self.chips)
            sheet.append(chips_sc)
        else:
            self.chips = None
        if show_side:
            self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.START)
            self.side.add_css_class("side")
            side_sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=False,
                                         min_content_width=230, max_content_width=240, propagate_natural_width=True)
            side_sc.set_child(self.side)
            body.append(side_sc)
        else:
            self.side = None

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        head = Gtk.Box(spacing=10)
        self.title = Gtk.Label(xalign=0)
        self.title.add_css_class("heading")
        head.append(self.title)
        self.subtitle = Gtk.Label(xalign=0, valign=Gtk.Align.END, hexpand=True)
        self.subtitle.add_css_class("sub")
        head.append(self.subtitle)
        right.append(head)
        self.scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           overlay_scrolling=False)
        right.append(self.scroller)
        body.append(right)
        sheet.append(body)

        kc = Gtk.EventControllerKey()
        kc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        kc.connect("key-pressed", self.on_key)
        win.add_controller(kc)
        self.build_categories()
        self.refresh()
        win.present()
        self.search.grab_focus()

    def options_popover(self):
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=10, margin_end=10,
                      margin_top=8, margin_bottom=10)

        def group(title, key, choices):
            t = Gtk.Label(label=title, xalign=0)
            t.add_css_class("opt-title")
            box.append(t)
            first = None
            for val, label in choices:
                b = Gtk.CheckButton(label=label, active=self.conf[key] == val)
                if first:
                    b.set_group(first)
                first = first or b
                b.connect("toggled", lambda w, v=val: w.get_active() and self.set_opt(key, v))
                box.append(b)
        group("Layout", "layout", [("fullscreen", "Full screen (launchpad)"), ("centered", "Centered window"),
                                   ("drawer", "Side drawer")])
        group("Icon size", "icon_size", [("small", "Small"), ("medium", "Medium"), ("large", "Large")])
        group("View", "view", [("grid", "Grid"), ("list", "List with descriptions")])
        t = Gtk.Label(label="Sidebar", xalign=0)
        t.add_css_class("opt-title")
        box.append(t)
        cb = Gtk.CheckButton(label="Show categories", active=self.conf["categories"])
        cb.connect("toggled", lambda w: self.set_opt("categories", w.get_active()))
        box.append(cb)
        hint = Gtk.Label(label="Right-click an app to pin it", xalign=0, margin_top=6)
        hint.add_css_class("sub")
        box.append(hint)
        pop.set_child(box)
        return pop

    def set_opt(self, key, val):
        self.conf[key] = val
        save_json(CONF, self.conf)
        if key in ("layout", "categories"):  # rebuild window
            old = self.win
            self.build()
            old.destroy()
        else:
            self.refresh()

    # ----------------------------------------------------------------- content
    def counts(self):
        c = {k: 0 for k, *_ in CATS}
        for a in self.apps:
            c[self.catof[a.get_id()]] += 1
        c["all"] = len(self.apps)
        c["pinned"] = sum(1 for a in self.apps if a.get_id() in self.conf["pinned"])
        c["frequent"] = min(12, sum(1 for a in self.apps if self.usage.get(a.get_id())))
        return c

    def build_categories(self):
        counts = self.counts()
        self.catbtns = {}
        for key, label, glyph, _ in CATS:
            if counts[key] == 0 and key not in ("all",):
                continue
            if self.side is not None:
                b = Gtk.Button()
                b.add_css_class("catbtn")
                row = Gtk.Box(spacing=10)
                g = Gtk.Label(label=chr(glyph))
                g.add_css_class("catglyph")
                row.append(g)
                row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
                n = Gtk.Label(label=str(counts[key]))
                n.add_css_class("count")
                row.append(n)
                b.set_child(row)
                b.set_size_request(210, -1)
                self.side.append(b)
            elif self.chips is not None:
                b = Gtk.Button(label=label)
                b.add_css_class("chip")
                self.chips.append(b)
            else:
                continue
            b.connect("clicked", lambda _b, k=key: self.set_cat(k))
            self.catbtns[key] = b
        self.mark_cat()

    def mark_cat(self):
        for k, b in self.catbtns.items():
            (b.add_css_class if k == self.cat else b.remove_css_class)("on")

    def set_cat(self, key):
        self.cat = key
        self.search.set_text("")
        self.mark_cat()
        self.refresh()
        self.search.grab_focus()

    def visible_apps(self):
        q = self.search.get_text().lower().strip()
        if q:
            def score(a):
                name = a.get_display_name().lower()
                hay = " ".join([name, (a.get_description() or "").lower(), (a.get_executable() or "").lower(),
                                " ".join(a.get_keywords() or []).lower() if hasattr(a, "get_keywords") else ""])
                if not all(w in hay for w in q.split()):
                    return None
                return (0 if name.startswith(q) else 1 if q in name else 2, -self.usage.get(a.get_id(), 0), name)
            scored = [(score(a), a) for a in self.apps]
            return [a for s, a in sorted((x for x in scored if x[0] is not None), key=lambda x: x[0])]
        if self.cat == "all":
            return self.apps
        if self.cat == "pinned":
            pins = self.conf["pinned"]
            return sorted([a for a in self.apps if a.get_id() in pins], key=lambda a: pins.index(a.get_id()))
        if self.cat == "frequent":
            used = [a for a in self.apps if self.usage.get(a.get_id())]
            return sorted(used, key=lambda a: -self.usage[a.get_id()])[:12]
        return [a for a in self.apps if self.catof[a.get_id()] == self.cat]

    def refresh(self):
        apps = self.visible_apps()
        q = self.search.get_text().strip()
        label = dict((k, l) for k, l, *_ in CATS)[self.cat]
        self.title.set_text(f"Results for “{q}”" if q else label)
        more = len(apps) > 0
        self.subtitle.set_text(f"{len(apps)} app{'s' if len(apps) != 1 else ''}" + ("  ·  scroll for more ↓" if more and len(apps) > 21 else ""))
        size = SIZES[self.conf["icon_size"]]
        if not apps:
            msg = "Right-click any app to pin it here." if self.cat == "pinned" and not q else \
                  "Apps you open will show up here." if self.cat == "frequent" and not q else "No apps found."
            e = Gtk.Label(label=msg, vexpand=True)
            e.add_css_class("empty")
            self.scroller.set_child(e)
            return
        if self.conf["view"] == "list":
            box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            box.add_css_class("applist")
            for a in apps:
                box.append(self.tile(a, size, horizontal=True))
        else:
            box = Gtk.FlowBox(valign=Gtk.Align.START, selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                              min_children_per_line=3, max_children_per_line=10, row_spacing=6, column_spacing=6)
            for a in apps:
                box.append(self.tile(a, size))
        self.scroller.set_child(box)
        self.first = apps[0] if apps else None

    def tile(self, a, size, horizontal=False):
        b = Gtk.Button()
        b.add_css_class("app")
        if horizontal:
            box = Gtk.Box(spacing=14)
        else:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            b.set_size_request(size + 70, -1)
        icon = a.get_icon()
        img = Gtk.Image.new_from_gicon(icon) if icon else Gtk.Image.new_from_icon_name("application-x-executable")
        img.set_pixel_size(size)
        box.append(img)
        name = a.get_display_name()
        if a.get_id() in self.conf["pinned"]:
            name = "★ " + name
        if horizontal:
            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            n = Gtk.Label(label=name, xalign=0)
            n.add_css_class("appname")
            txt.append(n)
            d = Gtk.Label(label=a.get_description() or "", xalign=0, ellipsize=3, max_width_chars=60)
            d.add_css_class("appdesc")
            txt.append(d)
            box.append(txt)
        else:
            n = Gtk.Label(label=name, ellipsize=3, max_width_chars=14, justify=Gtk.Justification.CENTER)
            n.add_css_class("appname")
            box.append(n)
        b.set_child(box)
        b.set_tooltip_text(a.get_description() or a.get_display_name())
        b.connect("clicked", lambda *_: self.launch(a))
        rc = Gtk.GestureClick(button=3)
        rc.connect("released", lambda *_: self.toggle_pin(a))
        b.add_controller(rc)
        return b

    # ----------------------------------------------------------------- actions
    def toggle_pin(self, a):
        pins = self.conf["pinned"]
        if a.get_id() in pins:
            pins.remove(a.get_id())
        else:
            pins.append(a.get_id())
        save_json(CONF, self.conf)
        self.rebuild_side()
        self.refresh()

    def rebuild_side(self):
        container = self.side if self.side is not None else self.chips
        if container is None:
            return
        while (ch := container.get_first_child()):
            container.remove(ch)
        self.build_categories()

    def launch(self, a):
        self.usage[a.get_id()] = self.usage.get(a.get_id(), 0) + 1
        save_json(USAGE, self.usage)
        subprocess.Popen(["uwsm", "app", "-s", "app.slice", "--", a.get_id()], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.quit()

    def launch_first(self):
        if getattr(self, "first", None):
            self.launch(self.first)

    def on_key(self, ctrl, keyval, keycode, state):
        if keyval == Gdk.KEY_Escape:
            if self.search.get_text():
                self.search.set_text("")
            else:
                self.quit()
            return True
        return False

    def quit(self):
        try:
            if open(PIDF).read().strip() == str(os.getpid()):
                os.remove(PIDF)
        except OSError:
            pass
        self.app.quit()


def main():
    app = Gtk.Application(application_id=None)
    state = {}

    def activate(a):
        prov = Gtk.CssProvider()
        colors = os.path.join(HOME, ".config/waybar/colors.css")
        prov.load_from_string((open(colors).read() if os.path.exists(colors) else "") + font_css(CSS))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        state["l"] = Launcher(a)
        state["l"].build()

    app.connect("activate", activate)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (state["l"].quit(), False)[1])
    app.run([])
    try:
        os.remove(PIDF)
    except OSError:
        pass


if __name__ == "__main__":
    main()
