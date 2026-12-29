#!/usr/bin/env python3
"""Wallpaper Engine — gallery & in-app downloader for images, animated GIFs and video wallpapers.

Every wallpaper change re-themes the whole desktop (matugen). Backend: ~/.local/bin/wallpaper
Settings: ~/.config/wallpaper-engine/settings.json
"""
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk  # noqa: E402

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import wallpaper_sources as sources  # noqa: E402

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/wallpaper-engine/settings.json")
THUMBS = os.path.join(HOME, ".cache/wallpaper-engine/thumbs")
REMOTE_THUMBS = os.path.join(HOME, ".cache/wallpaper-engine/remote-thumbs")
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
PURITIES = [("all", "All Purity"), ("sfw", "SFW"), ("sketchy", "Sketchy"), ("nsfw", "NSFW")]

CSS = b"""
.wall-card { border-radius: 14px; padding: 6px; transition: background 120ms ease; }
.wall-card picture { border-radius: 10px; }
.wall-card.current { background: alpha(@accent_bg_color, 0.25); box-shadow: inset 0 0 0 2px @accent_bg_color; }
.wall-card.selected { background: alpha(@error_color, 0.18); box-shadow: inset 0 0 0 2px @error_color; }
.badge { font-size: 0.7em; font-weight: bold; padding: 1px 7px; border-radius: 6px;
         background: @accent_bg_color; color: @accent_fg_color; }
.badge-nsfw { font-size: 0.7em; font-weight: bold; padding: 1px 7px; border-radius: 6px;
              background: @error_color; color: white; }
.badge-res { font-size: 0.68em; font-weight: 600; padding: 1px 6px; border-radius: 6px;
             background: rgba(0, 0, 0, 0.68); color: white; }
.select-check { min-width: 24px; min-height: 24px; border-radius: 999px;
                background: rgba(0, 0, 0, 0.55); border: 2px solid rgba(255, 255, 255, 0.75);
                color: white; font-size: 12px; font-weight: 800; }
.select-check.checked { background: @error_color; border-color: @error_color; }
.wall-name { font-size: 0.85em; }
.discover-bar { padding: 10px 14px; border-bottom: 1px solid alpha(@window_fg_color, 0.08); }
"""


def set_picture_from_file(pic, path):
    """Load any image (including WebP, AVIF, JPEG, PNG) reliably into a GTK4 Gtk.Picture."""
    if not path or not os.path.isfile(path):
        return
    try:
        pic.set_paintable(Gdk.Texture.new_from_filename(path))
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        pic.set_paintable(Gdk.Texture.new_for_pixbuf(pb))
    except Exception:  # noqa: BLE001
        pass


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


def is_nsfw_file(path):
    base = os.path.basename(path).lower()
    return base.startswith("nsfw-") or base.startswith("nsfw_") or "-nsfw-" in base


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
        self.selected = False
        self.add_css_class("wall-card")
        overlay = Gtk.Overlay()
        self.pic = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self.pic.set_size_request(224, 126)
        overlay.set_child(self.pic)
        self.spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        overlay.add_overlay(self.spinner)

        # Top-left badges (VIDEO/GIF + NSFW)
        badges = Gtk.Box(spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.START, margin_start=6, margin_top=6)
        k = kind(path)
        if k != "image":
            badge = Gtk.Label(label="VIDEO" if k == "video" else "GIF")
            badge.add_css_class("badge")
            badges.append(badge)
        if is_nsfw_file(path):
            nb = Gtk.Label(label="NSFW")
            nb.add_css_class("badge-nsfw")
            badges.append(nb)
        if badges.get_first_child():
            overlay.add_overlay(badges)

        # Top-right multi-select checkmark indicator (shown in selection mode)
        self.check_badge = Gtk.Label(label="", halign=Gtk.Align.END, valign=Gtk.Align.START,
                                     margin_end=6, margin_top=6, visible=False)
        self.check_badge.add_css_class("select-check")
        overlay.add_overlay(self.check_badge)

        self.append(overlay)
        name = os.path.splitext(os.path.basename(path))[0]
        lbl = Gtk.Label(label=name, ellipsize=3, max_width_chars=24)
        lbl.add_css_class("wall-name")
        self.append(lbl)
        self.set_tooltip_text(f"{os.path.basename(path)}\nClick: set wallpaper · Ctrl+Click: multi-select · Right-click: delete")

        click = Gtk.GestureClick(button=0)
        click.connect("released", lambda g, n, x, y: win.on_card_click(self, g.get_current_button(), g.get_current_event_state()))
        self.add_controller(click)

    def set_thumb(self, file):
        self.spinner.set_visible(False)
        if file:
            set_picture_from_file(self.pic, file)

    def set_selection_mode(self, active, selected=False):
        self.selected = selected if active else False
        self.check_badge.set_visible(active)
        self.check_badge.set_label("✓" if self.selected else "")
        if self.selected:
            self.add_css_class("selected")
            self.check_badge.add_css_class("checked")
        else:
            self.remove_css_class("selected")
            self.check_badge.remove_css_class("checked")


