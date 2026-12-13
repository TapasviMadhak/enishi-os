#!/usr/bin/env python3
"""Wallpaper Engine — gallery for images, animated GIFs and video wallpapers.

Every wallpaper change re-themes the whole desktop (matugen). Backend: ~/.local/bin/wallpaper
Settings: ~/.config/wallpaper-engine/settings.json
"""
import hashlib
import json
import os
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/wallpaper-engine/settings.json")
THUMBS = os.path.join(HOME, ".cache/wallpaper-engine/thumbs")
STATE = os.path.join(HOME, ".cache/wallpaper_path")
BACKEND = os.path.join(HOME, ".local/bin/wallpaper")
VIDEO = (".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v")
IMAGE = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif")
SCHEMES = [("scheme-tonal-spot", "Tonal spot (balanced)"), ("scheme-vibrant", "Vibrant"),
           ("scheme-expressive", "Expressive"), ("scheme-fidelity", "Fidelity (true to image)"),
           ("scheme-content", "Content"), ("scheme-rainbow", "Rainbow"),
           ("scheme-fruit-salad", "Fruit salad"), ("scheme-neutral", "Neutral"),
           ("scheme-monochrome", "Monochrome")]
TRANSITIONS = ["grow", "wipe", "wave", "outer", "center", "fade", "any", "random", "none"]

CSS = b"""
.wall-card { border-radius: 14px; padding: 6px; }
.wall-card picture { border-radius: 10px; }
.wall-card.current { background: alpha(@accent_bg_color, 0.25); box-shadow: inset 0 0 0 2px @accent_bg_color; }
.badge { font-size: 0.7em; font-weight: bold; padding: 1px 7px; border-radius: 6px;
         background: @accent_bg_color; color: @accent_fg_color; }
.wall-name { font-size: 0.85em; }
"""


def load_conf():
    try:
        return json.load(open(CONF))
    except Exception:  # noqa: BLE001
        return {}


def save_conf(c):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    json.dump(c, open(CONF, "w"), indent=2)


def folder(c):
    return os.path.expanduser(c.get("folder", "~/Pictures/Wallpapers"))


def kind(path):
    p = path.lower()
    if p.endswith(VIDEO):
        return "video"
    if p.endswith(".gif"):
        return "gif"
    return "image"


