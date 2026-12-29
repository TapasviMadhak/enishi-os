#!/usr/bin/env python3
"""Appearance — color themes, bar styles, workspace numbering, fonts, desktop widgets, lock screen and pets."""
import json
import math
import os
import time
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

HOME = os.path.expanduser("~")
sys.path.insert(0, os.path.join(HOME, ".local/share/desktop-studio"))
import desktopctl as D  # noqa: E402

CTL = os.path.join(HOME, ".local/bin/desktopctl")

CSS = """
.theme-card { border-radius: 16px; padding: 8px; background: alpha(@card_bg_color, 0.6); }
.theme-card:hover { background: alpha(@accent_bg_color, 0.12); }
.theme-card.current { box-shadow: inset 0 0 0 2px @accent_bg_color; background: alpha(@accent_bg_color, 0.14); }
.ws-card { border-radius: 14px; padding: 10px 14px; background: alpha(@card_bg_color, 0.6); }
.ws-card.current { box-shadow: inset 0 0 0 2px @accent_bg_color; background: alpha(@accent_bg_color, 0.14); }
.ws-preview { font-family: "JetBrainsMono Nerd Font", "Noto Sans CJK JP"; font-size: 17px; font-weight: 700; }
.card-name { font-weight: 600; font-size: 0.92em; }
.pick-card { border-radius: 16px; padding: 8px; background: alpha(@card_bg_color, 0.6); }
.pick-card:hover { background: alpha(@accent_bg_color, 0.12); }
.pick-card.current { box-shadow: inset 0 0 0 2px @accent_bg_color; background: alpha(@accent_bg_color, 0.14); }
"""


def read_dynamic_colors():
    keys = ["surface", "surface_container_high", "on_surface", "primary", "secondary", "tertiary", "error"]
    return [D.read_color(k) for k in keys]


def _hex(h, a=1.0):
    h = (h or "#cccccc").lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def _round_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


_WALL = {}


