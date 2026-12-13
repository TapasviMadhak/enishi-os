#!/usr/bin/env python3
"""Appearance — color themes, bar styles, workspace numbering, fonts and desktop pets."""
import json
import os
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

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
"""


def read_dynamic_colors():
    keys = ["surface", "surface_container_high", "on_surface", "primary", "secondary", "tertiary", "error"]
    return [D.read_color(k) for k in keys]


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


START_PAGE = sys.argv[1] if len(sys.argv) > 1 else "theme"   # appearance [theme|bar|workspaces]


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

        # ---- pets
        page = Adw.PreferencesPage()
        self.stack.add_titled_with_icon(page, "pets", "Pets", "face-smile-big-symbolic")
        self.build_pets(page)

        tv.set_content(self.stack)
        if START_PAGE in ("theme", "bar", "workspaces", "fonts", "pets"):
            self.stack.set_visible_child_name(START_PAGE)
        self.toasts.set_child(tv)
        self.set_content(self.toasts)
        self.fill_themes()
        self.fill_ws()
        self.fill_fonts()
        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", lambda c, kv, *_: (self.close(), True)[1] if kv == Gdk.KEY_Escape else False)
        self.add_controller(kc)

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
            self.fill_themes()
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
