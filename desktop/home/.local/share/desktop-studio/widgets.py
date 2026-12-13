#!/usr/bin/env python3
"""Desktop widgets: clocks, system + gaming, media, weather, calendar and notes.

Each widget is its own small layer-shell window on the desktop (behind app windows), in one process.
Settings: ~/.config/desktop-studio/widgets.json, edited in Appearance → Widgets. The process watches
that file, the color theme (matugen) and the chosen fonts, and redraws when any of them change.
They show only on an empty workspace (no windows), unless "desktop_only" is off.
"Arrange" mode lifts the widgets above windows so they can be dragged into place.
Started by ~/.local/bin/widgets; hidden while Gaming mode is on.
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/desktop-studio/widgets.json")
NOTES = os.path.join(HOME, ".local/share/desktop-studio/notes.txt")
CACHE = os.path.join(HOME, ".cache/desktop-studio")
COLORS = os.path.join(HOME, ".config/waybar/colors.css")
FONTS = os.path.join(CACHE, "fonts.json")
GAMING_FLAG = os.path.join(CACHE, "gaming")
WEATHER_CACHE = os.path.join(CACHE, "weather.json")
ADMIN_STATE = "/var/lib/desktop-admin/state"
PIDF = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "desktop-widgets.pid")

WIDGETS = {
    "clock": ("Clock", "The time and date, in the style you pick"),
    "system": ("System and gaming", "CPU, memory, graphics card, temperatures, power mode and battery"),
    "media": ("Now playing", "Cover, title and controls for music and videos"),
    "weather": ("Weather", "Now and the next three days, for where you are"),
    "calendar": ("Calendar", "This month, today highlighted"),
    "notes": ("Sticky note", "Type anything: it is saved as you type"),
}
CLOCK_STYLES = {
    "stacked": ("Stacked", "Hours over minutes, big and bold"),
    "digital": ("Digital", "One line of time with the date below"),
    "analog": ("Analog", "A clock face with hands"),
    "rings": ("Rings", "Hours, minutes and seconds as rings that fill up"),
    "words": ("Words", "“It's quarter to ten”"),
    "kanji": ("Kanji", "九時半: the time written in Japanese"),
    "minimal": ("Minimal", "A single small line"),
}
THEMES = {
    "glass": ("Glass", "See-through and blurred, follows your colors"),
    "solid": ("Solid", "Opaque cards in your theme colors"),
    "outline": ("Outline", "Just a colored border"),
    "neon": ("Neon", "Dark with a glowing accent edge"),
    "accent": ("Accent", "Filled with your theme's accent color"),
    "paper": ("Washi paper", "Warm paper with ink and a red seal color"),
    "bare": ("Bare", "No card at all, text straight on the wallpaper"),
}
SIZES = {"small": 0.85, "medium": 1.0, "large": 1.2}
DEFAULTS = {
    "enabled": True, "theme": "glass", "size": "medium", "h24": True, "arrange": False, "monitor": "",
    "desktop_only": True,      # hide while the workspace has windows: widgets belong to the empty desktop
    "widgets": {
        "clock": {"on": True, "style": "stacked"},
        "system": {"on": False},
        "media": {"on": False, "hide_idle": True},
        "weather": {"on": False},
        "calendar": {"on": False},
        "notes": {"on": False},
    },
}


def load_conf():
    c = json.loads(json.dumps(DEFAULTS))
    try:
        user = json.load(open(CONF))
    except (OSError, ValueError):
        return c
    for k, v in user.items():
        if k != "widgets":
            c[k] = v
    for k, v in (user.get("widgets") or {}).items():
        if k in c["widgets"] and isinstance(v, dict):
            c["widgets"][k].update(v)
    return c


def save_conf(c):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    tmp = CONF + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f, indent=2)
    os.replace(tmp, CONF)


def read_colors():
    cols = {}
    try:
        for line in open(COLORS):
            if line.startswith("@define-color "):
                _, name, val = line.split()[:3]
                cols[name] = val.rstrip(";")
    except OSError:
        pass
    return cols


def read_fonts():
    try:
        f = json.load(open(FONTS))
        return f.get("ui", "Inter"), f.get("icon", "JetBrainsMono Nerd Font")
    except (OSError, ValueError):
        return "Inter", "JetBrainsMono Nerd Font"


def rgb(hx, a=1.0):
    hx = (hx or "#cccccc").lstrip("#")
    return tuple(int(hx[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (a,)


def palette(theme, cols):
    """Colors the cairo-drawn clocks use: fg, accent, accent2, accent3, track."""
    g = cols.get
    if theme == "paper":
        return "#2A1E1A", "#B3122E", "#C97B2A", "#5C7A5A", "#D9C8B0"
    if theme == "accent":
        fg = g("on_primary_container", "#ffffff")
        return fg, fg, g("on_primary_container", fg), g("on_primary_container", fg), g("primary", "#888888")
    return (g("on_surface", "#eeeeee"), g("primary", "#ff8888"), g("secondary", "#88ccff"),
            g("tertiary", "#ccff88"), g("outline_variant", "#444444"))


def icon(cp):
    return chr(cp)


CSS = """
window.dw, window.dw.background { background: transparent; box-shadow: none; }
.widget { border-radius: 22px; padding: 16px 20px; margin: 16px; color: @on_surface; font-family: "UIFONT";
          font-size: BASEpx; }