class RemoteCard(Gtk.Box):
    def __init__(self, win, item: sources.RemoteWallpaper):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.win = win
        self.item = item
        self.add_css_class("wall-card")

        overlay = Gtk.Overlay()
        self.pic = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        self.pic.set_size_request(224, 126)
        overlay.set_child(self.pic)
        self.spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        overlay.add_overlay(self.spinner)

        top_badges = Gtk.Box(spacing=4, halign=Gtk.Align.START, valign=Gtk.Align.START, margin_start=6, margin_top=6)
        if item.is_live:
            b = Gtk.Label(label="LIVE")
            b.add_css_class("badge")
            top_badges.append(b)
        if item.is_nsfw:
            nb = Gtk.Label(label="NSFW")
            nb.add_css_class("badge-nsfw")
            top_badges.append(nb)
        if top_badges.get_first_child():
            overlay.add_overlay(top_badges)

        if item.resolution:
            rb = Gtk.Label(label=item.resolution, halign=Gtk.Align.END, valign=Gtk.Align.END,
                           margin_end=6, margin_bottom=6)
            rb.add_css_class("badge-res")
            overlay.add_overlay(rb)

        self.append(overlay)

        lbl = Gtk.Label(label=item.title, ellipsize=3, max_width_chars=24, xalign=0)
        lbl.add_css_class("wall-name")
        self.append(lbl)

        btns = Gtk.Box(spacing=6, homogeneous=True)
        self.dl_btn = Gtk.Button(label="Download")
        self.dl_btn.connect("clicked", lambda *_: win.download_remote(self, apply_after=False))
        self.set_btn = Gtk.Button(label="Set")
        self.set_btn.add_css_class("suggested-action")
        self.set_btn.connect("clicked", lambda *_: win.download_remote(self, apply_after=True))
        btns.append(self.dl_btn)
        btns.append(self.set_btn)
        self.append(btns)

    def set_thumb(self, path):
        self.spinner.set_visible(False)
        if path:
            set_picture_from_file(self.pic, path)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Wallpaper Engine", default_width=1180, default_height=780)
        self.conf = load_conf()
        self.cards = []
        self.busy = False
        self.select_mode = False
        self.selected_paths = set()

        # Discover state
        self.discover_page = 1
        self.discover_loading = False
        self.discover_loaded_once = False
        self._discover_gen = 0
        self._suppress_discover = False
        self._cat_entries = sources.SOURCE_CATEGORIES["wallhaven"]

        self.toasts = Adw.ToastOverlay()
        self.split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END,
                                          show_sidebar=os.environ.get("WE_SETTINGS") == "1",
                                          max_sidebar_width=350, min_sidebar_width=300)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()

        # Left header buttons (Library actions)
        self.add_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add wallpapers (images, GIFs, videos)")
        self.add_btn.connect("clicked", self.on_add)
        hb.pack_start(self.add_btn)
        self.rnd_btn = Gtk.Button(icon_name="media-playlist-shuffle-symbolic", tooltip_text="Random wallpaper")
        self.rnd_btn.connect("clicked", lambda *_: self.run_backend(["--random"], "Random wallpaper"))
        hb.pack_start(self.rnd_btn)
        self.fld_btn = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Open wallpaper folder")
        self.fld_btn.connect("clicked", lambda *_: subprocess.Popen(["xdg-open", folder(self.conf)]))
        hb.pack_start(self.fld_btn)

        self.select_btn = Gtk.ToggleButton(icon_name="selection-mode-symbolic",
                                           tooltip_text="Select multiple wallpapers to delete")
        self.select_btn.connect("toggled", self.on_select_mode_toggled)
        hb.pack_start(self.select_btn)

        # Center title widget: Library filters (hidden when in Discover view)
        self.filter = Adw.ToggleGroup()
        for name, label in (("all", "All"), ("image", "Images"), ("live", "Animated / video")):
            self.filter.add(Adw.Toggle(name=name, label=label))
        self.filter.set_active_name("all")
        self.filter.connect("notify::active-name", lambda *_: self.apply_filter())

        self.collections = [("all", "All collections"), ("other", "Other")]
        self.coll = Gtk.DropDown.new_from_strings([c[1] for c in self.collections])
        self.coll.set_tooltip_text("Collection")
        self.coll.connect("notify::selected", lambda *_: self.apply_filter())

        self.lib_title_box = Gtk.Box(spacing=8)
        self.lib_title_box.append(self.filter)
        self.lib_title_box.append(self.coll)

        self.discover_title_lbl = Gtk.Label(label="Discover & Download Wallpapers", css_classes=["title"])

        self.title_stack = Gtk.Stack()
        self.title_stack.add_named(self.lib_title_box, "library")
        self.title_stack.add_named(self.discover_title_lbl, "discover")
        hb.set_title_widget(self.title_stack)

        # Right header buttons: Settings + In-app Discover toggle (no longer opens browser!)
        settings_btn = Gtk.ToggleButton(icon_name="emblem-system-symbolic", tooltip_text="Settings")
        settings_btn.bind_property("active", self.split, "show-sidebar",
                                   GObject.BindingFlags.BIDIRECTIONAL)
        hb.pack_end(settings_btn)

        self.discover_btn = Gtk.ToggleButton(tooltip_text="Browse & download free wallpapers in-app")
        db_box = Gtk.Box(spacing=6)
        db_box.append(Gtk.Image.new_from_icon_name("folder-download-symbolic"))
        db_box.append(Gtk.Label(label="Discover"))
        self.discover_btn.set_child(db_box)
        self.discover_btn.connect("toggled", self.on_discover_toggled)
        hb.pack_end(self.discover_btn)

        tv.add_top_bar(hb)

        # Main view stack: Library vs Discover (Discover & Settings built lazily on first open)
        self.main_stack = Gtk.Stack()
        self.main_stack.add_named(self.build_library_view(), "library")
        self._discover_built = False
        self._settings_built = False
        tv.set_content(self.main_stack)

        self.split.set_content(tv)
        if os.environ.get("WE_SETTINGS") == "1":
            self._ensure_settings()
        self.split.connect("notify::show-sidebar", lambda sp, _p: sp.get_show_sidebar() and self._ensure_settings())
        self.toasts.set_child(self.split)
        self.set_content(self.toasts)

        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", self.on_key_pressed)
        self.add_controller(kc)
        GLib.idle_add(lambda: (self.reload(), False)[1])

    def _ensure_discover(self):
        if not self._discover_built:
            self._discover_built = True
            self.main_stack.add_named(self.build_discover_view(), "discover")

    def _ensure_settings(self):
        if not self._settings_built:
            self._settings_built = True
            self.split.set_sidebar(self.build_settings())

    def on_key_pressed(self, _c, kv, *_):
        if kv == Gdk.KEY_Escape:
            if self.select_mode:
                self.select_btn.set_active(False)
                return True
            if self.discover_btn.get_active():
                self.discover_btn.set_active(False)
                return True
            self.close()
            return True
        return False

    # ------------------------------------------------------------ Library view
    def build_library_view(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.flow = Gtk.FlowBox(valign=Gtk.Align.START, max_children_per_line=4, min_children_per_line=4,
                                selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                row_spacing=6, column_spacing=6, margin_start=12, margin_end=12,
                                margin_top=12, margin_bottom=12)
        self.flow.set_filter_func(self.filter_func)
        self._cols = 0
        self.flow.add_tick_callback(self.fit_columns)
        sc = Gtk.ScrolledWindow(vexpand=True, child=self.flow)
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(sc, "grid")
        empty = Adw.StatusPage(icon_name="image-x-generic-symbolic", title="No wallpapers yet",
                               description="Click + to add local files, drag & drop here, or click Discover to download free wallpapers.")
        self.stack.add_named(empty, "empty")
        box.append(self.stack)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self.on_drop)
        self.stack.add_controller(drop)

        # Multi-select bottom action bar
        self.sel_revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP, reveal_child=False)
        bar = Gtk.ActionBar()
        self.sel_count_lbl = Gtk.Label(label="0 selected", css_classes=["heading"])
        bar.pack_start(self.sel_count_lbl)

        sel_all_btn = Gtk.Button(label="Select All")
        sel_all_btn.connect("clicked", self.on_select_all_visible)
        bar.pack_start(sel_all_btn)

        clear_btn = Gtk.Button(label="Clear")
        clear_btn.connect("clicked", self.on_clear_selection)
        bar.pack_start(clear_btn)

        self.bulk_del_btn = Gtk.Button(label="Delete Selected", sensitive=False)
        self.bulk_del_btn.add_css_class("destructive-action")
        self.bulk_del_btn.connect("clicked", self.on_bulk_delete)
        bar.pack_end(self.bulk_del_btn)

        self.sel_revealer.set_child(bar)
        box.append(self.sel_revealer)
        return box

    # ------------------------------------------------------------ Discover view
    def build_discover_view(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # Top controls bar: Source, Category, Purity (if NSFW enabled), Search
        controls = Gtk.Box(spacing=8)
        controls.add_css_class("discover-bar")

        self.src_drop = Gtk.DropDown.new_from_strings([label for _, label in sources.SOURCES])
        self.src_drop.set_tooltip_text("Wallpaper source")
        self.src_drop.connect("notify::selected", self.on_source_changed)
        controls.append(self.src_drop)

        self.cat_drop = Gtk.DropDown.new_from_strings([label for _, label in self._cat_entries])
        self.cat_drop.set_tooltip_text("Category")
        self.cat_drop.connect("notify::selected", lambda *_: self.start_discover(reset=True))
        controls.append(self.cat_drop)

        self.purity_drop = Gtk.DropDown.new_from_strings([label for _, label in PURITIES])
        self.purity_drop.set_tooltip_text("Content purity filter")
        self.purity_drop.set_visible(bool(self.conf.get("allow_nsfw", False)))
        self.purity_drop.connect("notify::selected", lambda *_: self.start_discover(reset=True))
        controls.append(self.purity_drop)

        self.search_entry = Gtk.SearchEntry(placeholder_text="Search wallpapers (e.g. cyberpunk, anime, samurai, rain)…",
                                            hexpand=True)
        self.search_entry.connect("activate", lambda *_: self.start_discover(reset=True))
        controls.append(self.search_entry)

        search_btn = Gtk.Button(label="Search")
        search_btn.add_css_class("suggested-action")
        search_btn.connect("clicked", lambda *_: self.start_discover(reset=True))
        controls.append(search_btn)

        box.append(controls)

        # Results grid + Load More footer
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_bottom=16)
        self.remote_flow = Gtk.FlowBox(valign=Gtk.Align.START, max_children_per_line=4, min_children_per_line=4,
                                       selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                       row_spacing=8, column_spacing=8, margin_start=12, margin_end=12,
                                       margin_top=12)
        self._rcols = 0
        self.remote_flow.add_tick_callback(self.fit_remote_columns)
        inner.append(self.remote_flow)

        footer = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=6, margin_bottom=12)
        self.discover_spinner = Adw.Spinner(visible=False)
        self.load_more_btn = Gtk.Button(label="Load More", visible=False)
        self.load_more_btn.add_css_class("pill")
        self.load_more_btn.connect("clicked", lambda *_: self.start_discover(reset=False))
        footer.append(self.discover_spinner)
        footer.append(self.load_more_btn)
        inner.append(footer)

        sc = Gtk.ScrolledWindow(vexpand=True, child=inner)
        self.discover_stack = Gtk.Stack(vexpand=True)
        self.discover_stack.add_named(sc, "results")
        self.discover_status = Adw.StatusPage(
            icon_name="folder-download-symbolic",
            title="Discover Free Wallpapers",
            description="Pick a source or search to browse HD images and live video wallpapers.",
        )
        self.discover_stack.add_named(self.discover_status, "status")
        box.append(self.discover_stack)
        return box

    def on_discover_toggled(self, btn):
        active = btn.get_active()
        if active:
            self._ensure_discover()
        self.main_stack.set_visible_child_name("discover" if active else "library")
        self.title_stack.set_visible_child_name("discover" if active else "library")
        for w in (self.add_btn, self.rnd_btn, self.fld_btn, self.select_btn):
            w.set_visible(not active)
        if active:
            if self.select_mode:
                self.select_btn.set_active(False)
            if not self.discover_loaded_once:
                self.discover_loaded_once = True
                self.start_discover(reset=True)

    def _current_source_id(self):
        idx = self.src_drop.get_selected()
        if 0 <= idx < len(sources.SOURCES):
            return sources.SOURCES[idx][0]
        return "wallhaven"

    def on_source_changed(self, *_):
        sid = self._current_source_id()
        self._suppress_discover = True
        try:
            self._cat_entries = sources.SOURCE_CATEGORIES.get(sid, [("", "All")])
            self.cat_drop.set_model(Gtk.StringList.new([label for _, label in self._cat_entries]))
            self.cat_drop.set_selected(0)
            # Show purity selector only for sources that support Sketchy/NSFW AND when NSFW is enabled
            supports_purity = sid in ("wallhaven", "yandere")
            self.purity_drop.set_visible(bool(self.conf.get("allow_nsfw", False)) and supports_purity)
        finally:
            self._suppress_discover = False
        self.start_discover(reset=True)

    def start_discover(self, reset=True):
        if self._suppress_discover:
            return
        if not reset and self.discover_loading:
            return
        self.discover_loading = True
        if reset:
            self._discover_gen += 1
            self.discover_page = 1
            while (child := self.remote_flow.get_first_child()):
                self.remote_flow.remove(child)
        else:
            self.discover_page += 1
        gen = self._discover_gen

        sid = self._current_source_id()
        cidx = self.cat_drop.get_selected()
        cat = self._cat_entries[cidx][0] if 0 <= cidx < len(self._cat_entries) else ""
        pidx = self.purity_drop.get_selected()
        purity = PURITIES[pidx][0] if 0 <= pidx < len(PURITIES) else "sfw"
        allow_nsfw = bool(self.conf.get("allow_nsfw", False))
        query = self.search_entry.get_text().strip()
        page = self.discover_page
        api_key = self.conf.get("wallhaven_api_key", "")

        self.discover_stack.set_visible_child_name("results")
        self.discover_spinner.set_visible(True)
        self.load_more_btn.set_visible(False)

        def worker():
            try:
                items = sources.fetch_wallpapers(
                    source=sid,
                    query=query,
                    category=cat,
                    purity=purity,
                    allow_nsfw=allow_nsfw,
                    page=page,
                    wallhaven_api_key=api_key,
                )
                err = None
            except Exception as exc:  # noqa: BLE001
                items = []
                err = str(exc)
            GLib.idle_add(self._on_discover_results, items, err, reset, sid, gen)

        threading.Thread(target=worker, daemon=True).start()

    def _on_discover_results(self, items, err, reset, sid, gen):
        if gen != self._discover_gen:
            return
        self.discover_loading = False
        self.discover_spinner.set_visible(False)
        if err:
            if reset:
                self.discover_status.set_title("Couldn't fetch wallpapers")
                self.discover_status.set_description(f"{err}\nTry another source or check your internet connection.")
                self.discover_stack.set_visible_child_name("status")
            else:
                self.toast(f"Fetch error: {err}")
            return

        if not items and reset:
            self.discover_status.set_title("No wallpapers found")
            self.discover_status.set_description("Try a different search term, category, or source.")
            self.discover_stack.set_visible_child_name("status")
            return

        new_cards = []
        for item in items:
            card = RemoteCard(self, item)
            self.remote_flow.append(card)
            new_cards.append(card)

        self.load_more_btn.set_visible(len(items) >= 6)
        ua = sources.WIKI_UA if sid == "wikimedia" else sources.BROWSER_UA
        threading.Thread(target=self._load_remote_thumbs, args=(new_cards, ua, gen), daemon=True).start()

    def _load_remote_thumbs(self, cards, ua, gen):
        def fetch_one(card):
            if gen != self._discover_gen:
                return
            p = sources.cache_thumb(card.item.thumb_url, REMOTE_THUMBS, ua=ua)
            if gen == self._discover_gen:
                GLib.idle_add(card.set_thumb, p)

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            pool.map(fetch_one, cards)

    def download_remote(self, card: RemoteCard, apply_after=False):
        card.dl_btn.set_sensitive(False)
        card.set_btn.set_sensitive(False)
        card.dl_btn.set_label("Saving…")
        dest_dir = folder(self.conf)

        def worker():
            try:
                saved = sources.download_wallpaper(card.item, dest_dir)
                err = None
            except Exception as exc:  # noqa: BLE001
                saved = None
                err = str(exc)
            GLib.idle_add(done, saved, err)

        def done(saved, err):
            card.dl_btn.set_sensitive(True)
            card.set_btn.set_sensitive(True)
            if err or not saved:
                card.dl_btn.set_label("Download")
                self.toast(f"Download failed: {err}")
                return
            card.dl_btn.set_label("Saved ✓")
            self.reload()
            if apply_after:
                self.run_backend([saved], f"Downloaded & applied: {card.item.title}")
            else:
                self.toast(f"Downloaded: {os.path.basename(saved)}")

        threading.Thread(target=worker, daemon=True).start()

    def fit_remote_columns(self, widget, _clock):
        vp = widget.get_parent()
        while vp and not isinstance(vp, Gtk.Viewport):
            vp = vp.get_parent()
        w = vp.get_width() if vp else widget.get_width()
        cols = max(2, min(8, (w - 24) // 238)) if w > 0 else 4
        if cols != self._rcols:
            self._rcols = cols
            widget.set_min_children_per_line(cols)
            widget.set_max_children_per_line(cols)
        return True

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

        fits = [("fill", "Fullscreen (fill)"), ("fit", "Fit whole picture"), ("stretch", "Stretch")]
        fit = Adw.ComboRow(title="Image fit", subtitle="Fullscreen fills the screen edge to edge; Fit shows the whole picture with soft edges",
                           model=Gtk.StringList.new([f[1] for f in fits]))
        keys = [f[0] for f in fits]
        fit.set_selected(keys.index(c.get("fit", "fill")) if c.get("fit", "fill") in keys else 0)
        fit.connect("notify::selected", lambda r, _: (self.set_conf("fit", keys[r.get_selected()]),
                                                      self.run_backend(["--refit"], None)))
        g.add(fit)
        page.add(g)

        g_content = Adw.PreferencesGroup(
            title="Content &amp; Discover",
            description="Controls NSFW visibility in both online search and your local library",
        )
        nsfw = Adw.SwitchRow(
            title="Show NSFW content",
            subtitle="Include NSFW wallpapers in Discover search and show local nsfw-* wallpapers",
            active=bool(c.get("allow_nsfw", False)),
        )
        nsfw.connect("notify::active", self.on_nsfw_toggled)
        g_content.add(nsfw)

        wh_key = Adw.EntryRow(
            title="Wallhaven API key (optional)",
            text=c.get("wallhaven_api_key", ""),
        )
        wh_key.set_tooltip_text("Optional free key from wallhaven.cc/settings/account to unlock Wallhaven NSFW (Yande.re NSFW needs no key)")
        wh_key.connect("changed", lambda r: self.set_conf("wallhaven_api_key", r.get_text().strip()))
        g_content.add(wh_key)
        page.add(g_content)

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

    def on_nsfw_toggled(self, row, _):
        allow = row.get_active()
        self.set_conf("allow_nsfw", allow)
        # Update local library filter immediately
        self.apply_filter()
        # Update Discover purity selector visibility & refresh if Discover is open
        if self._discover_built:
            sid = self._current_source_id()
            self.purity_drop.set_visible(allow and sid in ("wallhaven", "yandere"))
            if not allow:
                self.purity_drop.set_selected(1)  # SFW
        if self.discover_btn.get_active():
            self.start_discover(reset=True)
        self.toast("NSFW content enabled" if allow else "NSFW content hidden")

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

    # ------------------------------------------------------------ Multi-select & bulk delete
    def on_select_mode_toggled(self, btn):
        self.select_mode = btn.get_active()
        if not self.select_mode:
            self.selected_paths.clear()
        self.sel_revealer.set_reveal_child(self.select_mode)
        for c in self.cards:
            c.set_selection_mode(self.select_mode, c.path in self.selected_paths)
        self._update_selection_bar()

    def _toggle_card_selected(self, card):
        if card.path in self.selected_paths:
            self.selected_paths.remove(card.path)
            card.set_selection_mode(True, False)
        else:
            self.selected_paths.add(card.path)
            card.set_selection_mode(True, True)
        self._update_selection_bar()

    def _update_selection_bar(self):
        n = len(self.selected_paths)
        self.sel_count_lbl.set_label(f"{n} selected")
        self.bulk_del_btn.set_sensitive(n > 0)

    def on_select_all_visible(self, *_):
        for c in self.cards:
            parent = c.get_parent()
            if parent and self.filter_func(parent):
                self.selected_paths.add(c.path)
                c.set_selection_mode(True, True)
        self._update_selection_bar()

    def on_clear_selection(self, *_):
        self.selected_paths.clear()
        for c in self.cards:
            c.set_selection_mode(self.select_mode, False)
        self._update_selection_bar()

    def on_bulk_delete(self, *_):
        paths = list(self.selected_paths)
        if not paths:
            return
        n = len(paths)
        dlg = Adw.AlertDialog(
            heading=f"Delete {n} wallpaper{'s' if n != 1 else ''}?",
            body="Selected files will be moved to the trash (symlinks will be removed).",
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("delete", f"Move {n} to trash")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(d, res):
            if d.choose_finish(res) == "delete":
                removed = 0
                for p in paths:
                    try:
                        if os.path.islink(p):
                            os.remove(p)
                        elif os.path.exists(p):
                            Gio.File.new_for_path(p).trash(None)
                        removed += 1
                    except Exception:  # noqa: BLE001
                        pass
                self.select_btn.set_active(False)
                self.reload()
                self.toast(f"Moved {removed} wallpaper(s) to trash")

        dlg.choose(self, None, done)

    # ------------------------------------------------------------ grid
    def current(self):
        try:
            return open(STATE).read().strip()
        except OSError:
            return ""

    def _rebuild_collections(self):
        labels = {"enishi": "Enishi", "cachyos": "CachyOS", "lofi": "Lofi", "ink": "Ink", "catppuccin": "Catppuccin",
                  "tokyonight": "Tokyo Night", "gruvbox": "Gruvbox", "nord": "Nord", "rosepine": "Rosé Pine",
                  "everforest": "Everforest", "dracula": "Dracula", "wallhaven": "Wallhaven",
                  "yandere": "Yande.re", "desktophut": "DesktopHut", "motionbgs": "MotionBGs",
                  "wikimedia": "Wikimedia"}
        tags = {}
        try:
            for f in os.listdir(folder(self.conf)):
                n = f.lower()
                if n.startswith("nsfw-"):
                    n = n[5:]
                if n.startswith("live-"):
                    n = n[5:]
                if "-" in n:
                    t = n.split("-", 1)[0]
                    tags[t] = tags.get(t, 0) + 1
        except OSError:
            pass
        prev_key = self.collections[self.coll.get_selected()][0] if self.collections else "all"
        self.collections = [("all", "All collections")] + \
            [(t, labels.get(t, t.capitalize())) for t in sorted(tags) if tags[t] >= 2] + [("other", "Other")]
        self.coll.set_model(Gtk.StringList.new([c[1] for c in self.collections]))
        idx = next((i for i, c in enumerate(self.collections) if c[0] == prev_key), 0)
        self.coll.set_selected(idx)

    def reload(self):
        self._rebuild_collections()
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
            if self.select_mode:
                card.set_selection_mode(True, p in self.selected_paths)
            self.cards.append(card)
            self.flow.append(card)
        self.stack.set_visible_child_name("grid" if files else "empty")
        threading.Thread(target=self.make_thumbs, args=(list(self.cards),), daemon=True).start()

    def make_thumbs(self, cards):
        def work(card):
            t = thumb_for(card.path)
            GLib.idle_add(card.set_thumb, t)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(work, cards))

    def fit_columns(self, widget, _clock):
        """As many ~230px columns as the visible width allows (sidebar open or not); never overflow."""
        vp = widget.get_parent()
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
        if not self.conf.get("allow_nsfw", False) and is_nsfw_file(path):
            return False
        k = kind(path)
        ok = mode == "all" or (mode == "image" and k == "image") or (mode == "live" and k != "image")
        coll = self.collections[self.coll.get_selected()][0]
        if coll == "all":
            return ok
        known = [c[0] for c in self.collections[1:-1]]
        name = os.path.basename(path).lower()
        if name.startswith("nsfw-"):
            name = name[5:]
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

    def on_card_click(self, card, button, state=0):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if self.select_mode or (button == 1 and ctrl):
            if not self.select_mode:
                self.select_btn.set_active(True)
            self._toggle_card_selected(card)
            return
        if button == 3:
            self.confirm_delete(card)
        else:
            self.run_backend([card.path], "Wallpaper set — desktop re-themed")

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
    sys.exit(App().run(sys.argv[:1]))