def thumb_for(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    h = hashlib.sha1(f"{os.path.realpath(path)}{st.st_mtime}".encode()).hexdigest()
    out = os.path.join(THUMBS, h + ".png")
    if os.path.exists(out):
        return out
    os.makedirs(THUMBS, exist_ok=True)
    src = path
    try:
        if kind(path) == "video":
            tmp = out + ".frame.png"
            subprocess.run(["ffmpegthumbnailer", "-i", path, "-o", tmp, "-s", "480", "-t", "15%"],
                           capture_output=True, timeout=30)
            src = tmp
        else:
            src = path + "[0]"
        subprocess.run(["magick", src, "-thumbnail", "480x270^", "-gravity", "center",
                        "-extent", "480x270", out], capture_output=True, timeout=60)
        if kind(path) == "video" and os.path.exists(out + ".frame.png"):
            os.remove(out + ".frame.png")
    except Exception:  # noqa: BLE001
        return None
    return out if os.path.exists(out) else None


class Card(Gtk.Box):
    def __init__(self, win, path):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.path = path
        self.add_css_class("wall-card")
        overlay = Gtk.Overlay()
        self.pic = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self.pic.set_size_request(224, 126)
        overlay.set_child(self.pic)
        self.spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        overlay.add_overlay(self.spinner)
        k = kind(path)
        if k != "image":
            badge = Gtk.Label(label="VIDEO" if k == "video" else "GIF",
                              halign=Gtk.Align.START, valign=Gtk.Align.START, margin_start=6, margin_top=6)
            badge.add_css_class("badge")
            overlay.add_overlay(badge)
        self.append(overlay)
        name = os.path.splitext(os.path.basename(path))[0]
        lbl = Gtk.Label(label=name, ellipsize=3, max_width_chars=24)
        lbl.add_css_class("wall-name")
        self.append(lbl)
        self.set_tooltip_text(f"{os.path.basename(path)}\nClick: set as wallpaper · Right-click: delete")

        click = Gtk.GestureClick(button=0)
        click.connect("released", lambda g, n, x, y: win.on_card_click(self, g.get_current_button()))
        self.add_controller(click)

    def set_thumb(self, file):
        self.spinner.set_visible(False)
        if file:
            self.pic.set_filename(file)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Wallpaper Engine", default_width=1180, default_height=780)
        self.conf = load_conf()
        self.cards = []
        self.busy = False

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END, show_sidebar=os.environ.get("WE_SETTINGS") == "1",
                                          max_sidebar_width=340, min_sidebar_width=300)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()

        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add wallpapers (images, GIFs, videos)")
        add.connect("clicked", self.on_add)
        hb.pack_start(add)
        rnd = Gtk.Button(icon_name="media-playlist-shuffle-symbolic", tooltip_text="Random wallpaper")
        rnd.connect("clicked", lambda *_: self.run_backend(["--random"], "Random wallpaper"))
        hb.pack_start(rnd)
        fld = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Open wallpaper folder")
        fld.connect("clicked", lambda *_: subprocess.Popen(["xdg-open", folder(self.conf)]))
        hb.pack_start(fld)

        self.filter = Adw.ToggleGroup()
        for name, label in (("all", "All"), ("image", "Images"), ("live", "Animated / video")):
            self.filter.add(Adw.Toggle(name=name, label=label))
        self.filter.set_active_name("all")
        self.filter.connect("notify::active-name", lambda *_: self.apply_filter())
        # collections = the file-name prefix before the first "-" (live- ignored), e.g. kitsune-dawn.png
        labels = {"kitsune": "Kitsune", "cachyos": "CachyOS", "lofi": "Lofi", "ink": "Ink", "catppuccin": "Catppuccin",
                  "tokyonight": "Tokyo Night", "gruvbox": "Gruvbox", "nord": "Nord", "rosepine": "Rosé Pine",
                  "everforest": "Everforest", "dracula": "Dracula"}
        tags = {}
        try:
            for f in os.listdir(folder(self.conf)):
                n = f.lower()[5:] if f.lower().startswith("live-") else f.lower()
                if "-" in n:
                    tags[n.split("-", 1)[0]] = tags.get(n.split("-", 1)[0], 0) + 1
        except OSError:
            pass
        self.collections = [("all", "All collections")] + \
            [(t, labels.get(t, t.capitalize())) for t in sorted(tags) if tags[t] >= 2] + [("other", "Other")]
        self.coll = Gtk.DropDown.new_from_strings([c[1] for c in self.collections])
        self.coll.set_tooltip_text("Collection")
        self.coll.connect("notify::selected", lambda *_: self.apply_filter())
        tbox = Gtk.Box(spacing=8)
        tbox.append(self.filter)
        tbox.append(self.coll)
        hb.set_title_widget(tbox)

        settings_btn = Gtk.ToggleButton(icon_name="emblem-system-symbolic", tooltip_text="Settings")
        settings_btn.bind_property("active", self.split, "show-sidebar",
                                   GObject.BindingFlags.BIDIRECTIONAL)
        hb.pack_end(settings_btn)
        more = Gtk.MenuButton(icon_name="web-browser-symbolic", tooltip_text="Get more wallpapers")
        m = Gio.Menu()
        m.append("Wallhaven (images)", "win.site::https://wallhaven.cc/toplist")
        m.append("MoeWalls (live / video)", "win.site::https://moewalls.com/")
        m.append("MotionBGs (live / video)", "win.site::https://motionbgs.com/")
        more.set_menu_model(m)
        hb.pack_end(more)
        site = Gio.SimpleAction.new("site", GLib.VariantType.new("s"))
        site.connect("activate", lambda a, v: subprocess.Popen(["xdg-open", v.get_string()]))
        self.add_action(site)
        tv.add_top_bar(hb)

        self.flow = Gtk.FlowBox(valign=Gtk.Align.START, max_children_per_line=4, min_children_per_line=4,
                                selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                row_spacing=6, column_spacing=6, margin_start=12, margin_end=12,
                                margin_top=12, margin_bottom=12)
        self.flow.set_filter_func(self.filter_func)
        self._cols = 0
        self.flow.add_tick_callback(self.fit_columns)
        sc = Gtk.ScrolledWindow(vexpand=True, child=self.flow)
        self.stack = Gtk.Stack()
        self.stack.add_named(sc, "grid")
        empty = Adw.StatusPage(icon_name="image-x-generic-symbolic", title="No wallpapers yet",
                               description="Click + to add images, GIFs or videos.\nDrag and drop files here works too.")
        self.stack.add_named(empty, "empty")
        tv.set_content(self.stack)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.on_drop)
        self.stack.add_controller(drop)

        self.split.set_content(tv)
        self.split.set_sidebar(self.build_settings())
        self.toasts.set_child(self.split)
        self.set_content(self.toasts)

        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", lambda c, kv, *_: (self.close(), True)[1] if kv == Gdk.KEY_Escape else False)
        self.add_controller(kc)
        self.reload()

    # ------------------------------------------------------------ settings panel
    def build_settings(self):
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar(show_title=False, show_end_title_buttons=False))
        page = Adw.PreferencesPage()
        c = self.conf

        g = Adw.PreferencesGroup(title="Colors", description="The whole desktop is themed from the wallpaper")
        self.scheme = Adw.ComboRow(title="Color style", model=Gtk.StringList.new([s[1] for s in SCHEMES]))
        ids = [s[0] for s in SCHEMES]
        self.scheme.set_selected(ids.index(c.get("scheme")) if c.get("scheme") in ids else 0)
        self.scheme.connect("notify::selected", lambda *_: self.set_and_retheme("scheme", ids[self.scheme.get_selected()]))
        g.add(self.scheme)
        dark = Adw.SwitchRow(title="Dark mode", active=c.get("mode", "dark") == "dark")
        dark.connect("notify::active", lambda r, _: self.set_and_retheme("mode", "dark" if r.get_active() else "light"))
        g.add(dark)
        page.add(g)

        g2 = Adw.PreferencesGroup(title="Slideshow")
        ss = Adw.SwitchRow(title="Change wallpaper automatically", active=bool(c.get("slideshow")))
        ss.connect("notify::active", lambda r, _: self.set_slideshow(r.get_active(), None))
        g2.add(ss)
        iv = Adw.SpinRow.new_with_range(1, 1440, 5)
        iv.set_title("Every (minutes)")
        iv.set_value(c.get("interval_minutes", 30))
        iv.connect("notify::value", lambda r, _: self.set_slideshow(None, int(r.get_value())))
        g2.add(iv)
        page.add(g2)

        fits = [("fill", "Fullscreen (fill)"), ("fit", "Fit whole picture"), ("stretch", "Stretch")]
        fit = Adw.ComboRow(title="Image fit", subtitle="Fullscreen fills the screen edge to edge; Fit shows the whole picture with soft edges",
                           model=Gtk.StringList.new([f[1] for f in fits]))
        keys = [f[0] for f in fits]
        fit.set_selected(keys.index(c.get("fit", "fill")) if c.get("fit", "fill") in keys else 0)
        fit.connect("notify::selected", lambda r, _: (self.set_conf("fit", keys[r.get_selected()]),
                                                      self.run_backend(["--refit"], None)))
        g.add(fit)

        g3 = Adw.PreferencesGroup(title="Animation and video")
        tr = Adw.ComboRow(title="Transition", model=Gtk.StringList.new(TRANSITIONS))
        tr.set_selected(TRANSITIONS.index(c.get("transition", "grow")) if c.get("transition", "grow") in TRANSITIONS else 0)
        tr.connect("notify::selected", lambda r, _: self.set_conf("transition", TRANSITIONS[r.get_selected()]))
        g3.add(tr)
        pause = Adw.SwitchRow(title="Pause video while windows are open", subtitle="Animate only on an empty desktop. Keeps the laptop cool: a moving wallpaper behind windows makes the GPU redraw everything",
                              active=c.get("pause_when_covered", True))
        pause.connect("notify::active", lambda r, _: self.set_conf("pause_when_covered", r.get_active(), restart_video=True))
        g3.add(pause)
        audio = Adw.SwitchRow(title="Play video sound", active=c.get("video_audio", False))
        audio.connect("notify::active", lambda r, _: self.set_conf("video_audio", r.get_active(), restart_video=True))
        g3.add(audio)
        page.add(g3)

        g4 = Adw.PreferencesGroup(title="Folder")
        fr = Adw.ActionRow(title="Wallpaper folder", subtitle=folder(c))
        btn = Gtk.Button(icon_name="document-open-symbolic", valign=Gtk.Align.CENTER)
        btn.connect("clicked", lambda *_: self.choose_folder(fr))
        fr.add_suffix(btn)
        g4.add(fr)
        page.add(g4)

        tv.set_content(page)
        return tv

    def set_conf(self, key, val, restart_video=False):
        self.conf[key] = val
        save_conf(self.conf)
        if restart_video:
            cur = self.current()
            if cur and kind(cur) == "video":
                self.run_backend([cur], None)

    def set_and_retheme(self, key, val):
        self.set_conf(key, val)
        self.run_backend(["--retheme"], "Colors regenerated")

    def set_slideshow(self, enabled, minutes):
        if enabled is not None:
            self.conf["slideshow"] = enabled
        if minutes is not None:
            self.conf["interval_minutes"] = minutes
        save_conf(self.conf)
        m = self.conf.get("interval_minutes", 30)
        d = os.path.join(HOME, ".config/systemd/user/wallpaper-slideshow.timer.d")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "interval.conf"), "w") as f:
            f.write(f"[Timer]\nOnActiveSec=\nOnActiveSec={m}min\nOnUnitActiveSec=\nOnUnitActiveSec={m}min\n")
        subprocess.run(["systemctl", "--user", "daemon-reload"])
        if self.conf.get("slideshow"):
            subprocess.run(["systemctl", "--user", "enable", "wallpaper-slideshow.timer"], capture_output=True)
            subprocess.run(["systemctl", "--user", "restart", "wallpaper-slideshow.timer"], capture_output=True)
            self.toast(f"Slideshow on — every {m} min")
        else:
            subprocess.run(["systemctl", "--user", "disable", "--now", "wallpaper-slideshow.timer"], capture_output=True)
            if enabled is False:
                self.toast("Slideshow off")

    def choose_folder(self, row):
        dlg = Gtk.FileDialog(title="Choose wallpaper folder")

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            self.conf["folder"] = f.get_path().replace(HOME, "~", 1)
            save_conf(self.conf)
            row.set_subtitle(folder(self.conf))
            self.reload()
        dlg.select_folder(self, None, done)

    # ------------------------------------------------------------ grid
    def current(self):
        try:
            return open(STATE).read().strip()
        except OSError:
            return ""

    def reload(self):
        while (child := self.flow.get_first_child()):
            self.flow.remove(child)
        self.cards = []
        fdir = folder(self.conf)
        os.makedirs(fdir, exist_ok=True)
        files = []
        for name in sorted(os.listdir(fdir), key=str.lower):
            p = os.path.join(fdir, name)
            if os.path.isfile(p) and name.lower().endswith(VIDEO + IMAGE):
                files.append(p)
        cur = os.path.realpath(self.current()) if self.current() else ""
        for p in files:
            card = Card(self, p)
            if os.path.realpath(p) == cur:
                card.add_css_class("current")
            self.cards.append(card)
            self.flow.append(card)
        self.stack.set_visible_child_name("grid" if files else "empty")
        threading.Thread(target=self.make_thumbs, args=(list(self.cards),), daemon=True).start()

    def make_thumbs(self, cards):
        for card in cards:
            t = thumb_for(card.path)
            GLib.idle_add(card.set_thumb, t)

    def fit_columns(self, widget, _clock):
        """As many ~230px columns as the visible width allows (sidebar open or not); never overflow."""
        vp = widget.get_parent()   # the viewport = visible width, not the (possibly overflowing) grid
        w = vp.get_width() if vp else widget.get_width()
        cols = max(2, min(8, (w - 24) // 236)) if w > 0 else 4
        if cols != self._cols:
            self._cols = cols
            widget.set_min_children_per_line(cols)
            widget.set_max_children_per_line(cols)
        return True

    def filter_func(self, child):
        mode = self.filter.get_active_name()
        path = child.get_child().path
        k = kind(path)
        ok = mode == "all" or (mode == "image" and k == "image") or (mode == "live" and k != "image")
        coll = self.collections[self.coll.get_selected()][0]
        if coll == "all":
            return ok
        known = [c[0] for c in self.collections[1:-1]]
        name = os.path.basename(path).lower()
        if name.startswith("live-"):
            name = name[5:]
        tag = name.split("-", 1)[0]
        return ok and (tag == coll if coll != "other" else tag not in known)

    def apply_filter(self):
        self.flow.invalidate_filter()

    def mark_current(self):
        cur = os.path.realpath(self.current())
        for c in self.cards:
            (c.add_css_class if os.path.realpath(c.path) == cur else c.remove_css_class)("current")

    def on_card_click(self, card, button):
        if button == 3:
            self.confirm_delete(card)
        else:
            self.run_backend([card.path], f"Wallpaper set — desktop re-themed")

    def confirm_delete(self, card):
        dlg = Adw.AlertDialog(heading="Remove wallpaper?", body=os.path.basename(card.path) +
                              "\nThe file will be moved to the trash.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", "Move to trash")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(d, res):
            if d.choose_finish(res) == "delete":
                if os.path.islink(card.path):
                    os.remove(card.path)
                else:
                    Gio.File.new_for_path(card.path).trash(None)
                self.reload()
        dlg.choose(self, None, done)

    def run_backend(self, args, msg):
        if self.busy:
            return
        self.busy = True
        self.toast("Applying…", 1)

        def work():
            r = subprocess.run([BACKEND] + args, capture_output=True, text=True)
            GLib.idle_add(finish, r.returncode)

        def finish(code):
            self.busy = False
            self.mark_current()
            if msg:
                self.toast(msg if code == 0 else "Something went wrong applying the wallpaper")
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ adding files
    def import_files(self, paths):
        fdir = folder(self.conf)
        n = 0
        for p in paths:
            if p and p.lower().endswith(VIDEO + IMAGE):
                dest = os.path.join(fdir, os.path.basename(p))
                if os.path.realpath(p) != os.path.realpath(dest):
                    shutil.copy2(p, dest)
                n += 1
        self.toast(f"Added {n} wallpaper(s)")
        self.reload()

    def on_add(self, *_):
        filt = Gtk.FileFilter(name="Images, GIFs and videos")
        for ext in VIDEO + IMAGE:
            filt.add_suffix(ext[1:])
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        dlg = Gtk.FileDialog(title="Add wallpapers", filters=store)

        def done(d, res):
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return
            self.import_files([files.get_item(i).get_path() for i in range(files.get_n_items())])
        dlg.open_multiple(self, None, done)

    def on_drop(self, target, value, x, y):
        self.import_files([f.get_path() for f in value.get_files()])
        return True

    def toast(self, msg, timeout=2):
        self.toasts.add_toast(Adw.Toast(title=msg, timeout=timeout))


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="dev.local.Wallpapers", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        if self.props.active_window:
            self.props.active_window.close()
            return
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Window(self).present()


if __name__ == "__main__":
    import sys
    sys.exit(App().run(sys.argv[:1]))