.widget label { color: inherit; }
.icon { font-family: "ICONFONT"; }
.accent { color: @primary; }
.dim { opacity: 0.72; }
.title { font-weight: 700; }
.small { font-size: 0.86em; }
.caps { font-size: 0.8em; font-weight: 700; letter-spacing: 3px; }
.num { font-feature-settings: "tnum"; }
.huge { font-size: 5.6em; font-weight: 800; letter-spacing: -2px; }
.big { font-size: 4em; font-weight: 800; letter-spacing: -1px; }
.mid { font-size: 2.1em; font-weight: 700; }
.kanji { font-family: "Noto Serif CJK JP", "Source Han Serif JP", "Source Han Sans JP", serif; font-size: 3.2em;
         font-weight: 900; }
.kanji-date { font-family: "Noto Serif CJK JP", "Source Han Sans JP", serif; font-size: 1.15em; }
.words { font-size: 2.1em; font-weight: 750; }
.stack-h { font-size: 5.6em; font-weight: 850; margin-bottom: -0.12em; }
.stack-m { font-size: 5.6em; font-weight: 850; color: @primary; margin-top: -0.12em; }
.chip { border-radius: 99px; padding: 3px 12px; background: alpha(@primary, 0.18); }
levelbar trough { min-height: 6px; border-radius: 99px; background: alpha(@on_surface, 0.14); border: none; }
levelbar block.filled { border-radius: 99px; background: @primary; }
levelbar block.empty { background: transparent; }
levelbar block.filled.hot { background: @error; }
.media-btn { min-width: 34px; min-height: 34px; padding: 0; border-radius: 99px; background: alpha(@on_surface, 0.08);
             font-family: "ICONFONT"; font-size: 1.15em; color: inherit; border: none; box-shadow: none; }
.media-btn:hover { background: alpha(@primary, 0.28); }
.media-btn.play { background: @primary; color: @on_primary; min-width: 40px; min-height: 40px; }
.cover { border-radius: 14px; }
progressbar trough { min-height: 4px; border-radius: 99px; background: alpha(@on_surface, 0.14); }
progressbar progress { min-height: 4px; border-radius: 99px; background: @primary; }
calendar { background: transparent; color: inherit; border: none; padding: 0; }
calendar > header { border: none; background: transparent; }
calendar > header > button { background: transparent; color: inherit; border: none; box-shadow: none; min-height: 22px;
                              min-width: 22px; padding: 0; }
calendar > grid > label { min-width: 26px; min-height: 22px; padding: 1px; border-radius: 99px; }
calendar > grid > label.day-name { opacity: 0.6; font-weight: 700; font-size: 0.85em; }
calendar > grid > label.other-month { opacity: 0.3; }
calendar > grid > label.today { background: @primary; color: @on_primary; font-weight: 700; }
calendar > grid > label:selected { background: alpha(@primary, 0.3); }
textview, textview text { background: transparent; color: inherit; caret-color: @primary; }
scrolledwindow { background: transparent; }

.theme-glass .widget { background: alpha(@surface, 0.58); border: 1px solid alpha(@on_surface, 0.10); }
.theme-solid .widget { background: @surface_container; border: 1px solid @outline_variant;
                       box-shadow: 0 6px 18px alpha(black, 0.35); }
.theme-outline .widget { background: transparent; border: 2px solid alpha(@primary, 0.85); }
.theme-outline .widget label { text-shadow: 0 1px 5px alpha(black, 0.45); }
.theme-neon .widget { background: alpha(@surface_container_lowest, 0.74); border: 1px solid @primary;
                      box-shadow: 0 0 16px alpha(@primary, 0.55), inset 0 0 14px alpha(@primary, 0.16); }
.theme-neon .accent, .theme-neon .stack-m, .theme-neon .big, .theme-neon .huge, .theme-neon .kanji, .theme-neon .words {
    text-shadow: 0 0 14px alpha(@primary, 0.9); }
.theme-accent .widget { background: alpha(@primary_container, 0.94); color: @on_primary_container; }
.theme-accent .accent, .theme-accent .stack-m { color: @on_primary_container; }
.theme-accent levelbar block.filled, .theme-accent progressbar progress { background: @on_primary_container; }
.theme-accent calendar > grid > label.today { background: @on_primary_container; color: @primary_container; }
.theme-paper .widget { background: #F4EBDD; color: #2A1E1A; border: 1px solid #D9C8B0;
                       box-shadow: 0 8px 22px alpha(black, 0.35); }