def wallpaper_pixbuf(w, h, blur=0):
    """The current wallpaper, cropped to w x h; blur > 0 = cheap blur by shrinking and growing again."""
    key = (w, h, blur)
    if key in _WALL:
        return _WALL[key]
    pb = None
    try:
        src = GdkPixbuf.Pixbuf.new_from_file(os.path.join(HOME, ".cache/current_wallpaper"))
        sc = max(w / src.get_width(), h / src.get_height())
        sw, sh = max(1, int(src.get_width() * sc)), max(1, int(src.get_height() * sc))
        big = src.scale_simple(sw, sh, GdkPixbuf.InterpType.BILINEAR)
        pb = big.new_subpixbuf((sw - w) // 2, (sh - h) // 2, w, h).copy()
        if blur:
            f = 2 + blur * 3
            pb = pb.scale_simple(max(1, w // f), max(1, h // f), GdkPixbuf.InterpType.BILINEAR) \
                   .scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR)
    except GLib.Error:
        pass
    _WALL[key] = pb
    return pb


def paint_backdrop(cr, w, h, blur=0, dim=1.0, radius=12):
    _round_rect(cr, 0, 0, w, h, radius)
    cr.clip()
    pb = wallpaper_pixbuf(int(w), int(h), blur)
    if pb:
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.paint()
    else:
        cr.set_source_rgba(*_hex(D.read_color("surface")))
        cr.paint()
    if dim < 1.0:
        cr.set_source_rgba(0, 0, 0, 1.0 - dim)
        cr.paint()


def _text(cr, txt, x, y, size, color, family="Inter", bold=False, anchor="center", fit=None):
    """Text centred vertically on y. Pango, so missing glyphs (kanji) fall back to another font."""
    from gi.repository import Pango, PangoCairo
    layout = PangoCairo.create_layout(cr)
    fd = Pango.FontDescription.from_string(f"{family}, Source Han Sans JP, Noto Sans CJK JP, sans-serif "
                                           f"{'Bold ' if bold else ''}{size * 0.75:.1f}")
    layout.set_font_description(fd)
    layout.set_text(txt, -1)
    _, log = layout.get_pixel_extents()
    if fit and log.width > fit:                 # shrink to fit the given width
        fd.set_size(int(fd.get_size() * fit / log.width))
        layout.set_font_description(fd)
        _, log = layout.get_pixel_extents()
    dx = {"center": -log.width / 2, "left": 0, "right": -log.width}[anchor]
    cr.move_to(x + dx - log.x, y - log.height / 2 - log.y)
    cr.set_source_rgba(*color)
    PangoCairo.show_layout(cr, layout)


class Swatch(Gtk.DrawingArea):
    def __init__(self, colors):
        super().__init__(content_width=150, content_height=70)
        self.colors = colors
        self.set_draw_func(self.draw)

    def draw(self, area, cr, w, h):
        def rgb(hx):
            hx = hx.lstrip("#")
            return [int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        r = 12
        # rounded clip
        import math
        cr.new_sub_path()
        cr.arc(w - r, r, r, -math.pi / 2, 0)
        cr.arc(w - r, h - r, r, 0, math.pi / 2)
        cr.arc(r, h - r, r, math.pi / 2, math.pi)
        cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.clip()
        bgc, s2, fg, a1, a2, a3, red = self.colors
        cr.set_source_rgb(*rgb(bgc))
        cr.paint()
        # fake bar
        cr.set_source_rgb(*rgb(s2))
        cr.rectangle(8, 8, w - 16, 14)
        cr.fill()
        for i, col in enumerate((a1, a2, a3)):
            cr.set_source_rgb(*rgb(col))
            cr.arc(18 + i * 12, 15, 4, 0, 2 * math.pi)
            cr.fill()
        # fake window with text lines
        cr.set_source_rgb(*rgb(s2))
        cr.rectangle(8, 30, w * 0.55, h - 38)
        cr.fill()
        for i, col in enumerate((fg, a1, a2)):
            cr.set_source_rgb(*rgb(col))
            cr.rectangle(14, 38 + i * 10, (w * 0.55 - 14) * (0.8 - i * 0.2), 4)
            cr.fill()
        # palette stripes
        cols = [a1, a2, a3, red]
        sw = (w * 0.45 - 24) / len(cols)
        for i, col in enumerate(cols):
            cr.set_source_rgb(*rgb(col))
            cr.rectangle(w * 0.55 + 16 + i * sw, 30, sw - 3, h - 38)
            cr.fill()


START_PAGE = sys.argv[1] if len(sys.argv) > 1 else "theme"   # appearance [theme|bar|…|widgets|lock|pets]


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Appearance", default_width=980, default_height=760)
        self.s = D.load()
        self.toasts = Adw.ToastOverlay()
        tv = Adw.ToolbarView()
        self.stack = Adw.ViewStack()
        hb = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        wall = Gtk.Button(icon_name="preferences-desktop-wallpaper-symbolic", tooltip_text="Wallpapers")
        wall.connect("clicked", lambda *_: subprocess.Popen([os.path.join(HOME, ".local/bin/wallpaper-engine")]))
        hb.pack_start(wall)
        keys = Gtk.Button(icon_name="preferences-desktop-keyboard-shortcuts-symbolic", tooltip_text="Keyboard shortcuts")
        keys.connect("clicked", lambda *_: subprocess.Popen([os.path.join(HOME, ".local/bin/keybinds")]))
        hb.pack_start(keys)
        tv.add_top_bar(hb)

        page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(page, "theme", "Theme", "applications-graphics-symbolic")
        # ---- themes
        g1 = Adw.PreferencesGroup(title="Color theme",
                                  description="Recolors the bar, borders, terminal, apps, notifications and lock screen")
        self.match = Adw.SwitchRow(title="Switch to a matching wallpaper too", active=True)
        g1.add(self.match)
        self.theme_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                      min_children_per_line=3, row_spacing=10, column_spacing=10,
                                      homogeneous=True, margin_top=10)
        g1.add(self.theme_flow)
        page.add(g1)
        page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(page, "bar", "Bar", "view-dual-symbolic")
        # ---- bar styles
        g2 = Adw.PreferencesGroup(title="Bar style")
        first = None
        self.bar_checks = {}
        for key, st in D.BAR_STYLES.items():
            row = Adw.ActionRow(title=st["label"], subtitle=st["desc"], activatable=True)
            chk = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            if first:
                chk.set_group(first)
            first = first or chk
            chk.set_active(self.s["bar"] == key)
            chk.connect("toggled", lambda c, k=key: c.get_active() and self.apply(["bar", k], f"Bar style: {D.BAR_STYLES[k]['label']}"))
            row.add_prefix(chk)
            row.set_activatable_widget(chk)
            self.bar_checks[key] = chk
            g2.add(row)
        page.add(g2)
        # ---- bar features (show / hide modules)
        gf = Adw.PreferencesGroup(title="Bar features",
                                  description="Choose what the bar shows. Changes apply instantly to every bar style.")
        reset = Gtk.Button(label="Show all", valign=Gtk.Align.CENTER)
        reset.add_css_class("flat")
        reset.connect("clicked", lambda *_: self.show_all_features())
        gf.set_header_suffix(reset)
        sections = [("Left and center", ["hyprland/window", "custom/weather", "clock#date", "mpris"]),
                    ("Quick toggles", ["tray", "privacy", "custom/recorder", "custom/updates", "idle_inhibitor",
                                       "custom/nightlight", "custom/perfmode"]),
                    ("System stats", ["cpu", "memory", "temperature"]),
                    ("Status and controls", ["pulseaudio", "backlight", "network", "bluetooth", "battery",
                                             "custom/notification", "custom/power"])]
        info = {m: (label, desc) for m, label, desc in D.FEATURES}
        hidden = set(self.s.get("hidden_modules", []))
        self.feature_rows = {}
        for title, mods in sections:
            mods = [m for m in mods if m in info]   # tolerate renamed / removed features
            exp = Adw.ExpanderRow(title=title, subtitle=", ".join(info[m][0] for m in mods), expanded=True)
            for m in mods:
                r = Adw.SwitchRow(title=info[m][0], subtitle=info[m][1], active=m not in hidden)
                r.connect("notify::active", lambda row, _, mm=m: self.toggle_feature(mm, row.get_active()))
                exp.add_row(r)
                self.feature_rows[m] = r
            gf.add(exp)
        page.add(gf)
        self._feat_timer = 0
        page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(page, "workspaces", "Workspaces", "view-grid-symbolic")
        # ---- workspace styles
        g3 = Adw.PreferencesGroup(title="Workspace numbers", description="How workspaces appear on the bar")
        self.ws_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                   min_children_per_line=2, row_spacing=10, column_spacing=10, homogeneous=True)
        g3.add(self.ws_flow)
        cnt = Adw.SpinRow.new_with_range(3, 10, 1)
        cnt.set_title("Always-visible workspaces")
        cnt.set_value(self.s.get("workspace_count", 5))
        cnt.connect("notify::value", self.on_count)
        g3.add(cnt)
        page.add(g3)

        # ---- fonts
        page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(page, "fonts", "Fonts", "font-x-generic-symbolic")
        self.font_groups = {
            "bar": Adw.PreferencesGroup(title="Desktop font",
                                        description="The bar, notifications, search launcher and lock screen"),
            "term": Adw.PreferencesGroup(title="Terminal font", description="kitty (applies to open terminals instantly)"),
            "ui": Adw.PreferencesGroup(title="App text font",
                                       description="Text in apps, panels and the app grid"),
        }
        self.more_group = Adw.PreferencesGroup(title="More fonts",
                                               description="These are not installed yet. One click installs them all "
                                                           "(a terminal opens and asks for your password).")
        self.get_fonts = Gtk.Button(label="Install all", valign=Gtk.Align.CENTER)
        self.get_fonts.add_css_class("suggested-action")
        self.get_fonts.connect("clicked", lambda *_: self.install_fonts())
        self.more_group.set_header_suffix(self.get_fonts)
        for g in list(self.font_groups.values()) + [self.more_group]:
            page.add(g)
        self.font_rows = []

        # ---- widgets (lazy-built when opened)
        self._widgets_page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(self._widgets_page, "widgets", "Widgets", "view-app-grid-symbolic")

        # ---- lock screen (lazy-built when opened)
        self._lock_page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(self._lock_page, "lock", "Lock screen", "system-lock-screen-symbolic")

        # ---- pets (lazy-built when opened)
        self._pets_page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(self._pets_page, "pets", "Pets", "face-smile-big-symbolic")

        self._built_tabs = set()
        self.stack.connect("notify::visible-child-name", self._on_tab_change)

        tv.set_content(self.stack)
        if START_PAGE in ("theme", "bar", "workspaces", "fonts", "widgets", "lock", "pets"):
            self.stack.set_visible_child_name(START_PAGE)
        self.toasts.set_child(tv)
        self.set_content(self.toasts)
        self._ensure_tab(self.stack.get_visible_child_name() or "theme")
        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", lambda c, kv, *_: (self.close(), True)[1] if kv == Gdk.KEY_Escape else False)
        self.add_controller(kc)

    def _on_tab_change(self, stack, _pspec):
        self._ensure_tab(stack.get_visible_child_name())

    def _ensure_tab(self, name):
        if not name or name in self._built_tabs:
            return
        self._built_tabs.add(name)
        if name == "theme":
            self.fill_themes()
        elif name == "workspaces":
            self.fill_ws()
        elif name == "fonts":
            self.fill_fonts()
        elif name == "widgets":
            self.build_widgets(self._widgets_page)
        elif name == "lock":
            self.build_lock(self._lock_page)
        elif name == "pets":
            self.build_pets(self._pets_page)

    def card(self, child_widgets, current, css):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.add_css_class(css)
        if current:
            box.add_css_class("current")
        for w in child_widgets:
            box.append(w)
        return box

    def fill_themes(self):
        while (ch := self.theme_flow.get_first_child()):
            self.theme_flow.remove(ch)
        for key, t in D.THEMES.items():
            cols = read_dynamic_colors() if key == "dynamic" else [t["bg"], t["s2"], t["fg"], t["accent"], t["accent2"], t["accent3"], t["red"]]
            name = Gtk.Label(label=t["label"], xalign=0, ellipsize=3)
            name.add_css_class("card-name")
            c = self.card([Swatch(cols), name], self.s["theme"] == key, "theme-card")
            click = Gtk.GestureClick()
            click.connect("released", lambda *_, k=key: self.pick_theme(k))
            c.add_controller(click)
            c.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            self.theme_flow.append(c)

    def fill_ws(self):
        while (ch := self.ws_flow.get_first_child()):
            self.ws_flow.remove(ch)
        for key, w in D.WS_STYLES.items():
            prev = Gtk.Label(label=w["preview"])
            prev.add_css_class("ws-preview")
            name = Gtk.Label(label=w["label"])
            name.add_css_class("dim-label")
            c = self.card([prev, name], self.s["workspaces"] == key, "ws-card")
            click = Gtk.GestureClick()
            click.connect("released", lambda *_, k=key: self.apply(["ws", k], f"Workspaces: {D.WS_STYLES[k]['label']}"))
            c.add_controller(click)
            c.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            self.ws_flow.append(c)

    def fill_fonts(self):
        for g, r in self.font_rows:
            g.remove(r)
        self.font_rows = []
        try:
            data = json.loads(subprocess.run([CTL, "fonts"], capture_output=True, text=True).stdout)
        except ValueError:
            return
        cur = data["current"]
        sample = "Aa Bb Gg  0123  " + chr(0xF0AC) + " " + chr(0xF1BC) + " " + chr(0xF120)
        missing = {}
        for what, setting, table in (("bar", "font", "nerd"), ("term", "term_font", "nerd"), ("ui", "ui_font", "ui")):
            group, first = self.font_groups[what], None
            for key, (label, fam, pkg, note, ok) in data[table].items():
                if not ok:
                    if what != "ui" or pkg not in missing:
                        missing.setdefault(pkg, (label, fam, note))
                    continue
                row = Adw.ActionRow(title=label, subtitle=note, activatable=True)
                chk = Gtk.CheckButton(valign=Gtk.Align.CENTER)
                if first:
                    chk.set_group(first)
                first = first or chk
                chk.set_active(cur.get(setting) == key)
                chk.connect("toggled", lambda c, w=what, k=key, l=label:
                            c.get_active() and self.apply(["font", w, k], f"Font: {l}"))
                row.add_prefix(chk)
                row.set_activatable_widget(chk)
                row.add_suffix(self.font_preview(fam, sample if what != "ui" else "Aa Bb Gg  The quick fox"))
                group.add(row)
                self.font_rows.append((group, row))
        for pkg, (label, fam, note) in missing.items():
            row = Adw.ActionRow(title=label, subtitle=f"{note} · not installed")
            row.add_css_class("dim-label")
            self.more_group.add(row)
            self.font_rows.append((self.more_group, row))
        self.missing_pkgs = sorted(missing)
        self.more_group.set_visible(bool(missing))

    @staticmethod
    def font_preview(family, text):
        lab = Gtk.Label(valign=Gtk.Align.CENTER)
        lab.set_markup(f'<span font_family="{GLib.markup_escape_text(family)}" size="large">'
                       f'{GLib.markup_escape_text(text)}</span>')
        return lab

    def install_fonts(self):
        pkgs = " ".join(self.missing_pkgs)
        script = (f"echo 'Installing fonts: {pkgs}'; echo; sudo pacman -S --needed {pkgs} && fc-cache -f "
                  "&& echo && echo 'Done! You can close this window.'; read -r -p 'Press Enter to close' _")
        self.get_fonts.set_sensitive(False)
        self.toasts.add_toast(Adw.Toast(title="Type your password in the terminal that opened", timeout=4))

        def work():
            subprocess.run(["kitty", "--class", "font-install", "--title", "Install fonts", "-e", "bash", "-c", script])
            GLib.idle_add(done)

        def done():
            self.get_fonts.set_sensitive(True)
            self.fill_fonts()
            self.toasts.add_toast(Adw.Toast(title="Font list updated", timeout=2))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ pets
    def build_pets(self, page):
        import pets as P
        self.P = P
        self.pc = P.load_conf()
        try:
            stats = json.load(open(P.STATE))
        except (OSError, ValueError):
            stats = {}
        g = Adw.PreferencesGroup(title="Desktop pets",
                                 description="Little pixel friends that live on top of your apps. They hide while "
                                             "Gaming mode is on or a game is fullscreen.")
        if os.path.exists(os.path.join(HOME, ".cache/desktop-studio/gaming")):
            warn = Adw.ActionRow(title="Your pets are hiding because Gaming mode is on",
                                 subtitle="Turn Gaming mode off (SUPER+SHIFT+G) and they come right back")
            warn.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
            warn.add_css_class("warning")
            g.add(warn)
        allbtn = Gtk.Button(label="Turn all on", valign=Gtk.Align.CENTER)
        allbtn.add_css_class("suggested-action")
        allbtn.connect("clicked", lambda *_: self.pets_all(True))
        g.set_header_suffix(allbtn)
        self.pet_switches = {}
        info = {"coco": "German Shepherd · fetch, and tail-chasing zoomies",
                "mochi": "Ginger cat · play bows, naps on Yuzu's back",
                "yuzu": "Capybara · very chill, loves the hot spring"}
        for key in ("coco", "mochi", "yuzu"):
            conf = self.pc["pets"][key]
            exp = Adw.ExpanderRow(title=conf.get("name") or key.title(), subtitle=info[key])
            prev = Gtk.DrawingArea(content_width=64, content_height=64, valign=Gtk.Align.CENTER)
            prev.set_draw_func(lambda a, cr, w, h, k=key: self.draw_pet_preview(a, cr, w, h, k))
            exp.add_prefix(prev)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(conf.get("on")))
            sw.connect("notify::active", lambda w, _, k=key: self.pet_toggle(k, w.get_active()))
            exp.add_suffix(sw)
            self.pet_switches[key] = sw
            name = Adw.EntryRow(title="Name", text=conf.get("name") or key.title(), show_apply_button=True)
            name.connect("apply", lambda r, k=key, e=exp: self.pet_rename(k, r.get_text(), e))
            exp.add_row(name)
            st = stats.get(key)
            if st:
                for label, field, invert in (("Full", "hunger", True), ("Happy", "happy", False), ("Energy", "energy", False)):
                    v = st.get(field, 50)
                    v = 100 - v if invert else v
                    r = Adw.ActionRow(title=label)
                    bar = Gtk.LevelBar(min_value=0, max_value=100, value=v, hexpand=True, valign=Gtk.Align.CENTER,
                                       width_request=220)
                    r.add_suffix(bar)
                    exp.add_row(r)
                exp.add_row(Adw.ActionRow(title="Memories",
                                          subtitle=f"Petted {st.get('pets', 0)} times · fed {st.get('fed', 0)} · "
                                                   f"played {st.get('played', 0)}"))
            g.add(exp)
        page.add(g)

        g2 = Adw.PreferencesGroup(title="Options")
        self.pets_master = Adw.SwitchRow(title="Show pets", subtitle="Turn this off to hide every pet at once",
                                         active=self.pc.get("enabled", True))
        self.pets_master.connect("notify::active", lambda r, _: self.pet_set("enabled", r.get_active()))
        g2.add(self.pets_master)
        moves = [("follow", "Follow my cursor"), ("roam", "Roam the whole screen"), ("bottom", "Stay at the bottom")]
        mv = Adw.ComboRow(title="Movement", subtitle="Following pets sit just below your cursor, never on top of it",
                          model=Gtk.StringList.new([n for _, n in moves]))
        keys = [k for k, _ in moves]
        mv.set_selected(keys.index(self.pc.get("move", "follow")) if self.pc.get("move", "follow") in keys else 0)
        mv.connect("notify::selected", lambda r, _: self.pet_set("move", keys[r.get_selected()]))
        g2.add(mv)
        sizes = [(0.7, "Small"), (0.95, "Medium"), (1.3, "Large")]
        size = Adw.ComboRow(title="Size", model=Gtk.StringList.new([n for _, n in sizes]))
        cur = min(range(len(sizes)), key=lambda i: abs(sizes[i][0] - self.pc.get("size", 0.7)))
        size.set_selected(cur)
        size.connect("notify::selected", lambda r, _: self.pet_set("size", sizes[r.get_selected()][0]))
        g2.add(size)
        page.add(g2)

        g3 = Adw.PreferencesGroup(title="How to play")
        for t, sub in (("Move your mouse", "They follow you and sit just below the cursor, facing you"),
                       ("Click", "Pet them: hearts and a happy hop"),
                       ("Double-click", "Trick: Coco chases her tail in circles, Mochi does a play bow, Yuzu yawns"),
                       ("Right-click", "Menu: feed, play ball or yarn, treat, nap or wake, zoomies or trick, hot spring (Yuzu), call everyone"),
                       ("Drag", "Carry them anywhere on the screen"),
                       ("Scroll over a pet", "Brush them: sparkles and purring"),
                       ("Click the ball", "Kick it again: everyone chases it, Coco brings it back to you"),
                       ("On their own", "They nap curled up, beg when hungry, visit each other, and Mochi naps on Yuzu")):
            g3.add(Adw.ActionRow(title=t, subtitle=sub))
        page.add(g3)

    def draw_pet_preview(self, area, cr, w, h, key):
        import pixelart
        surf = area.get_native().get_surface() if area.get_native() else None
        sc = surf.get_scale() if surf else 1.0
        pixelart.draw(cr, key, "front", "sit", 0, 1, w / 2, h - 2, round(2 * sc) / sc, dscale=sc)

    def pet_save(self):
        self.P.save_conf(self.pc)
        subprocess.Popen([os.path.join(HOME, ".local/bin/pets"), "start"])

    def pet_set(self, field, value):
        self.pc[field] = value
        self.pet_save()

    def pet_toggle(self, key, on):
        self.pc["pets"][key]["on"] = on
        if on:
            self.pc["enabled"] = True
            if not self.pets_master.get_active():
                self.pets_master.set_active(True)
        self.pet_save()
        name = self.pc["pets"][key].get("name") or key.title()
        self.toasts.add_toast(Adw.Toast(title=f"{name} is {'out to play' if on else 'resting'}", timeout=2))

    def pet_rename(self, key, text, exp):
        text = text.strip()[:20] or key.title()
        self.pc["pets"][key]["name"] = text
        exp.set_title(text)
        self.pet_save()

    def pets_all(self, on):
        for sw in self.pet_switches.values():
            sw.set_active(on)

    # ------------------------------------------------------------------ widgets
    def build_widgets(self, page):
        import widgets as W
        self.W = W
        self.wc = W.load_conf()
        g = Adw.PreferencesGroup(title="Desktop widgets",
                                 description="They live on the wallpaper of an empty workspace, use your theme colors "
                                             "and hide while Gaming mode is on.")
        arrange = Gtk.Button(label="Arrange on desktop", valign=Gtk.Align.CENTER)
        arrange.add_css_class("suggested-action")
        arrange.connect("clicked", lambda *_: self.widgets_arrange())
        g.set_header_suffix(arrange)
        self.w_master = Adw.SwitchRow(title="Show widgets", subtitle="Turn this off to hide them all at once",
                                      active=self.wc.get("enabled", True))
        self.w_master.connect("notify::active", lambda r, _: self.w_set(enabled=r.get_active()))
        g.add(self.w_master)
        only = Adw.SwitchRow(title="Only on an empty desktop",
                             subtitle="Widgets disappear while a workspace has windows, so they never sit behind "
                                      "(or show through) your apps",
                             active=self.wc.get("desktop_only", True))
        only.connect("notify::active", lambda r, _: self.w_set(desktop_only=r.get_active()))
        g.add(only)
        self.w_switches = {}
        for key, (title, sub) in W.WIDGETS.items():
            cfg = self.wc["widgets"][key]
            if key == "media":
                row = Adw.ExpanderRow(title=title, subtitle=sub)
                hide = Adw.SwitchRow(title="Hide when nothing is playing", active=cfg.get("hide_idle", True))
                hide.connect("notify::active", lambda r, _: self.w_widget("media", hide_idle=r.get_active()))
                row.add_row(hide)
            else:
                row = Adw.ActionRow(title=title, subtitle=sub)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(cfg.get("on")))
            sw.connect("notify::active", lambda w, _, k=key: self.w_widget(k, on=w.get_active()))
            row.add_suffix(sw)
            if isinstance(row, Adw.ActionRow):
                row.set_activatable_widget(sw)
            self.w_switches[key] = sw
            g.add(row)
        page.add(g)

        gs = Adw.PreferencesGroup(title="Widget style", description="One look for every widget, shown on your wallpaper")
        self.w_theme_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                        min_children_per_line=3, row_spacing=10, column_spacing=10, homogeneous=True)
        gs.add(self.w_theme_flow)
        sizes = list(W.SIZES)
        size = Adw.ComboRow(title="Size", model=Gtk.StringList.new([k.title() for k in sizes]))
        size.set_selected(sizes.index(self.wc.get("size", "medium")) if self.wc.get("size") in sizes else 1)
        size.connect("notify::selected", lambda r, _: self.w_set(size=sizes[r.get_selected()]))
        gs.add(size)
        h24 = Adw.SwitchRow(title="24-hour clock", active=self.wc.get("h24", True))
        h24.connect("notify::active", lambda r, _: (self.w_set(h24=r.get_active()), self.fill_clock_styles()))
        gs.add(h24)
        page.add(gs)

        gc = Adw.PreferencesGroup(title="Clock style", description="Turns the clock widget on if it is off")
        self.w_clock_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                        min_children_per_line=3, row_spacing=10, column_spacing=10, homogeneous=True)
        gc.add(self.w_clock_flow)
        page.add(gc)

        gp = Adw.PreferencesGroup(title="Positions")
        reset = Adw.ActionRow(title="Put every widget back in its default spot", activatable=True)
        reset.add_suffix(Gtk.Image.new_from_icon_name("edit-undo-symbolic"))
        reset.connect("activated", lambda *_: self.widgets_reset())
        gp.add(reset)
        page.add(gp)
        self.fill_widget_themes()
        self.fill_clock_styles()

    def pick_card(self, draw, w, h, title, current, on_pick, tooltip=None):
        area = Gtk.DrawingArea(content_width=w, content_height=h)
        area.set_draw_func(draw)
        name = Gtk.Label(label=title, xalign=0, ellipsize=3)
        name.add_css_class("card-name")
        c = self.card([area, name], current, "pick-card")
        if tooltip:
            c.set_tooltip_text(tooltip)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: on_pick())
        c.add_controller(click)
        c.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        return c

    def fill_widget_themes(self):
        while (ch := self.w_theme_flow.get_first_child()):
            self.w_theme_flow.remove(ch)
        for key, (label, desc) in self.W.THEMES.items():
            self.w_theme_flow.append(self.pick_card(
                lambda a, cr, w, h, k=key: self.draw_widget_theme(cr, w, h, k), 170, 96, label,
                self.wc.get("theme", "glass") == key, lambda k=key: self.w_pick_theme(k), desc))

    def fill_clock_styles(self):
        while (ch := self.w_clock_flow.get_first_child()):
            self.w_clock_flow.remove(ch)
        cur = self.wc["widgets"]["clock"].get("style", "stacked")
        for key, (label, desc) in self.W.CLOCK_STYLES.items():
            self.w_clock_flow.append(self.pick_card(
                lambda a, cr, w, h, k=key: self.draw_clock_style(cr, w, h, k), 170, 110, label,
                cur == key, lambda k=key: self.w_pick_clock(k), desc))

    def w_colors(self, theme):
        cols = {k: D.read_color(k) for k in ("surface", "surface_container", "surface_container_lowest", "on_surface",
                                             "primary", "on_primary", "primary_container", "on_primary_container",
                                             "secondary", "tertiary", "outline_variant")}
        if theme == "paper":
            return {"bg": _hex("#F4EBDD"), "fg": _hex("#2A1E1A"), "ac": _hex("#B3122E"), "border": None,
                    "track": _hex("#D9C8B0"), "a2": _hex("#C97B2A"), "a3": _hex("#5C7A5A")}
        if theme == "accent":
            return {"bg": _hex(cols["primary_container"], 0.94), "fg": _hex(cols["on_primary_container"]),
                    "ac": _hex(cols["on_primary_container"]), "border": None, "track": _hex(cols["primary"], .5),
                    "a2": _hex(cols["on_primary_container"]), "a3": _hex(cols["on_primary_container"])}
        bg = {"glass": _hex(cols["surface"], 0.58), "solid": _hex(cols["surface_container"]), "outline": None,
              "neon": _hex(cols["surface_container_lowest"], 0.74), "bare": None}.get(theme)
        border = {"outline": _hex(cols["primary"], 0.85), "neon": _hex(cols["primary"]),
                  "solid": _hex(cols["outline_variant"])}.get(theme)
        return {"bg": bg, "fg": _hex(cols["on_surface"]), "ac": _hex(cols["primary"]), "border": border,
                "track": _hex(cols["outline_variant"], .6), "a2": _hex(cols["secondary"]), "a3": _hex(cols["tertiary"])}

    def draw_widget_card(self, cr, x, y, w, h, theme, cols):
        if theme == "neon":
            for i in range(6, 0, -1):
                _round_rect(cr, x - i, y - i, w + 2 * i, h + 2 * i, 14 + i)
                cr.set_source_rgba(*cols["ac"][:3], 0.05)
                cr.fill()
        if cols["bg"]:
            _round_rect(cr, x, y, w, h, 14)
            cr.set_source_rgba(*cols["bg"])
            cr.fill()
        if cols["border"]:
            _round_rect(cr, x, y, w, h, 14)
            cr.set_source_rgba(*cols["border"])
            cr.set_line_width(2 if theme == "outline" else 1)
            cr.stroke()

    def draw_widget_theme(self, cr, w, h, theme):
        paint_backdrop(cr, w, h, blur=0, dim=0.9)
        cols = self.w_colors(theme)
        x, y, cw, ch = 14, 14, w - 28, h - 28
        if theme == "glass":        # blurred wallpaper behind the card
            cr.save()
            _round_rect(cr, x, y, cw, ch, 14)
            cr.clip()
            pb = wallpaper_pixbuf(int(w), int(h), 3)
            if pb:
                Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
                cr.paint()
            cr.restore()
        self.draw_widget_card(cr, x, y, cw, ch, theme, cols)
        _text(cr, time.strftime("%H:%M"), x + 16, y + ch * 0.42, 26, cols["fg"], bold=True, anchor="left")
        _text(cr, time.strftime("%A").upper(), x + 17, y + ch * 0.78, 9, cols["ac"], bold=True, anchor="left")
        for i, frac in enumerate((0.7, 0.4)):
            bx, by, bw = x + cw * 0.6, y + ch * (0.36 + i * 0.3), cw * 0.32
            _round_rect(cr, bx, by, bw, 5, 2.5)
            cr.set_source_rgba(*cols["track"])
            cr.fill()
            _round_rect(cr, bx, by, bw * frac, 5, 2.5)
            cr.set_source_rgba(*cols["ac"])
            cr.fill()

    def draw_clock_style(self, cr, w, h, style):
        theme = self.wc.get("theme", "glass")
        paint_backdrop(cr, w, h, blur=2, dim=0.75)
        cols = self.w_colors(theme)
        fg, ac = cols["fg"], cols["ac"]
        if theme in ("outline", "bare", "glass") or cols["bg"] is None:
            fg, ac = (1, 1, 1, 1), _hex(D.read_color("primary"))
        h24 = self.wc.get("h24", True)
        t = time.localtime()
        hm = time.strftime("%H:%M" if h24 else "%I:%M", t)
        cx, cy = w / 2, h / 2
        if style == "stacked":
            _text(cr, time.strftime("%H" if h24 else "%I", t), cx, cy - 20, 34, fg, bold=True)
            _text(cr, time.strftime("%M", t), cx, cy + 14, 34, ac, bold=True)
            _text(cr, time.strftime("%A").upper(), cx, h - 12, 8, fg)
        elif style == "digital":
            _text(cr, hm, cx, cy - 6, 36, fg, bold=True)
            _text(cr, time.strftime("%A, %d %B"), cx, cy + 26, 10, ac, bold=True)
        elif style == "analog":
            r = min(w, h) / 2 - 10
            cr.set_source_rgba(*fg[:3], 0.5)
            cr.set_line_width(1.5)
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.stroke()
            for i in range(12):
                a = i / 12 * 2 * math.pi
                cr.move_to(cx + math.sin(a) * (r - 7), cy - math.cos(a) * (r - 7))
                cr.line_to(cx + math.sin(a) * (r - 2), cy - math.cos(a) * (r - 2))
                cr.set_source_rgba(*fg)
                cr.set_line_width(2)
                cr.stroke()
            cr.set_line_cap(1)
            for ang, ln, lw, col in ((((t.tm_hour % 12) + t.tm_min / 60) / 12, .5, 4, fg),
                                     (t.tm_min / 60, .78, 2.5, fg), (t.tm_sec / 60, .85, 1.2, ac)):
                a = ang * 2 * math.pi
                cr.move_to(cx, cy)
                cr.line_to(cx + math.sin(a) * r * ln, cy - math.cos(a) * r * ln)
                cr.set_source_rgba(*col)
                cr.set_line_width(lw)
                cr.stroke()
        elif style == "rings":
            parts = ((t.tm_hour % 24 + t.tm_min / 60) / 24, t.tm_min / 60, t.tm_sec / 60)
            cr.set_line_cap(1)
            for i, (fr, col) in enumerate(zip(parts, (ac, cols["a2"], cols["a3"]))):
                r = min(w, h) / 2 - 10 - i * 9
                cr.set_line_width(6)
                cr.set_source_rgba(*fg[:3], 0.18)
                cr.arc(cx, cy, r, 0, 2 * math.pi)
                cr.stroke()
                cr.set_source_rgba(*col)
                cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + max(fr, .01) * 2 * math.pi)
                cr.stroke()
            _text(cr, hm, cx, cy, 13, fg, bold=True)
        elif style == "words":
            import jtime
            words = jtime.words_time(t).split(" ")
            mid = (len(words) + 1) // 2
            _text(cr, " ".join(words[:mid]), cx, cy - 10, 17, fg, bold=True, fit=w - 20)
            _text(cr, " ".join(words[mid:]), cx, cy + 12, 17, ac, bold=True, fit=w - 20)
        elif style == "kanji":
            import jtime
            _text(cr, jtime.kanji_time(t, h24), cx, cy - 6, 26, fg, family="Noto Serif CJK JP", bold=True, fit=w - 20)
            _text(cr, jtime.kanji_date(t), cx, cy + 24, 10, ac, family="Noto Serif CJK JP", fit=w - 20)
        else:
            _text(cr, f"{hm}  ·  {time.strftime('%a %d %b')}", cx, cy, 14, fg, bold=True)

    def w_save(self):
        self.W.save_conf(self.wc)
        subprocess.Popen([os.path.join(HOME, ".local/bin/widgets"), "start"])

    def w_set(self, **kv):
        self.wc.update(kv)
        self.w_save()

    def w_widget(self, key, **kv):
        self.wc["widgets"][key].update(kv)
        if kv.get("on"):
            self.wc["enabled"] = True
            if not self.w_master.get_active():
                self.w_master.set_active(True)
        self.w_save()

    def w_pick_theme(self, key):
        self.wc["theme"] = key
        self.w_save()
        self.fill_widget_themes()
        self.fill_clock_styles()
        self.toasts.add_toast(Adw.Toast(title=f"Widget style: {self.W.THEMES[key][0]}", timeout=2))

    def w_pick_clock(self, key):
        self.wc["widgets"]["clock"]["style"] = key
        if not self.wc["widgets"]["clock"].get("on"):
            self.w_switches["clock"].set_active(True)    # saves too
        else:
            self.w_save()
        self.fill_clock_styles()
        self.toasts.add_toast(Adw.Toast(title=f"Clock: {self.W.CLOCK_STYLES[key][0]}", timeout=2))

    def widgets_arrange(self):
        self.wc["arrange"] = True
        self.wc["enabled"] = True
        self.w_save()
        self.toasts.add_toast(Adw.Toast(title="Drag the widgets, then click Done at the bottom of the screen",
                                        timeout=4))
        self.minimize()

    def widgets_reset(self):
        for cfg in self.wc["widgets"].values():
            cfg.pop("x", None)
            cfg.pop("y", None)
        self.w_save()
        self.toasts.add_toast(Adw.Toast(title="Widgets moved back to their default spots", timeout=2))

    # ------------------------------------------------------------------ lock screen
    def build_lock(self, page):
        import lockscreen as LK
        self.LK = LK
        self.lc = LK.load()
        g = Adw.PreferencesGroup(title="Lock screen",
                                 description="Shown when you press SUPER+ALT+L, and after a while away from the "
                                             "computer. It uses your theme colors and desktop font.")
        tryit = Gtk.Button(label="Try it", valign=Gtk.Align.CENTER, tooltip_text="Locks the screen now")
        tryit.add_css_class("suggested-action")
        tryit.connect("clicked", lambda *_: self.lock_try())
        g.set_header_suffix(tryit)
        self.lock_flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3,
                                     min_children_per_line=2, row_spacing=10, column_spacing=10, homogeneous=True)
        g.add(self.lock_flow)
        page.add(g)

        go = Adw.PreferencesGroup(title="Background")
        bgs = [("wallpaper", "My wallpaper"), ("image", "A picture I choose"), ("color", "Plain theme color")]
        bgrow = Adw.ComboRow(title="Background", model=Gtk.StringList.new([n for _, n in bgs]))
        bgrow.set_selected([k for k, _ in bgs].index(self.lc.get("background", "wallpaper")))
        go.add(bgrow)
        self.lock_pic = Adw.ActionRow(title="Picture", subtitle=self.lc.get("image") or "None chosen yet",
                                      activatable=True)
        self.lock_pic.add_suffix(Gtk.Image.new_from_icon_name("document-open-symbolic"))
        self.lock_pic.connect("activated", lambda *_: self.lock_choose_picture())
        self.lock_pic.set_visible(self.lc.get("background") == "image")
        go.add(self.lock_pic)
        bgrow.connect("notify::selected", lambda r, _: (self.lock_pic.set_visible(bgs[r.get_selected()][0] == "image"),
                                                        self.lock_set(background=bgs[r.get_selected()][0])))
        blurs = list(LK.BLUR)
        blur = Adw.ComboRow(title="Blur", model=Gtk.StringList.new([LK.BLUR[k][2] for k in blurs]))
        blur.set_selected(blurs.index(self.lc.get("blur", "medium")))
        blur.connect("notify::selected", lambda r, _: self.lock_set(blur=blurs[r.get_selected()]))
        go.add(blur)
        dim = Adw.SpinRow.new_with_range(20, 100, 5)
        dim.set_title("Brightness")
        dim.set_subtitle("How bright the background stays, in percent")
        dim.set_value(round(float(self.lc.get("dim", 0.6)) * 100))
        dim.connect("notify::value", lambda r, _: self.lock_set(dim=r.get_value() / 100))
        go.add(dim)
        page.add(go)

        gi = Adw.PreferencesGroup(title="What it shows")
        for key, title, sub in (("h24", "24-hour clock", None),
                                ("greeting", "Greeting", "“Good evening, Name”, or your own words below"),
                                ("media", "Now playing", "The song or video that is playing"),
                                ("weather", "Weather", "Top-right corner"),
                                ("battery", "Battery", "Bottom-right corner, on laptops")):
            r = Adw.SwitchRow(title=title, active=bool(self.lc.get(key, LK.DEFAULTS[key])))
            if sub:
                r.set_subtitle(sub)
            r.connect("notify::active", lambda row, _, k=key: self.lock_set(**{k: row.get_active()}))
            gi.add(r)
        msg = Adw.EntryRow(title="Your own greeting (leave empty for the automatic one)",
                           text=self.lc.get("greeting_text", ""), show_apply_button=True)
        msg.connect("apply", lambda r: self.lock_set(greeting_text=r.get_text().strip()[:80]))
        gi.add(msg)
        page.add(gi)
        self.fill_lock_layouts()

    def fill_lock_layouts(self):
        while (ch := self.lock_flow.get_first_child()):
            self.lock_flow.remove(ch)
        for key, (label, desc) in self.LK.LAYOUTS.items():
            self.lock_flow.append(self.pick_card(
                lambda a, cr, w, h, k=key: self.draw_lock(cr, w, h, k), 240, 135, label,
                self.lc.get("layout") == key, lambda k=key: self.lock_set(layout=k), desc))

    def draw_lock(self, cr, w, h, layout):
        c = self.lc
        blur = {"off": 0, "light": 1, "medium": 2, "strong": 3}.get(c.get("blur"), 2)
        if c.get("background") == "color":
            _round_rect(cr, 0, 0, w, h, 12)
            cr.set_source_rgba(*_hex(D.read_color("surface")))
            cr.fill()
        else:
            paint_backdrop(cr, w, h, blur=blur, dim=float(c.get("dim", 0.6)))
        fg, ac = _hex(D.read_color("on_surface")), _hex(D.read_color("primary"))
        dimc = _hex(D.read_color("on_surface_variant"))
        s = w / 1920 * 1.6
        hm = time.strftime("%H:%M" if c.get("h24", True) else "%I:%M")
        date = time.strftime("%A, %d %B")

        def field(x, y, fw, fh=None):
            fh = fh or 52 * s
            _round_rect(cr, x - fw / 2, y - fh / 2, fw, fh, min(14 * s * 2, fh / 2))
            cr.set_source_rgba(*_hex(D.read_color("surface_container_high")))
            cr.fill_preserve()
            cr.set_source_rgba(*ac)
            cr.set_line_width(1.2)
            cr.stroke()
        cx, cy = w / 2, h / 2
        if layout == "center":
            _text(cr, hm, cx, cy - 26, 30, fg, bold=True)
            _text(cr, date, cx, cy - 2, 8, ac)
            field(cx, cy + 24, 110)
        elif layout == "side":
            _text(cr, hm, 14, h - 58, 40, fg, bold=True, anchor="left")
            _text(cr, date, 16, h - 30, 8, ac, anchor="left")
            field(14 + 55, h - 12, 110, 13)
        elif layout == "kanji":
            import jtime
            t = jtime.kanji_time(time.localtime(), c.get("h24", True))
            step = min(18, (h - 24) / max(1, len(t)))
            for i, ch in enumerate(t):
                _text(cr, ch, w - 40, 14 + step / 2 + i * step, step * 0.85, fg, family="Noto Serif CJK JP", bold=True)
            dt = jtime.kanji_date(time.localtime()).split(" ")[0]
            for i, ch in enumerate(dt[:7]):
                _text(cr, ch, w - 16, 24 + i * 12, 8, ac, family="Noto Serif CJK JP")
            _text(cr, f"{hm} · {time.strftime('%A')}", 10, 12, 7, dimc, anchor="left")
            field(cx, h - 18, 100, 13)
        elif layout == "card":
            _round_rect(cr, cx - 52, cy - 58, 104, 116, 12)
            cr.set_source_rgba(*_hex(D.read_color("surface"), 0.72))
            cr.fill_preserve()
            cr.set_source_rgba(*ac[:3], 0.4)
            cr.set_line_width(1)
            cr.stroke()
            cr.arc(cx, cy - 34, 13, 0, 2 * math.pi)
            cr.set_source_rgba(*ac)
            cr.fill()
            _text(cr, hm, cx, cy, 20, fg, bold=True)
            _text(cr, date, cx, cy + 18, 6.5, ac)
            field(cx, cy + 38, 76, 12)
        else:
            _text(cr, hm, cx, 16, 11, fg, bold=True)
            field(cx, cy, 84, 14)
        if c.get("battery", True) and layout != "minimal":
            _text(cr, "▮ 78%", w - 8, h - 8, 6, dimc, anchor="right")
        if c.get("weather"):
            _text(cr, "☀ 21°", w - 8, 9, 6, dimc, anchor="right")

    def lock_set(self, **kv):
        self.lc.update(kv)

        def work():
            self.LK.save(self.lc)
            self.LK.build(self.lc)
            GLib.idle_add(lambda: (self.fill_lock_layouts(),
                                   self.toasts.add_toast(Adw.Toast(title="Lock screen updated", timeout=1)), False)[2])
        threading.Thread(target=work, daemon=True).start()

    def lock_choose_picture(self):
        dlg = Gtk.FileDialog(title="Choose a lock screen picture")
        f = Gtk.FileFilter()
        f.set_name("Pictures")
        f.add_mime_type("image/png")
        f.add_mime_type("image/jpeg")
        f.add_mime_type("image/webp")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(f)
        dlg.set_filters(filters)
        pics = Gio.File.new_for_path(os.path.join(HOME, "Pictures"))
        if pics.query_exists(None):
            dlg.set_initial_folder(pics)

        def done(d, res):
            try:
                path = d.open_finish(res).get_path()
            except GLib.Error:
                return
            self.lock_pic.set_subtitle(path)
            self.lock_set(image=path, background="image")
        dlg.open(self, None, done)

    def lock_try(self):
        self.toasts.add_toast(Adw.Toast(title="Type your password to come back", timeout=3))
        GLib.timeout_add(700, lambda: (subprocess.Popen(["hyprlock"]), False)[1])

    def toggle_feature(self, module, on):
        s = D.load()
        hidden = set(s.get("hidden_modules", []))
        (hidden.discard if on else hidden.add)(module)
        s["hidden_modules"] = sorted(hidden)
        D.save(s)
        # debounce: flipping several switches quickly rebuilds the bar once
        if self._feat_timer:
            GLib.source_remove(self._feat_timer)
        self._feat_timer = GLib.timeout_add(450, self.rebuild_bar)

    def rebuild_bar(self):
        self._feat_timer = 0

        def work():
            D.build_waybar()
            D.restart_waybar()
        threading.Thread(target=work, daemon=True).start()
        self.toasts.add_toast(Adw.Toast(title="Bar updated", timeout=1))
        return False

    def show_all_features(self):
        for r in self.feature_rows.values():
            r.set_active(True)

    def pick_theme(self, key):
        args = ["theme", key] + (["--wall"] if self.match.get_active() and key != "dynamic" else [])
        self.apply(args, f"Theme: {D.THEMES[key]['label']}")

    def on_count(self, row, _):
        s = D.load()
        s["workspace_count"] = int(row.get_value())
        D.save(s)
        self.apply(["build"], None, restart=True)

    def apply(self, args, msg, restart=False):
        self.toasts.add_toast(Adw.Toast(title="Applying…", timeout=1))

        def work():
            subprocess.run([CTL] + args, capture_output=True)
            if restart:
                subprocess.run(["pkill", "-SIGUSR2", "waybar"])
            GLib.idle_add(done)

        def done():
            self.s = D.load()
            if "theme" in self._built_tabs:
                self.fill_themes()
            if "workspaces" in self._built_tabs:
                self.fill_ws()
            if msg:
                self.toasts.add_toast(Adw.Toast(title=msg, timeout=2))
        threading.Thread(target=work, daemon=True).start()


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="dev.local.Appearance", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        if self.props.active_window:
            self.props.active_window.close()
            return
        prov = Gtk.CssProvider()
        prov.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Window(self).present()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv[:1]))