.theme-paper .accent, .theme-paper .stack-m { color: #B3122E; }
.theme-paper .chip { background: alpha(#B3122E, 0.12); }
.theme-paper levelbar trough, .theme-paper progressbar trough { background: alpha(#2A1E1A, 0.12); }
.theme-paper levelbar block.filled, .theme-paper progressbar progress { background: #B3122E; }
.theme-paper calendar > grid > label.today { background: #B3122E; color: #F4EBDD; }
.theme-paper .media-btn { background: alpha(#2A1E1A, 0.08); }
.theme-paper .media-btn.play { background: #B3122E; color: #F4EBDD; }
.theme-paper textview text { caret-color: #B3122E; }
.theme-bare .widget { background: transparent; padding: 6px 8px; }
.theme-bare .widget label, .theme-bare calendar label { text-shadow: 0 1px 8px alpha(black, 0.65); }

window.arrange .widget { box-shadow: 0 0 0 2px @primary, 0 0 22px alpha(@primary, 0.5); }
.arrange-bar { background: alpha(@surface_container_high, 0.96); color: @on_surface; border-radius: 99px;
               padding: 8px 10px 8px 20px; margin: 12px; font-family: "UIFONT"; box-shadow: 0 6px 18px alpha(black, 0.4); }
.arrange-bar button { border-radius: 99px; background: @primary; color: @on_primary; font-weight: 700;
                      padding: 4px 16px; border: none; }
"""


# ---------------------------------------------------------------- data sources
class System:
    """CPU, memory, GPU, temperatures, power mode and battery. GPU is read only while the card is awake:
    asking a sleeping NVIDIA card wakes it and costs battery."""

    def __init__(self):
        import psutil
        self.ps = psutil
        psutil.cpu_percent(None)
        self.nv_dev = None
        for d in sorted(os.listdir("/sys/bus/pci/devices")) if os.path.isdir("/sys/bus/pci/devices") else []:
            p = os.path.join("/sys/bus/pci/devices", d)
            try:
                if open(f"{p}/vendor").read().strip() == "0x10de" and open(f"{p}/class").read().startswith("0x03"):
                    self.nv_dev = p
                    break
            except OSError:
                pass
        self.amd = None
        for c in sorted(os.listdir("/sys/class/drm")) if os.path.isdir("/sys/class/drm") else []:
            f = f"/sys/class/drm/{c}/device/gpu_busy_percent"
            if os.path.exists(f):
                self.amd = f
                break
        self.gpu = (None, None, "")   # load %, temp, note
        self._busy = False

    def gpu_async(self):
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._gpu, daemon=True).start()

    def _gpu(self):
        try:
            if self.nv_dev:
                status = ""
                try:
                    status = open(f"{self.nv_dev}/power/runtime_status").read().strip()
                except OSError:
                    pass
                if status == "suspended":
                    self.gpu = (None, None, "asleep")
                    return
                out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                                      "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4)
                u, t = [x.strip() for x in out.stdout.splitlines()[0].split(",")]
                self.gpu = (float(u), float(t), "")
            elif self.amd:
                u = float(open(self.amd).read())
                t = None
                for h in self.ps.sensors_temperatures().get("amdgpu", [])[:1]:
                    t = h.current
                self.gpu = (u, t, "")
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            self.gpu = (None, None, "")
        finally:
            self._busy = False

    def cpu_temp(self):
        try:
            temps = self.ps.sensors_temperatures()
        except (AttributeError, OSError):
            return None
        for name in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
            for e in temps.get(name, []):
                if name != "coretemp" or e.label.startswith("Package") or not e.label:
                    return e.current
        return None

    def sample(self):
        self.gpu_async()
        mem = self.ps.virtual_memory()
        state = {}
        try:
            for line in open(ADMIN_STATE):
                k, _, v = line.strip().partition("=")
                state[k] = v
        except OSError:
            pass
        bat = None
        try:
            bat = self.ps.sensors_battery()
        except (AttributeError, OSError):
            pass
        return {"cpu": self.ps.cpu_percent(None), "mem": mem.percent, "mem_used": mem.used / 2 ** 30,
                "mem_total": mem.total / 2 ** 30, "cpu_temp": self.cpu_temp(), "gpu": self.gpu,
                "mode": state.get("mode", ""), "charge": state.get("charge", ""),
                "battery": (bat.percent, bat.power_plugged) if bat else None}


MODES = {"silent": (0xF032A, "Silent"), "balanced": (0xF05D1, "Balanced"),
         "performance": (0xF04C5, "Performance"), "gaming": (0xF0297, "Gaming")}
WEATHER_ICONS = [("thunder", 0xF0593), ("snow", 0xF0F36), ("sleet", 0xF0F36), ("rain", 0xF0597), ("drizzle", 0xF0597),
                 ("shower", 0xF0597), ("fog", 0xF0591), ("mist", 0xF0591), ("haze", 0xF0591), ("overcast", 0xF0590),
                 ("cloud", 0xF0595), ("sun", 0xF0599), ("clear", 0xF0599)]


def weather_icon(desc, night=False):
    d = (desc or "").lower()
    for k, cp in WEATHER_ICONS:
        if k in d:
            return icon(0xF0594) if night and cp == 0xF0599 else icon(cp)
    return icon(0xF0590)


def main():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gdk, Gio, GLib, Gtk
    try:
        from gi.repository import GLibUnix
    except ImportError:                      # older PyGObject
        GLibUnix = type("GLibUnix", (), {"signal_add": staticmethod(GLib.unix_signal_add)})
    from gi.repository import Gtk4LayerShell as LS
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import jtime as J

    try:
        old = int(open(PIDF).read())
        if old != os.getpid() and b"widgets.py" in open(f"/proc/{old}/cmdline", "rb").read():
            return 0          # already running
    except (OSError, ValueError):
        pass
    open(PIDF, "w").write(str(os.getpid()))

    loop = GLib.MainLoop()
    display = Gdk.Display.get_default()
    prov = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_display(display, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    st = {"conf": load_conf(), "wins": {}, "timers": [], "own_write": 0.0, "gaming": os.path.exists(GAMING_FLAG),
          "bar": None, "cols": read_colors(), "sys": None, "reload": 0, "media_active": False,
          "empty": True, "empty_timer": 0}

    def load_css():
        ui, ic = read_fonts()
        base = 14 * SIZES.get(st["conf"].get("size"), 1.0)
        colors = open(COLORS).read() if os.path.exists(COLORS) else ""
        prov.load_from_string(colors + CSS.replace("UIFONT", ui).replace("ICONFONT", ic).replace("BASE", f"{base:.1f}"))
        st["cols"] = read_colors()

    def scale():
        return SIZES.get(st["conf"].get("size"), 1.0)

    def monitor():
        mons = display.get_monitors()
        want = st["conf"].get("monitor")
        for i in range(mons.get_n_items()):
            m = mons.get_item(i)
            if want and m.get_connector() == want:
                return m
        return mons.get_item(0) if mons.get_n_items() else None

    def screen():
        m = monitor()
        g = m.get_geometry() if m else None
        return (g.width, g.height) if g else (1920, 1080)

    def icon_markup(cp):
        """A Nerd Font icon inside other text: named font, so GTK measures its real width."""
        return f'<span font_family="{read_fonts()[1]}">{icon(cp)}</span>'

    def lab(text="", css=(), xalign=0.0, **kw):
        lb = Gtk.Label(label=text, xalign=xalign, **kw)
        for c in css:
            lb.add_css_class(c)
        return lb

    def every(ms, fn):
        fn()
        st["timers"].append(GLib.timeout_add(ms, lambda: (fn(), True)[1]))

    # ------------------------------------------------------------ widgets
    def build_clock(cfg):
        style = cfg.get("style", "stacked")
        h24 = st["conf"].get("h24", True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        fmt = "%H:%M" if h24 else "%I:%M"
        if style in ("analog", "rings"):
            size = int((190 if style == "analog" else 210) * scale())
            area = Gtk.DrawingArea(content_width=size, content_height=size, halign=Gtk.Align.CENTER)
            area.set_draw_func(lambda a, cr, w, h: (draw_analog if style == "analog" else draw_rings)(cr, w, h))
            box.append(area)
            date = lab("", ("caps", "accent"), xalign=0.5, margin_top=10)
            box.append(date)
            every(1000, lambda: (area.queue_draw(), date.set_label(time.strftime("%a %d %b").upper())))
        elif style == "stacked":
            hh, mm = lab("", ("stack-h", "num")), lab("", ("stack-m", "num"))
            day = lab("", ("caps", "dim"), margin_top=8)
            for w in (hh, mm, day):
                box.append(w)

            def upd():
                t = time.localtime()
                hh.set_label(time.strftime("%H" if h24 else "%I", t))
                mm.set_label(time.strftime("%M", t))
                day.set_label(time.strftime("%A · %d %b", t).upper())
            every(1000, upd)
        elif style == "digital":
            tl, dl = lab("", ("big", "num")), lab("", ("accent", "title"))
            box.append(tl)
            box.append(dl)
            every(1000, lambda: (tl.set_label(time.strftime(fmt) + ("" if h24 else time.strftime(" %p").lower())),
                                 dl.set_label(time.strftime("%A, %d %B"))))
        elif style == "words":
            wl = lab("", ("words",), wrap=True, max_width_chars=14)
            dl = lab("", ("caps", "dim"), margin_top=10)
            box.append(wl)
            box.append(dl)

            def upd():
                words = J.words_time().split(" ")
                head, last = " ".join(words[:-1]), words[-1]
                wl.set_markup(f'{GLib.markup_escape_text(head)} <span foreground="{accent_hex()}">'
                              f'{GLib.markup_escape_text(last)}</span>')
                dl.set_label(time.strftime("%A · %d %B").upper())
            every(5000, upd)
        elif style == "kanji":
            kl = lab("", ("kanji",))
            kd = lab("", ("kanji-date", "accent"), margin_top=4)
            sl = lab("", ("dim", "num", "small"), margin_top=2)
            for w in (kl, kd, sl):
                box.append(w)
            every(2000, lambda: (kl.set_label(J.kanji_time(h24=h24)), kd.set_label(J.kanji_date()),
                                 sl.set_label(time.strftime(fmt + " · %A %d %B"))))
        else:   # minimal
            ml = lab("", ("mid", "num"))
            box.append(ml)
            every(1000, lambda: ml.set_markup(f'{time.strftime(fmt)}  <span alpha="65%" size="60%">'
                                              f'{time.strftime("%a %d %b")}</span>'))
        return box

    def accent_hex():
        return palette(st["conf"].get("theme"), st["cols"])[1]

    def draw_analog(cr, w, h):
        fg, ac, _, _, track = palette(st["conf"].get("theme"), st["cols"])
        cx, cy, r = w / 2, h / 2, min(w, h) / 2 - 4
        t = time.localtime()
        sec = time.time() % 60
        cr.set_source_rgba(*rgb(track, 0.55))
        cr.set_line_width(2)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        for i in range(60):
            a = i / 60 * 2 * math.pi
            big = i % 5 == 0
            r1 = r - (r * 0.13 if big else r * 0.05)
            cr.set_source_rgba(*rgb(fg if big else track, 0.95 if big else 0.8))
            cr.set_line_width(3.2 if big else 1.4)
            cr.move_to(cx + math.sin(a) * r1, cy - math.cos(a) * r1)
            cr.line_to(cx + math.sin(a) * (r - 6), cy - math.cos(a) * (r - 6))
            cr.stroke()
        cr.set_line_cap(1)

        def hand(angle, length, width, col):
            cr.set_source_rgba(*rgb(col))
            cr.set_line_width(width)
            cr.move_to(cx - math.sin(angle) * length * 0.16, cy + math.cos(angle) * length * 0.16)
            cr.line_to(cx + math.sin(angle) * length, cy - math.cos(angle) * length)
            cr.stroke()
        hand(((t.tm_hour % 12) + t.tm_min / 60) / 12 * 2 * math.pi, r * 0.52, 6.5, fg)
        hand((t.tm_min + sec / 60) / 60 * 2 * math.pi, r * 0.78, 4.2, fg)
        hand(sec / 60 * 2 * math.pi, r * 0.86, 1.8, ac)
        cr.set_source_rgba(*rgb(ac))
        cr.arc(cx, cy, 5, 0, 2 * math.pi)
        cr.fill()

    def draw_rings(cr, w, h):
        fg, a1, a2, a3, track = palette(st["conf"].get("theme"), st["cols"])
        cx, cy = w / 2, h / 2
        t = time.localtime()
        sec = time.time() % 60
        h24 = st["conf"].get("h24", True)
        parts = [((t.tm_hour % 24 if h24 else t.tm_hour % 12) + t.tm_min / 60) / (24 if h24 else 12),
                 (t.tm_min + sec / 60) / 60, sec / 60]
        lw = min(w, h) * 0.065
        cr.set_line_cap(1)
        for i, (frac, col) in enumerate(zip(parts, (a1, a2, a3))):
            r = min(w, h) / 2 - lw / 2 - 2 - i * (lw + 5)
            cr.set_line_width(lw)
            cr.set_source_rgba(*rgb(track, 0.45))
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.stroke()
            cr.set_source_rgba(*rgb(col))
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + max(frac, 0.002) * 2 * math.pi)
            cr.stroke()
        ui, _ = read_fonts()
        cr.set_source_rgba(*rgb(fg))
        cr.select_font_face(ui, 0, 1)
        cr.set_font_size(min(w, h) * 0.2)
        txt = time.strftime("%H:%M" if h24 else "%I:%M")
        ext = cr.text_extents(txt)
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy - ext.height / 2 - ext.y_bearing)
        cr.show_text(txt)

    def build_system(cfg):
        if st["sys"] is None:
            st["sys"] = System()
        S = st["sys"]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, width_request=int(300 * scale()))
        head = Gtk.Box(spacing=8)
        head.append(lab(icon(0xF0EE0), ("icon", "accent")))
        head.append(lab("System", ("title",), hexpand=True))
        mode = lab("", ("chip", "small"))
        head.append(mode)
        box.append(head)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        rows = {}
        for i, (key, cp, name) in enumerate((("cpu", 0xF0EE0, "CPU"), ("mem", 0xF035B, "Memory"),
                                             ("gpu", 0xF08AE, "Graphics"))):
            ic = lab(icon(cp), ("icon", "dim"))
            nm = lab(name, ("small",))
            bar = Gtk.LevelBar(min_value=0, max_value=100, hexpand=True, valign=Gtk.Align.CENTER)
            for o in ("low", "high", "full"):        # GTK's defaults assume a 0..1 range
                bar.remove_offset_value(o)
            bar.add_offset_value("ok", 88)
            bar.add_offset_value("hot", 100)
            val = lab("", ("small", "num"), xalign=1.0, width_chars=6)
            for col, w in enumerate((ic, nm, bar, val)):
                grid.attach(w, col, i, 1, 1)
            rows[key] = (bar, val, (ic, nm, bar, val))
        box.append(grid)
        foot = Gtk.Box(spacing=14)
        temps = lab("", ("small", "num", "dim"), hexpand=True, ellipsize=3)
        batt = lab("", ("small", "num"), xalign=1.0)
        foot.append(temps)
        foot.append(batt)
        box.append(foot)

        def upd():
            d = S.sample()
            cp, name = MODES.get(d["mode"], (0xF04C5, d["mode"].title() or "Power"))
            mode.set_label(f"{icon(cp)}  {name}")
            mode.set_visible(bool(d["mode"]))
            rows["cpu"][0].set_value(d["cpu"])
            rows["cpu"][1].set_label(f"{d['cpu']:.0f}%")
            rows["mem"][0].set_value(d["mem"])
            rows["mem"][1].set_label(f"{d['mem_used']:.1f}G")
            gu, gt, note = d["gpu"]
            has_gpu = gu is not None or note == "asleep"
            for w in rows["gpu"][2]:
                w.set_visible(has_gpu)
            rows["gpu"][0].set_value(gu or 0)
            rows["gpu"][1].set_label("asleep" if note == "asleep" else f"{gu:.0f}%" if gu is not None else "")
            t = []
            if d["cpu_temp"]:
                t.append(f"{icon_markup(0xF050F)} CPU {d['cpu_temp']:.0f}°")
            if gt:
                t.append(f"GPU {gt:.0f}°")
            temps.set_markup("   ".join(t))
            if d["battery"]:
                pct, plugged = d["battery"]
                lim = f" · limit {d['charge']}%" if d["charge"] and d["charge"] != "100" else ""
                batt.set_markup(f"{icon_markup(0xF0084 if plugged else 0xF0079)} {pct:.0f}%{lim}")
            batt.set_visible(bool(d["battery"]))
        every(2000, upd)
        return box

    def build_media(cfg, win_ref):
        box = Gtk.Box(spacing=14, width_request=int(380 * scale()))
        art = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        art.set_size_request(int(84 * scale()), int(84 * scale()))
        art.add_css_class("cover")
        art.set_overflow(Gtk.Overflow.HIDDEN)
        fallback = lab(icon(0xF075A), ("icon", "big", "accent"), xalign=0.5)
        artbox = Gtk.Stack(valign=Gtk.Align.CENTER)
        artbox.add_named(art, "art")
        artbox.add_named(fallback, "none")
        box.append(artbox)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        title = lab("", ("title",), ellipsize=3, max_width_chars=24)
        artist = lab("", ("dim", "small"), ellipsize=3, max_width_chars=28)
        prog = Gtk.ProgressBar(margin_top=6)
        ctl = Gtk.Box(spacing=8, margin_top=6)
        player = {"name": None, "art": None}

        def cmd(c):
            if player["name"]:
                subprocess.Popen(["playerctl", "-p", player["name"], c], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
                GLib.timeout_add(250, lambda: (poll(), False)[1])
        buttons = {}
        for name, cp in (("previous", 0xF04AE), ("play-pause", 0xF040A), ("next", 0xF04AD)):
            b = Gtk.Button(label=icon(cp))
            b.add_css_class("media-btn")
            if name == "play-pause":
                b.add_css_class("play")
            b.connect("clicked", lambda *_, n=name: cmd(n))
            ctl.append(b)
            buttons[name] = b
        for w in (title, artist, prog, ctl):
            col.append(w)
        box.append(col)

        def set_art(path):
            if path and os.path.exists(path):
                art.set_filename(path)
                artbox.set_visible_child_name("art")
            else:
                artbox.set_visible_child_name("none")

        def fetch_art(url):
            if url.startswith("file://"):
                GLib.idle_add(set_art, urllib.parse.unquote(url[7:]))
                return
            if not url.startswith(("http://", "https://")):
                GLib.idle_add(set_art, None)
                return
            d = os.path.join(CACHE, "covers")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, hashlib.md5(url.encode()).hexdigest() + ".img")
            if not os.path.exists(p):
                try:
                    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl/8"}),
                                                  timeout=8).read()
                    open(p, "wb").write(data)
                except OSError:
                    p = None
            GLib.idle_add(set_art, p)

        busy = {"on": False}
        fmt = "{{status}}\t{{playerName}}\t{{title}}\t{{artist}}\t{{mpris:artUrl}}\t{{position}}\t{{mpris:length}}"

        def worker():
            try:
                out = subprocess.run(["playerctl", "-a", "metadata", "--format", fmt], capture_output=True,
                                     text=True, timeout=3).stdout
            except (OSError, subprocess.SubprocessError):
                out = ""
            rows = [ln.split("\t") for ln in out.splitlines() if ln.count("\t") >= 6]
            rows.sort(key=lambda r: {"Playing": 0, "Paused": 1}.get(r[0], 2))
            GLib.idle_add(show, rows[0] if rows and rows[0][0] in ("Playing", "Paused") else None)

        def show(r):
            busy["on"] = False
            if r is None:
                player["name"] = None
                if st["media_active"]:
                    st["media_active"] = False
                    apply_visibility()
                title.set_label("Nothing playing")
                artist.set_label("Play some music or a video")
                prog.set_fraction(0)
                set_art(None)
                return False
            if not st["media_active"]:
                st["media_active"] = True
                apply_visibility()
            status, name, t, a, url, pos, length = r[:7]
            player["name"] = name
            title.set_label(t or name.title())
            artist.set_label(a or name.title())
            buttons["play-pause"].set_label(icon(0xF03E4 if status == "Playing" else 0xF040A))
            try:
                prog.set_fraction(min(1.0, float(pos) / float(length)) if float(length) > 0 else 0)
            except ValueError:
                prog.set_fraction(0)
            if url != player["art"]:
                player["art"] = url
                threading.Thread(target=fetch_art, args=(url,), daemon=True).start()
            return False

        def poll():
            if busy["on"]:
                return
            busy["on"] = True
            threading.Thread(target=worker, daemon=True).start()
        every(1500, poll)
        return box

    def build_weather(cfg):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, width_request=int(300 * scale()))
        top = Gtk.Box(spacing=14)
        big = lab("", ("icon", "big", "accent"))
        top.append(big)
        tcol = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        temp = lab("", ("mid", "num"))
        desc = lab("", ("small",), ellipsize=3, max_width_chars=22)
        tcol.append(temp)
        tcol.append(desc)
        top.append(tcol)
        city = lab("", ("caps", "dim"))
        box.append(city)
        box.append(top)
        days = Gtk.Box(spacing=6, homogeneous=True, margin_top=4)
        box.append(days)

        def show():
            try:
                data = json.load(open(WEATHER_CACHE))
            except (OSError, ValueError):
                city.set_label("WEATHER")
                desc.set_label("Waiting for the internet…")
                return False
            cur = data["current_condition"][0]
            area = data.get("nearest_area", [{}])[0]
            hour = time.localtime().tm_hour
            d = cur["weatherDesc"][0]["value"]
            city.set_label(area.get("areaName", [{"value": ""}])[0]["value"].upper())
            big.set_label(weather_icon(d, hour < 6 or hour >= 19))
            temp.set_label(f"{cur['temp_C']}°")
            desc.set_label(f"{d} · feels {cur['FeelsLikeC']}°")
            while (c := days.get_first_child()):
                days.remove(c)
            for day in data.get("weather", [])[:3]:
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                dd = day["hourly"][4]["weatherDesc"][0]["value"]
                col.append(lab(time.strftime("%a", time.strptime(day["date"], "%Y-%m-%d")).upper(),
                               ("caps", "dim"), xalign=0.5))
                col.append(lab(weather_icon(dd), ("icon", "accent", "title"), xalign=0.5))
                col.append(lab(f"{day['mintempC']}° / {day['maxtempC']}°", ("small", "num"), xalign=0.5))
                days.append(col)
            return False

        def refresh():
            def work():
                subprocess.run([os.path.join(HOME, ".local/bin/weather")], capture_output=True, timeout=20)
                GLib.idle_add(show)
            threading.Thread(target=work, daemon=True).start()
        show()
        every(15 * 60 * 1000, refresh)
        return box

    def build_calendar(cfg):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=int(290 * scale()))
        head = lab("", ("caps", "accent"))
        box.append(head)
        cal = Gtk.Calendar(show_heading=True, show_day_names=True)
        box.append(cal)
        today = {"d": None}

        def upd():
            t = time.localtime()
            head.set_label(time.strftime("%A %d %B", t).upper())
            if today["d"] != t.tm_yday:
                today["d"] = t.tm_yday
                cal.select_day(GLib.DateTime.new_now_local())
        every(30000, upd)
        return box

    def build_notes(cfg):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = Gtk.Box(spacing=8)
        head.append(lab(icon(0xF0392), ("icon", "accent")))
        head.append(lab("Notes", ("title",)))
        box.append(head)
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        sw.set_size_request(int(280 * scale()), int(180 * scale()))
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=2, left_margin=2, right_margin=2)
        buf = tv.get_buffer()
        try:
            buf.set_text(open(NOTES).read())
        except OSError:
            buf.set_text("Click here and type a note.\nIt saves itself.")
        pending = {"id": 0}

        def save():
            pending["id"] = 0
            os.makedirs(os.path.dirname(NOTES), exist_ok=True)
            open(NOTES, "w").write(buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
            return False

        def changed(*_):
            if pending["id"]:
                GLib.source_remove(pending["id"])
            pending["id"] = GLib.timeout_add(700, save)
        buf.connect("changed", changed)
        sw.set_child(tv)
        box.append(sw)
        return box

    BUILD = {"clock": build_clock, "system": build_system, "weather": build_weather,
             "calendar": build_calendar, "notes": build_notes}

    # ------------------------------------------------------------ windows
    def make_window(key):
        cfg = st["conf"]["widgets"][key]
        arrange = st["conf"].get("arrange")
        win = Gtk.Window(title=f"Desktop widget: {key}", decorated=False)
        win.add_css_class("dw")
        win.add_css_class(f"theme-{st['conf'].get('theme', 'glass')}")
        if arrange:
            win.add_css_class("arrange")
        LS.init_for_window(win)
        LS.set_namespace(win, "desktop-widgets")
        LS.set_layer(win, LS.Layer.TOP if arrange else LS.Layer.BOTTOM)
        LS.set_keyboard_mode(win, LS.KeyboardMode.ON_DEMAND if key == "notes" and not arrange
                             else LS.KeyboardMode.NONE)
        LS.set_anchor(win, LS.Edge.TOP, True)
        LS.set_anchor(win, LS.Edge.LEFT, True)
        LS.set_exclusive_zone(win, -1)
        m = monitor()
        if m:
            LS.set_monitor(win, m)
        x, y = cfg.get("x"), cfg.get("y")
        auto = x is None or y is None
        W, H = screen()
        x, y = (0, 0) if auto else (max(0, min(int(x), W - 80)), max(0, min(int(y), H - 80)))
        ref = {"win": win}
        content = build_media(cfg, ref) if key == "media" else BUILD[key](cfg)
        frame = Gtk.Box()
        frame.add_css_class("widget")
        frame.add_css_class(f"w-{key}")
        frame.append(content)
        win.set_child(frame)
        rec = {"win": win, "x": x, "y": y, "auto": auto}
        set_pos(rec, x, y)
        if arrange:
            drag = Gtk.GestureDrag()
            drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            drag.connect("drag-begin", lambda g, *_: rec.update(sx=rec["x"], sy=rec["y"], auto=False))

            def moved(g, dx, dy):
                Wd, Hd = screen()
                set_pos(rec, int(max(0, min(rec["sx"] + dx, Wd - 60))), int(max(0, min(rec["sy"] + dy, Hd - 60))))
            drag.connect("drag-update", moved)
            drag.connect("drag-end", lambda *_: remember(key, rec["x"], rec["y"]))
            frame.add_controller(drag)
            frame.set_cursor(Gdk.Cursor.new_from_name("move"))
        st["wins"][key] = rec
        win.set_visible(should_show(key))

    def should_show(key):
        c = st["conf"]
        if c.get("arrange"):
            return True
        if st["gaming"] or (c.get("desktop_only", True) and not st["empty"]):
            return False
        if key == "media" and c["widgets"]["media"].get("hide_idle", True) and not st["media_active"]:
            return False
        return True

    def apply_visibility():
        for key, rec in st["wins"].items():
            v = should_show(key)
            if rec["win"].get_visible() != v:
                rec["win"].set_visible(v)
        return False

    def set_pos(rec, x, y):
        rec["x"], rec["y"] = x, y
        LS.set_margin(rec["win"], LS.Edge.LEFT, x)
        LS.set_margin(rec["win"], LS.Edge.TOP, y)

    # widgets nobody has moved yet go to the free spot nearest their home corner (clock, calendar and notes
    # top-left; weather, system and media top-right), so they never overlap while there is room for them
    HOME_LEFT = ("clock", "calendar", "notes")

    def auto_place():
        W, H = screen()
        top, edge = 52, 20
        placed = [(r["x"], r["y"], *r["size"]) for r in st["wins"].values() if not r["auto"] and "size" in r]
        for key, rec in st["wins"].items():
            child = rec["win"].get_child()
            w = child.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            rec["size"] = (w, child.measure(Gtk.Orientation.VERTICAL, w)[1])
        order = ["clock", "weather", "system", "calendar", "media", "notes"]
        for key in order:
            rec = st["wins"].get(key)
            if not rec or not rec["auto"]:
                continue
            w, h = rec["size"]
            left = key in HOME_LEFT
            hx, hy = (edge, top) if left else (W - edge - w, top)
            xs = {edge, W - edge - w} | {px + pw for px, py, pw, ph in placed} | {px - w for px, py, pw, ph in placed}
            ys = {top} | {py + ph for px, py, pw, ph in placed}
            best = None
            for x in xs:
                for y in ys:
                    if x < 0 or y < top or x + w > W or y + h > H:
                        continue
                    if any(x < px + pw and px < x + w and y < py + ph and py < y + h for px, py, pw, ph in placed):
                        continue
                    d = abs(x - hx) * 1.0 + abs(y - hy) * 1.6   # rather go down a column than across
                    if best is None or d < best[0]:
                        best = (d, x, y)
            x, y = (best[1], best[2]) if best else (hx, hy)
            set_pos(rec, int(x), int(y))
            placed.append((x, y, w, h))

    def remember(key, x, y):
        c = load_conf()
        c["widgets"][key]["x"], c["widgets"][key]["y"] = x, y
        st["conf"]["widgets"][key].update(x=x, y=y)
        save_conf(c)
        st["own_write"] = os.path.getmtime(CONF)

    def make_arrange_bar():
        win = Gtk.Window(title="Arrange widgets", decorated=False)
        win.add_css_class("dw")
        LS.init_for_window(win)
        LS.set_namespace(win, "desktop-widgets")
        LS.set_layer(win, LS.Layer.OVERLAY)
        LS.set_keyboard_mode(win, LS.KeyboardMode.NONE)
        LS.set_anchor(win, LS.Edge.BOTTOM, True)
        m = monitor()
        if m:
            LS.set_monitor(win, m)
        bar = Gtk.Box(spacing=16)
        bar.add_css_class("arrange-bar")
        bar.append(Gtk.Label(label="Drag the widgets where you want them"))
        done = Gtk.Button(label="Done")

        def finish(*_):
            c = load_conf()
            c["arrange"] = False
            save_conf(c)     # the file watcher rebuilds everything back on the desktop layer
        done.connect("clicked", finish)
        bar.append(done)
        win.set_child(bar)
        win.present()
        st["bar"] = win

    def clear():
        for t in st["timers"]:
            GLib.source_remove(t)
        st["timers"] = []
        for rec in st["wins"].values():
            rec["win"].destroy()
        st["wins"] = {}
        if st["bar"]:
            st["bar"].destroy()
            st["bar"] = None

    def rebuild():
        st["reload"] = 0
        clear()
        st["conf"] = load_conf()
        load_css()
        c = st["conf"]
        if not c.get("enabled", True) or not any(w.get("on") for w in c["widgets"].values()):
            if not c.get("arrange"):
                st["quit"] = True
                loop.quit()      # nothing to show: quit (the launcher starts us again when needed)
                return False
        for key in WIDGETS:
            if c["widgets"][key].get("on") and c.get("enabled", True):
                make_window(key)
        auto_place()
        if c.get("arrange"):
            make_arrange_bar()
        return False

    def later():
        if st["reload"]:
            GLib.source_remove(st["reload"])
        st["reload"] = GLib.timeout_add(250, rebuild)

    def on_conf(*_):
        try:
            if abs(os.path.getmtime(CONF) - st["own_write"]) < 0.001:
                return
        except OSError:
            pass
        later()

    def on_theme(*_):
        load_css()
        for rec in st["wins"].values():
            rec["win"].queue_draw()

    monitors = []
    for path, cb in ((CONF, on_conf), (COLORS, on_theme), (FONTS, lambda *_: later())):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        mon = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
        mon.connect("changed", lambda m, f, o, ev, cb=cb: ev in (Gio.FileMonitorEvent.CHANGES_DONE_HINT,
                                                                   Gio.FileMonitorEvent.CREATED) and cb())
        monitors.append(mon)

    def gaming_check():
        g = os.path.exists(GAMING_FLAG)
        if g != st["gaming"]:
            st["gaming"] = g
            apply_visibility()
        return True
    GLib.timeout_add(2000, gaming_check)

    # ---- empty desktop: is there any window on the workspace shown on our monitor?
    def hypr(*args):
        try:
            return json.loads(subprocess.run(["hyprctl", "-j", *args], capture_output=True, text=True,
                                             timeout=2).stdout or "null")
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def check_empty():
        st["empty_timer"] = 0
        m = monitor()
        name = m.get_connector() if m else None
        mons = hypr("monitors") or []
        mon = next((x for x in mons if x.get("name") == name), mons[0] if mons else None)
        empty = True
        if mon:
            shown = {mon.get("activeWorkspace", {}).get("id"), (mon.get("specialWorkspace") or {}).get("id")}
            wss = hypr("workspaces") or []
            empty = not any(w.get("id") in shown and w.get("windows", 0) > 0 for w in wss)
        if empty != st["empty"]:
            st["empty"] = empty
            apply_visibility()
        return False

    def soon_check():
        if not st.get("empty_timer"):
            st["empty_timer"] = GLib.timeout_add(60, check_empty)
        return False

    def hypr_events():
        import socket
        path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "hypr",
                            os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")
        keys = (b"workspace", b"openwindow", b"closewindow", b"movewindow", b"focusedmon", b"activespecial",
                b"moveworkspace", b"destroyworkspace")
        while True:
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.connect(path)
                buf = b""
                while True:
                    data = sock.recv(4096)
                    if not data:
                        break
                    buf += data
                    *lines, buf = buf.split(b"\n")
                    if any(ln.startswith(keys) for ln in lines):
                        GLib.idle_add(soon_check)
            except OSError:
                pass
            time.sleep(2)            # Hyprland restarting: try again
    threading.Thread(target=hypr_events, daemon=True).start()
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, 15, lambda: (loop.quit(), False)[1])
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, 1, lambda: (later(), True)[1])
    check_empty()
    rebuild()
    if not st.get("quit"):
        loop.run()
    try:
        if int(open(PIDF).read()) == os.getpid():
            os.remove(PIDF)
    except (OSError, ValueError):
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
