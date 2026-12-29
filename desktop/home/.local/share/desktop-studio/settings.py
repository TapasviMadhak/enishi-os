#!/usr/bin/env python3
"""Settings — one place for the common desktop settings (SUPER+comma).

  settings [page]        open on a page: performance, power, display, sound, input, network,
                         notifications, appearance, about
  settings --apply       regenerate hypridle.conf + input config from settings.json (no window)

Root-only things (performance modes, fans, power limits, charge limit, lid actions) go through
/usr/local/bin/desktop-admin (sudo NOPASSWD rule for that one script). It detects the hardware:
full fan/turbo/power-limit control on the MSI GF63, msi-ec on other MSI laptops, ACPI platform
profiles or power-profiles-daemon everywhere else.
"""
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/desktop-studio/settings.json")
HYPR = os.path.join(HOME, ".config/hypr")
BIN = os.path.join(HOME, ".local/bin")
ADMIN = ["sudo", "-n", "/usr/local/bin/desktop-admin"]
ADMIN_STATE = "/var/lib/desktop-admin/state"

DEFAULTS = {
    "power": {
        "ac":  {"dim": 300, "off": 600, "lock": 600, "suspend": 1800},
        "bat": {"dim": 120, "off": 300, "lock": 300, "suspend": 900},
        "lid_ac": "suspend", "lid_bat": "suspend", "power_key": "poweroff",
        "warn": 20, "critical": 8, "critical_action": "suspend", "leave_gaming_on_battery": True,
    },
    "gaming": {"no_animations": True, "no_blur": True, "dnd": True, "pause_wallpaper": True},
    "input": {"kb_layout": "us", "natural_scroll": True, "tap_to_click": True, "disable_while_typing": True,
              "sensitivity": 0.0, "accel_profile": "flat", "repeat_rate": 25, "repeat_delay": 600},
    "display": {"nightlight_temp": 4300},
    "sound": {"max_volume": 150},
    "eq": {"enabled": True, "preset": "flat", "bass": 0.0, "treble": 0.0, "bands": [0.0] * 10, "preamp": 0.0, "boost": 0.0},
}


def load():
    try:
        d = json.load(open(CONF))
    except Exception:  # noqa: BLE001
        d = {}
    out = {}
    for k, v in DEFAULTS.items():
        out[k] = {**v, **d.get(k, {})}
        if k == "power":
            out[k]["ac"] = {**v["ac"], **d.get(k, {}).get("ac", {})}
            out[k]["bat"] = {**v["bat"], **d.get(k, {}).get("bat", {})}
    return out


def save(s):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    json.dump(s, open(CONF + ".tmp", "w"), indent=1)
    os.replace(CONF + ".tmp", CONF)


def run(*cmd, timeout=20):
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def admin(*args):
    r = run(*ADMIN, *args, timeout=30)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return None


def read(path, default=""):
    try:
        return open(path).read().strip()
    except OSError:
        return default


PS = "/sys/class/power_supply"


def _ps(kind):
    out = []
    for n in sorted(os.listdir(PS)) if os.path.isdir(PS) else []:
        t = read(os.path.join(PS, n, "type"))
        if (kind == "bat" and t == "Battery" and os.path.exists(os.path.join(PS, n, "capacity"))) or \
           (kind == "ac" and t in ("Mains", "USB", "USB_C", "USB_PD")):
            out.append(os.path.join(PS, n) + "/")
    return out


def battery_dir():
    b = _ps("bat")
    return b[0] if b else None


def on_ac():
    vals = [read(a + "online") for a in _ps("ac")]
    return not vals or "1" in vals


def has_nvidia():
    for d in glob.glob("/sys/bus/pci/devices/*"):
        if read(d + "/vendor") == "0x10de" and read(d + "/class").startswith("0x03"):
            return True
    return False


# what the performance modes do on each hardware backend (see desktop-admin)
MODE_TEXT = {
    "msi-gf63": {"silent": "Quiet fans, eco CPU (20 W). Best for battery, reading, video.",
                 "balanced": "Automatic fans, normal CPU. Everyday use.",
                 "performance": "Turbo CPU, automatic fans. Heavy apps, compiling.",
                 "gaming": "Fans at MAX (Cooler Boost), turbo, tuned CPU limit, distraction-free desktop."},
    "msi-ec": {"silent": "Eco mode: quiet and cool. Best for battery.",
               "balanced": "Comfort mode. Everyday use.",
               "performance": "Sport/turbo mode. Heavy apps, compiling.",
               "gaming": "Turbo + Cooler Boost (if available), distraction-free desktop."},
    "profile": {"silent": "Quiet/low-power firmware profile. Best for battery.",
                "balanced": "Balanced firmware profile. Everyday use.",
                "performance": "Performance firmware profile. Heavy apps.",
                "gaming": "Performance profile + distraction-free desktop."},
    "ppd": {"silent": "Power saver: slower CPU, longer battery.",
            "balanced": "Balanced. Everyday use.",
            "performance": "Performance CPU profile. Heavy apps.",
            "gaming": "Performance profile + distraction-free desktop, auto for games."},
}
BACKEND_TEXT = {
    "msi-gf63": "MSI GF63 detected: full control of fans, Cooler Boost, turbo and CPU power, like MSI Center.",
    "msi-ec": "MSI laptop detected: turbo modes and Cooler Boost through the msi-ec driver.",
    "profile": "Uses your computer's firmware performance profiles.",
    "ppd": "Uses the system power profiles (CPU speed and energy use).",
}


def admin_state():
    st = {}
    for line in read(ADMIN_STATE).splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            st[k] = v
    return st


# --------------------------------------------------------------------------- generators
ACTIONS = [("dim", "Dim the screen"), ("lock", "Lock"), ("off", "Turn the screen off"), ("suspend", "Sleep")]


def write_hypridle(s):
    lines = ["# GENERATED by Settings (SUPER+comma) from ~/.config/desktop-studio/settings.json — edit there.",
             "general {",
             "    lock_cmd = pidof hyprlock || hyprlock",
             "    before_sleep_cmd = loginctl lock-session",
             "    after_sleep_cmd = sleep 1 && hyprctl dispatch 'hl.dsp.dpms({ action = \"on\" })'",
             "    inhibit_sleep = 3",
             "}", ""]
    for src, label in (("ac", "plugged in"), ("bat", "on battery")):
        for act, alabel in ACTIONS:
            t = int(s["power"][src][act])
            if t <= 0:
                continue
            lines += [f"# {alabel} after {t // 60} min ({label})", "listener {", f"    timeout = {t}",
                      f"    on-timeout = {BIN}/idle-do {src} {act}"]
            if act in ("dim", "off"):
                lines.append(f"    on-resume = {BIN}/idle-do resume {act}")
            lines += ["}", ""]
    open(os.path.join(HYPR, "hypridle.conf"), "w").write("\n".join(lines))
    run("pkill", "-x", "hypridle")
    time.sleep(0.3)
    subprocess.Popen(["setsid", "-f", "uwsm", "app", "--", "hypridle"], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def input_lua(s):
    i = s["input"]
    b = lambda v: "true" if v else "false"  # noqa: E731
    lay = re.sub(r"[^a-z,()_-]", "", str(i["kb_layout"]).lower()) or "us"
    acc = i["accel_profile"] if i["accel_profile"] in ("flat", "adaptive") else "flat"
    return ("hl.config({ input = { kb_layout = \"%s\", sensitivity = %.2f, accel_profile = \"%s\", "
            "repeat_rate = %d, repeat_delay = %d, touchpad = { natural_scroll = %s, tap_to_click = %s, "
            "disable_while_typing = %s } } })") % (lay, float(i["sensitivity"]), acc, int(i["repeat_rate"]),
                                                    int(i["repeat_delay"]), b(i["natural_scroll"]),
                                                    b(i["tap_to_click"]), b(i["disable_while_typing"]))


def write_input(s):
    lua = input_lua(s)
    open(os.path.join(HYPR, "config/settings.lua"), "w").write(
        "-- GENERATED by Settings (SUPER+comma): input options. Edit in the app.\n" + lua + "\n")
    run("hyprctl", "eval", lua)


def audio_devices(kind, runner):
    """[(name, friendly description)] for real outputs/inputs: no monitors, no EQ node, no unplugged HDMI."""
    import json as _j
    import re as _r
    try:
        items = _j.loads(runner("pactl", "-f", "json", "list", kind + "s") or "[]")
    except ValueError:
        items = []
    default = runner("pactl", f"get-default-{kind}").strip()
    out = []
    for d in items:
        n, desc = d.get("name", ""), d.get("description", "")
        if n.endswith(".monitor") or n.startswith("effect_") or d.get("properties", {}).get("node.virtual") == "true":
            continue
        ports = d.get("ports", [])
        if ports and all(p.get("availability") == "not available" for p in ports) and n != default:
            continue
        nice = desc
        if _r.search(r"Chipset|HD Audio|Built-in", desc):
            if "Speaker" in desc:
                nice = "Laptop speakers"
            elif "Headphone" in desc:
                nice = "Headphone jack"
            elif _r.search(r"HDMI|DisplayPort", desc):
                nice = "HDMI / DisplayPort " + (_r.search(r"(\d+)", desc.split("DisplayPort")[-1]) or [""] * 2)[1]
            elif _r.search(r"Mic|Microphone", desc):
                nice = "Laptop microphone"
        nice = _r.sub(r"\s*(USB-C|USB|Analog Stereo|Mono|Stereo|\(Stereo\))\s*", " ", nice).strip()
        out.append((n, nice))
    return out


# --------------------------------------------------------------------------- equalizer
EQ_CONF = os.path.join(HOME, ".config/pipewire/pipewire.conf.d/60-desktop-eq.conf")
EQ_BANDS = [32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
EQ_PRESETS = {  # 10 bands, dB
    "flat":       ("Flat", [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]),
    "bass":       ("Bass boost", [6, 5, 4, 2, 0, 0, 0, 0, 0, 0]),
    "deepbass":   ("Deep bass", [8, 7, 5, 2, -1, 0, 0, 0, 0, 0]),
    "treble":     ("Treble boost", [0, 0, 0, 0, 0, 1, 2, 4, 5, 6]),
    "vocal":      ("Vocal / podcast", [-2, -2, -1, 1, 3, 4, 4, 2, 0, -1]),
    "rock":       ("Rock", [5, 4, 2, -1, -2, -1, 2, 3, 4, 4]),
    "pop":        ("Pop", [-1, 1, 3, 4, 3, 0, -1, -1, 1, 2]),
    "electronic": ("Electronic", [5, 4, 1, 0, -2, 1, 0, 2, 4, 5]),
    "hiphop":     ("Hip-hop", [6, 5, 2, 3, -1, -1, 1, 0, 2, 3]),
    "loudness":   ("Loudness (quiet listening)", [6, 4, 1, 0, -1, 0, 0, 1, 4, 5]),
    "gaming":     ("Gaming (footsteps)", [-3, -2, -1, 0, 1, 3, 5, 5, 3, 1]),
    "speakers":   ("Laptop speakers", [-8, -5, 2, 3, 1, 0, 2, 3, 2, 1]),
}


def eq_gains(eq):
    """All filter gains, with an automatic preamp so boosts never clip."""
    bands = [float(x) for x in eq["bands"]]
    worst = max([0.0] + [b + (eq["bass"] if i < 3 else 0) + (eq["treble"] if i > 7 else 0) for i, b in enumerate(bands)])
    g = {"preamp:Gain": round(-worst * 0.8 + float(eq.get("preamp", 0)), 2),
         "bass:Gain": float(eq["bass"]), "treble:Gain": float(eq["treble"])}
    for i, b in enumerate(bands, 1):
        g[f"b{i}:Gain"] = b
    # limiter: "Volume boost" drives it harder; peaks are caught at -1 dBFS instead of clipping
    g["limiter:Input gain (G)"] = round(10 ** (float(eq.get("boost", 0)) / 20), 4)
    return g


def eq_write_conf(eq):
    g = eq_gains(eq)
    nodes = ['{ type = builtin name = preamp label = bq_highshelf control = { "Freq" = 0.0 "Q" = 1.0 "Gain" = %.2f } }' % g["preamp:Gain"],
             '{ type = builtin name = bass label = bq_lowshelf control = { "Freq" = 105.0 "Q" = 0.7 "Gain" = %.2f } }' % g["bass:Gain"]]
    for i, f in enumerate(EQ_BANDS, 1):
        nodes.append('{ type = builtin name = b%d label = bq_peaking control = { "Freq" = %.1f "Q" = 1.4 "Gain" = %.2f } }' % (i, f, g[f"b{i}:Gain"]))
    nodes.append('{ type = builtin name = treble label = bq_highshelf control = { "Freq" = 7000.0 "Q" = 0.7 "Gain" = %.2f } }' % g["treble:Gain"])
    nodes.append('{ type = ladspa name = limiter plugin = "/usr/lib/ladspa/lsp-plugins-ladspa.so" '
                 'label = "http://lsp-plug.in/plugins/ladspa/limiter_mono" control = { '
                 '"Input gain (G)" = %.4f "Threshold (G)" = 0.891 "Gain boost" = 0 "Lookahead (ms)" = 3.0 '
                 '"Release time (ms)" = 20.0 } }' % g["limiter:Input gain (G)"])
    names = ["preamp", "bass"] + [f"b{i}" for i in range(1, 11)] + ["treble", "limiter"]
    port_in = {"limiter": "Input"}  # LADSPA plugins name their ports; builtins use In/Out
    links = "\n".join('                { output = "%s:Out" input = "%s:%s" }' % (a, b, port_in.get(b, "In"))
                       for a, b in zip(names, names[1:]))
    conf = ("# GENERATED by Settings → Sound (equalizer). Edit it in the app.\n"
            "context.modules = [\n    { name = libpipewire-module-filter-chain\n        flags = [ nofail ]\n        args = {\n"
            "            node.description = \"Equalizer\"\n            media.name = \"Equalizer\"\n"
            "            filter.graph = {\n                nodes = [\n                    " + "\n                    ".join(nodes) +
            "\n                ]\n                links = [\n" + links + "\n                ]\n            }\n"
            "            audio.channels = 2\n            audio.position = [ FL FR ]\n"
            "            capture.props = {\n                node.name = \"effect_input.desktop_eq\"\n"
            "                media.class = Audio/Sink\n                filter.smart = true\n"
            "                filter.smart.name = \"desktop-eq\"\n                filter.smart.disabled = %s\n            }\n"
            "            playback.props = {\n                node.name = \"effect_output.desktop_eq\"\n"
            "                node.passive = true\n            }\n        }\n    }\n]\n") % ("false" if eq["enabled"] else "true")
    open(EQ_CONF, "w").write(conf)


def eq_node():
    try:
        for o in json.loads(run("pw-dump", timeout=5).stdout or "[]"):
            if o.get("info", {}).get("props", {}).get("node.name") == "effect_input.desktop_eq":
                return o["id"]
    except Exception:  # noqa: BLE001
        pass
    return None


def eq_apply(eq, gains=True, enabled=False):
    nid = eq_node()
    if nid is None:
        return False
    if gains:
        flat = " ".join(f'"{k}" {v:.2f}' for k, v in eq_gains(eq).items())
        run("pw-cli", "set-param", str(nid), "Props", "{ params = [ " + flat + " ] }")
    if enabled:
        run("pw-metadata", "-n", "filters", str(nid), "filter.smart.disabled",
            "false" if eq["enabled"] else "true", "Spa:String:JSON")
    return True


if len(sys.argv) > 1 and sys.argv[1] == "--apply":
    st = load()
    write_hypridle(st)
    write_input(st)
    sys.exit(0)

# --------------------------------------------------------------------------- UI
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

START = sys.argv[1] if len(sys.argv) > 1 else "performance"

TIMES = [(0, "Never"), (60, "1 minute"), (120, "2 minutes"), (180, "3 minutes"), (300, "5 minutes"),
         (600, "10 minutes"), (900, "15 minutes"), (1200, "20 minutes"), (1800, "30 minutes"),
         (2700, "45 minutes"), (3600, "1 hour"), (7200, "2 hours")]
LID = [("suspend", "Sleep"), ("lock", "Lock"), ("ignore", "Do nothing"), ("poweroff", "Shut down")]
POWERKEY = [("poweroff", "Shut down"), ("suspend", "Sleep"), ("ignore", "Do nothing")]

MODES = [
    ("silent", "Silent", 0xF032A, "Quiet fans, eco CPU (20 W). Best for battery, reading, video."),
    ("balanced", "Balanced", 0xF24E, "Automatic fans, normal CPU. Everyday use."),
    ("performance", "Performance", 0xF04C5, "Turbo CPU, automatic fans. Heavy apps, compiling."),
    ("gaming", "Gaming", 0xF0EB5, "Fans at MAX (Cooler Boost), turbo, tuned CPU limit, distraction-free desktop."),
]

CSS = """
.mode-card { background: alpha(@card_bg_color, 1); border-radius: 18px; padding: 16px; border: 2px solid transparent; }
.mode-card:hover { background: alpha(@accent_bg_color, 0.12); }
.mode-card.current { border-color: @accent_bg_color; background: alpha(@accent_bg_color, 0.16); }
.mode-glyph { font-family: "JetBrainsMono Nerd Font"; font-size: 30px; color: @accent_color; }
.mode-card.gaming .mode-glyph { color: #ff6b6b; }
.mode-name { font-weight: 800; font-size: 15px; }
.mode-desc { font-size: 12px; opacity: 0.75; }
.stat-box { background: alpha(@card_bg_color, 1); border-radius: 16px; padding: 12px 16px; }
.stat-big { font-size: 22px; font-weight: 800; font-family: "JetBrainsMono Nerd Font"; }
.stat-label { font-size: 11px; opacity: 0.7; font-weight: 600; }
.hot { color: #ff6b6b; }
.side-icon { font-family: "JetBrainsMono Nerd Font"; font-size: 16px; min-width: 22px; }
.code { font-family: "JetBrainsMono Nerd Font"; background: alpha(@card_bg_color, 1); border-radius: 8px; padding: 4px 8px; }
"""


def combo(title, subtitle, options, current, on_change):
    row = Adw.ComboRow(title=title, model=Gtk.StringList.new([o[1] for o in options]))
    if subtitle:
        row.set_subtitle(subtitle)
    keys = [o[0] for o in options]
    if current not in keys and isinstance(current, int):  # nearest time preset
        current = min(keys, key=lambda k: abs(k - current) if k else 10**9)
    row.set_selected(keys.index(current) if current in keys else 0)
    row.connect("notify::selected", lambda r, _: on_change(keys[r.get_selected()]))
    return row


def switch(title, subtitle, active, on_change):
    row = Adw.SwitchRow(title=title, active=bool(active))
    if subtitle:
        row.set_subtitle(subtitle)
    row.connect("notify::active", lambda r, _: on_change(r.get_active()))
    return row


def bg(fn, done=None):
    def work():
        r = fn()
        if done:
            GLib.idle_add(done, r)
    threading.Thread(target=work, daemon=True).start()


class Settings(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Settings", default_width=1060, default_height=740)
        self.s = load()
        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        split = Adw.NavigationSplitView(min_sidebar_width=220, max_sidebar_width=260)
        self.toasts.set_child(split)

        # sidebar
        side_tv = Adw.ToolbarView()
        side_tv.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Settings")))
        self.side = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.side.add_css_class("navigation-sidebar")
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        sc.set_child(self.side)
        side_tv.set_content(sc)
        split.set_sidebar(Adw.NavigationPage(title="Settings", child=side_tv))

        # content
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.content_title = Adw.WindowTitle()
        ctv = Adw.ToolbarView()
        ctv.add_top_bar(Adw.HeaderBar(title_widget=self.content_title))
        ctv.set_content(self.stack)
        self.content = Adw.NavigationPage(title="Settings", child=ctv)
        split.set_content(self.content)

        self.pages = [
            ("performance", "Performance and gaming", 0xF0EB5, self.page_performance),
            ("power", "Power and battery", 0xF0079, self.page_power),
            ("display", "Display", 0xF0379, self.page_display),
            ("sound", "Sound", 0xF057E, self.page_sound),
            ("input", "Mouse and keyboard", 0xF030C, self.page_input),
            ("network", "Network and Bluetooth", 0xF05A9, self.page_network),
            ("notifications", "Notifications", 0xF009A, self.page_notifications),
            ("appearance", "Appearance", 0xF03D8, self.page_appearance),
            ("about", "About this computer", 0xF02FD, self.page_about),
        ]
        self.built = {}
        for key, title, glyph, _ in self.pages:
            row = Gtk.ListBoxRow()
            row.key = key
            box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=6)
            g = Gtk.Label(label=chr(glyph))
            g.add_css_class("side-icon")
            box.append(g)
            box.append(Gtk.Label(label=title, xalign=0))
            row.set_child(box)
            self.side.append(row)
        self.side.connect("row-selected", lambda lb, row: row and self.show_page(row.key))
        start = next((i for i, p in enumerate(self.pages) if p[0] == START), 0)
        self.side.select_row(self.side.get_row_at_index(start))

        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", lambda c, kv, *_: (self.close(), True)[1] if kv == Gdk.KEY_Escape else False)
        self.add_controller(kc)
        GLib.timeout_add_seconds(2, self.tick)

    def toast(self, msg, t=2):
        self.toasts.add_toast(Adw.Toast(title=msg, timeout=t))

    def show_page(self, key):
        title = next(p[1] for p in self.pages if p[0] == key)
        if key not in self.built:
            page = Adw.PreferencesPage()
            next(p[3] for p in self.pages if p[0] == key)(page)
            self.stack.add_named(page, key)
            self.built[key] = page
        self.stack.set_visible_child_name(key)
        self.content_title.set_title(title)
        self.content.set_title(title)
        self.current = key

    def setv(self, section, key, val, then=None):
        self.s[section][key] = val
        save(self.s)
        if then:
            then()

    # ======================================================================= performance
    def page_performance(self, page):
        live = admin("status") or {}
        st = admin_state()
        backend = live.get("backend") or st.get("backend") or "ppd"
        caps = live.get("caps") or {}
        texts = MODE_TEXT.get(backend, MODE_TEXT["ppd"])
        g = Adw.PreferencesGroup(title="Performance mode", description=BACKEND_TEXT.get(backend, ""))
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2,
                           max_children_per_line=4, row_spacing=10, column_spacing=10)
        self.mode_cards = {}
        for key, name, glyph, desc in MODES:
            desc = texts.get(key, desc)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("mode-card")
            card.add_css_class(key)
            gl = Gtk.Label(label=chr(glyph), xalign=0)
            gl.add_css_class("mode-glyph")
            card.append(gl)
            n = Gtk.Label(label=name, xalign=0)
            n.add_css_class("mode-name")
            card.append(n)
            d = Gtk.Label(label=desc, xalign=0, wrap=True, max_width_chars=22, width_chars=12)
            d.add_css_class("mode-desc")
            card.append(d)
            click = Gtk.GestureClick()
            click.connect("released", lambda *_, k=key: self.set_mode(k))
            card.add_controller(click)
            card.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            flow.append(card)
            self.mode_cards[key] = card
        g.add(flow)
        page.add(g)
        self.mark_mode(st.get("mode", "balanced"))

        live = Adw.PreferencesGroup(title="Right now")
        stats = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=2,
                            max_children_per_line=4, row_spacing=10, column_spacing=10)
        self.stat = {}
        for key, label in (("cpu", "CPU temperature"), ("gpu", "GPU temperature"), ("fan", "Fan speed"),
                           ("power", "Power source")):
            b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            b.add_css_class("stat-box")
            v = Gtk.Label(label="…", xalign=0, ellipsize=3, width_chars=6)
            v.add_css_class("stat-big")
            lab = Gtk.Label(label=label, xalign=0)
            lab.add_css_class("stat-label")
            b.append(v)
            b.append(lab)
            stats.append(b)
            self.stat[key] = v
        live.add(stats)
        page.add(live)

        fans = Adw.PreferencesGroup(title="Fans and CPU power")
        self.boost_row = switch("Cooler Boost", "Run the fans at maximum in any mode (always on in Gaming mode)",
                                st.get("boost") == "1", lambda on: bg(lambda: admin("boost", "on" if on else "off"),
                                                                      lambda r: self.toast("Cooler Boost " + ("on" if on else "off"))))
        if caps.get("boost"):
            fans.add(self.boost_row)
        pl1 = Adw.SpinRow.new_with_range(15, 45, 1)
        pl1.set_title("Gaming mode CPU limit (sustained)")
        pl1.set_subtitle("Watts. MSI Center uses about 35–39 W. Lower = cooler and steadier, higher = faster bursts")
        pl1.set_value(int(st.get("gpl1", 39)))
        pl2 = Adw.SpinRow.new_with_range(15, 90, 1)
        pl2.set_title("Gaming mode CPU limit (short boost)")
        pl2.set_subtitle("Watts, for the first seconds of a heavy load")
        pl2.set_value(int(st.get("gpl2", 45)))
        self._pl_timer = 0

        def pl_changed(*_):
            if self._pl_timer:
                GLib.source_remove(self._pl_timer)
            a, b = int(pl1.get_value()), max(int(pl1.get_value()), int(pl2.get_value()))
            self._pl_timer = GLib.timeout_add(700, lambda: (bg(lambda: admin("gaming-limit", str(a), str(b)),
                                                                lambda r: self.toast(f"Gaming CPU limit {a} W / {b} W")),
                                                             setattr(self, "_pl_timer", 0), False)[2])
        pl1.connect("notify::value", pl_changed)
        pl2.connect("notify::value", pl_changed)
        if caps.get("power_limits"):
            fans.add(pl1)
            fans.add(pl2)
        if caps.get("boost") or caps.get("power_limits"):
            page.add(fans)

        gm = Adw.PreferencesGroup(title="While Gaming mode is on",
                                  description="Turn it on here, with SUPER+SHIFT+G, from the bar, or automatically for "
                                              "games started with gamemoderun.")
        for key, title, sub in (("no_animations", "Turn off animations", "Snappier window switching"),
                                ("no_blur", "Turn off blur and shadows", "Frees the GPU for the game"),
                                ("dnd", "Do Not Disturb", "Hide notification pop-ups"),
                                ("pause_wallpaper", "Pause the video wallpaper", "Saves GPU and keeps the laptop cooler")):
            gm.add(switch(title, sub, self.s["gaming"][key], lambda v, k=key: self.setv("gaming", k, v)))
        auto = Adw.ActionRow(title="Automatic for games",
                             subtitle="Steam → game → Properties → Launch options. Gaming mode turns on when the game "
                                      "starts and off when it quits. The screen also never sleeps in Gaming mode.")
        code = Gtk.Label(label="gamemoderun %command%", selectable=True, valign=Gtk.Align.CENTER)
        code.add_css_class("code")
        auto.add_suffix(code)
        cp = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Copy")
        cp.add_css_class("flat")
        cp.connect("clicked", lambda *_: (Gdk.Display.get_default().get_clipboard().set("gamemoderun %command%"),
                                          self.toast("Copied")))
        auto.add_suffix(cp)
        gm.add(auto)
        gpu = Adw.ActionRow(title="Run a game on the NVIDIA GPU",
                            subtitle="Steam picks it automatically; for other apps prefix the command")
        c2 = Gtk.Label(label="prime-run %command%", selectable=True, valign=Gtk.Align.CENTER)
        c2.add_css_class("code")
        gpu.add_suffix(c2)
        if has_nvidia():
            gm.add(gpu)
        page.add(gm)
        self.refresh_live()

    def mark_mode(self, mode):
        for k, c in getattr(self, "mode_cards", {}).items():
            (c.add_css_class if k == mode else c.remove_css_class)("current")

    def set_mode(self, mode):
        cur = admin_state().get("mode", "balanced")
        if mode == cur:
            return
        self.toast("Switching…", 1)
        if mode == "gaming":
            fn = lambda: run(os.path.join(BIN, "gaming-mode"), "on")  # noqa: E731
        elif cur == "gaming":
            def fn():
                open(os.path.join(HOME, ".cache/desktop-studio/gaming-prev-mode"), "w").write(mode)
                return run(os.path.join(BIN, "gaming-mode"), "off")
        else:
            fn = lambda: (admin("mode", mode), run("pkill", "-RTMIN+12", "waybar"))  # noqa: E731

        def done(_):
            st = admin_state()
            self.mark_mode(st.get("mode"))
            self.boost_row.set_active(st.get("boost") == "1" or st.get("mode") == "gaming")
            self.toast(f"{dict((m[0], m[1]) for m in MODES)[st.get('mode', mode)]} mode on")
        bg(fn, done)

    def refresh_live(self):
        if not hasattr(self, "stat"):
            return

        def gather():
            out = {}
            for hw in os.listdir("/sys/class/hwmon"):
                base = os.path.join("/sys/class/hwmon", hw)
                name = read(os.path.join(base, "name"))
                if name in ("coretemp", "k10temp", "zenpower") and "cpu" not in out:
                    out["cpu"] = int(read(os.path.join(base, "temp1_input"), "0")) // 1000
                if os.path.exists(os.path.join(base, "fan1_input")):
                    out["fan"] = int(read(os.path.join(base, "fan1_input"), "0"))
            # root helper only every 10 s (each sudo call is logged); the rest is user-readable
            if time.time() - getattr(self, "_last_admin", 0) > 9:
                self._last_admin = time.time()
                self._admin_cache = admin("status") or {}
            st = getattr(self, "_admin_cache", {})
            out["gpu"] = st.get("gpu_temp")
            out["ac"] = on_ac()
            out["mode"] = admin_state().get("mode")
            return out

        def show(o):
            if "cpu" in o:
                self.stat["cpu"].set_text(f"{o['cpu']}°C")
                (self.stat["cpu"].add_css_class if o["cpu"] >= 90 else self.stat["cpu"].remove_css_class)("hot")
            self.stat["gpu"].set_text(f"{o['gpu']}°C" if o.get("gpu") else "n/a")
            self.stat["fan"].set_text(f"{o.get('fan', 0):,} rpm")
            self.stat["power"].set_text(("Plugged in" if o["ac"] else "Battery") if battery_dir() else "Mains (desktop)")
            if o.get("mode"):
                self.mark_mode(o["mode"])
        bg(gather, show)

    def tick(self):
        if getattr(self, "current", None) == "performance":
            self.refresh_live()
        if getattr(self, "current", None) == "power" and hasattr(self, "bat_row"):
            self.refresh_battery()
        return True

    # ======================================================================= power
    def page_power(self, page):
        p = self.s["power"]
        g = Adw.PreferencesGroup(title="Battery")
        if not battery_dir():
            g.add(Adw.ActionRow(title="No battery found", subtitle="This looks like a desktop PC: battery options are hidden"))
            page.add(g)
        self.bat_row = Adw.ActionRow(title="Battery")
        self.bat_health = Adw.ActionRow(title="Battery health")
        if battery_dir():
            g.add(self.bat_row)
            g.add(self.bat_health)
        bdir = battery_dir() or "/nonexistent/"
        charge = int(admin_state().get("charge", read(bdir + "charge_control_end_threshold", "100")) or 100)
        charge_ok = (admin("status") or {}).get("caps", {}).get("charge_limit", False)
        charge_row = combo("Charge limit", "Stopping at 80% makes the battery last years longer if you're mostly plugged in",
                    [(100, "Full (100%)"), (90, "90%"), (80, "80% (recommended when plugged in)"), (60, "60% (max lifespan)")],
                    charge, lambda v: bg(lambda: admin("charge-limit", str(v)), lambda r: self.toast(f"Charging stops at {v}%")))
        if charge_ok:
            g.add(charge_row)
        if battery_dir():
            page.add(g)
        self.refresh_battery()

        for src, title in (("ac", "When plugged in"), ("bat", "On battery")):
            gg = Adw.PreferencesGroup(title=title)
            for act, label in (("dim", "Dim the screen after"), ("off", "Turn the screen off after"),
                               ("lock", "Lock after"), ("suspend", "Sleep after")):
                gg.add(combo(label, None, TIMES, int(p[src][act]),
                             lambda v, s_=src, a=act: self.set_idle(s_, a, v)))
            page.add(gg)

        lid = Adw.PreferencesGroup(title="Lid and power button")
        lid.add(combo("When the lid is closed on battery", None, LID, p["lid_bat"], lambda v: self.set_logind("lid_bat", v)))
        lid.add(combo("When the lid is closed while plugged in", None, LID, p["lid_ac"], lambda v: self.set_logind("lid_ac", v)))
        lid.add(combo("Power button", None, POWERKEY, p["power_key"], lambda v: self.set_logind("power_key", v)))
        page.add(lid)

        low = Adw.PreferencesGroup(title="Low battery")
        w = Adw.SpinRow.new_with_range(5, 50, 1)
        w.set_title("Warn me at (%)")
        w.set_value(p["warn"])
        w.connect("notify::value", lambda r, _: self.setv("power", "warn", int(r.get_value())))
        low.add(w)
        c = Adw.SpinRow.new_with_range(2, 30, 1)
        c.set_title("Critical level (%)")
        c.set_value(p["critical"])
        c.connect("notify::value", lambda r, _: self.setv("power", "critical", int(r.get_value())))
        low.add(c)
        low.add(combo("At the critical level", None, [("suspend", "Sleep"), ("poweroff", "Shut down"), ("nothing", "Only warn")],
                      p["critical_action"], lambda v: self.setv("power", "critical_action", v)))
        low.add(switch("Leave Gaming mode when unplugged", "Max fans and turbo drain the battery quickly",
                       p["leave_gaming_on_battery"], lambda v: self.setv("power", "leave_gaming_on_battery", v)))
        if battery_dir():
            page.add(low)

    def refresh_battery(self):
        B = battery_dir()
        if not B:
            return
        cap, status = read(B + "capacity", "?"), read(B + "status", "?")
        try:
            pre = "charge" if os.path.exists(B + "charge_now") else "energy"   # some batteries report µWh
            now, rate = int(read(B + pre + "_now", "0")), int(read(B + ("current_now" if pre == "charge" else "power_now"), "0"))
            full = int(read(B + pre + "_full", "1"))
            if rate > 0 and status == "Discharging":
                h = now / rate
                status += f", about {int(h)} h {int(h * 60 % 60)} min left"
            elif rate > 0 and status == "Charging":
                h = (full - now) / rate
                status += f", full in {int(h)} h {int(h * 60 % 60)} min"
            design = int(read(B + pre + "_full_design", "1"))
            self.bat_health.set_subtitle(f"{full * 100 // max(design, 1)}% of original capacity · {read(B + 'cycle_count', '?')} charge cycles")
        except ValueError:
            pass
        self.bat_row.set_subtitle(f"{cap}% · {status}")

    def set_idle(self, src, act, v):
        self.s["power"][src][act] = v
        save(self.s)
        bg(lambda: write_hypridle(self.s), lambda _: self.toast("Sleep timing saved"))

    def set_logind(self, key, v):
        self.setv("power", key, v)
        p = self.s["power"]
        bg(lambda: run(*ADMIN, "logind", p["lid_bat"], p["lid_ac"], p["power_key"]),
           lambda r: self.toast("Saved" if r.returncode == 0 else "Could not save (desktop-admin)"))

    # ======================================================================= display
    def page_display(self, page):
        g = Adw.PreferencesGroup(title="Screen")
        cur = int(run("brightnessctl", "get").stdout.strip() or 0)
        mx = int(run("brightnessctl", "max").stdout.strip() or 1)
        bri = Adw.ActionRow(title="Brightness")
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
        sc.set_value(round(cur * 100 / mx))
        sc.set_hexpand(True)
        sc.set_size_request(320, -1)
        sc.connect("value-changed", lambda s: run("brightnessctl", "-q", "set", f"{int(s.get_value())}%"))
        bri.add_suffix(sc)
        g.add(bri)
        mon = (open(os.path.join(HYPR, "config/monitors.lua")).read())
        m = re.search(r"^SCALE = ([0-9.]+)", mon, re.M)
        g.add(combo("Scale", "Size of everything on screen", [("1.0", "100%"), ("1.25", "125% (recommended)"), ("1.5", "150%")],
                    m.group(1) if m else "1.25", lambda v: bg(lambda: run(os.path.join(BIN, "display-scale"), v))))
        info = json.loads(run("hyprctl", "monitors", "-j").stdout or "[]")
        if info:
            mo = info[0]
            g.add(Adw.ActionRow(title="Resolution", subtitle=f"{mo['width']} × {mo['height']} at {mo['refreshRate']:.0f} Hz ({mo['name']})"))
        page.add(g)

        n = Adw.PreferencesGroup(title="Night light", description="Warmer colors in the evening are easier on the eyes")
        on = run("pgrep", "-x", "hyprsunset").returncode == 0
        n.add(switch("Night light", None, on, lambda v: self.nightlight(v)))
        n.add(combo("Warmth", None, [(5500, "Slight (5500 K)"), (4300, "Medium (4300 K)"), (3500, "Warm (3500 K)"), (2700, "Very warm (2700 K)")],
                    self.s["display"]["nightlight_temp"], lambda v: self.setv("display", "nightlight_temp", v, self.nightlight_restart)))
        page.add(n)

    def nightlight(self, on):
        running = run("pgrep", "-x", "hyprsunset").returncode == 0
        if on != running:
            run(os.path.join(BIN, "nightlight"), "toggle")

    def nightlight_restart(self):
        if run("pgrep", "-x", "hyprsunset").returncode == 0:
            run(os.path.join(BIN, "nightlight"), "toggle")
            run(os.path.join(BIN, "nightlight"), "toggle")

    # ======================================================================= sound
    def page_sound(self, page):
        for kind, title in (("sink", "Output"), ("source", "Input (microphone)")):
            g = Adw.PreferencesGroup(title=title)
            default = run("pactl", f"get-default-{kind}").stdout.strip()
            devs = audio_devices(kind, lambda *a: run(*a).stdout)
            if devs:
                g.add(combo("Device", None, devs, default,
                            lambda v, k=kind: (run("pactl", f"set-default-{k}", v), self.toast("Device changed"))))
            vol = run("pactl", f"get-{kind}-volume", f"@DEFAULT_{kind.upper()}@").stdout
            mv = re.search(r"(\d+)%", vol)
            row = Adw.ActionRow(title="Volume")
            top = self.s["sound"]["max_volume"] if kind == "sink" else 100
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, top, 1)
            if top > 100:
                sc.add_mark(100, Gtk.PositionType.BOTTOM, "100%")
            sc.set_draw_value(True)
            sc.set_value_pos(Gtk.PositionType.LEFT)
            sc.set_format_value_func(lambda _s, v: f"{v:.0f}%")
            sc.set_value(int(mv.group(1)) if mv else 50)
            sc.set_size_request(320, -1)
            sc.connect("value-changed", lambda s, k=kind: run("pactl", f"set-{k}-volume", f"@DEFAULT_{k.upper()}@", f"{int(s.get_value())}%"))
            row.add_suffix(sc)
            g.add(row)
            if kind == "sink":
                g.add(combo("Maximum volume", "Above 100% amplifies digitally: louder, but loud songs may crackle. "
                            "“Volume boost” below is the cleaner way to get louder.",
                            [("100", "100%"), ("125", "125%"), ("150", "150%")],
                            str(self.s["sound"]["max_volume"]), self.set_max_volume))
            muted = "yes" in run("pactl", f"get-{kind}-mute", f"@DEFAULT_{kind.upper()}@").stdout
            g.add(switch("Mute", None, muted, lambda v, k=kind: run("pactl", f"set-{k}-mute", f"@DEFAULT_{k.upper()}@", "1" if v else "0")))
            page.add(g)
        self.build_balance(page)
        self.build_eq(page)
        more = Adw.PreferencesGroup()
        b = Adw.ButtonRow(title="Advanced sound settings (per-app volume)…")
        b.connect("activated", lambda *_: subprocess.Popen(["uwsm", "app", "--", "pavucontrol"]))
        more.add(b)
        page.add(more)

    def set_max_volume(self, v):
        self.s["sound"]["max_volume"] = int(v)
        save(self.s)
        out = run("pactl", "get-sink-volume", "@DEFAULT_SINK@").stdout
        cur = [int(x) for x in re.findall(r"(\d+)%", out)[:2]]
        if cur and max(cur) > int(v):
            run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{v}%")
        bg(lambda: (run(os.path.join(HOME, ".local/bin/desktopctl"), "build"), run("pkill", "-SIGUSR2", "-x", "waybar")),
           lambda _: self.toast(f"Maximum volume set to {v}% — reopen Sound to resize the slider"))

    def build_balance(self, page):
        g = Adw.PreferencesGroup(title="Balance")
        out = run("pactl", "get-sink-volume", "@DEFAULT_SINK@").stdout
        vals = [int(x) for x in re.findall(r"(\d+)%", out)[:2]] or [100, 100]
        left, right = (vals + vals)[:2]
        top = max(left, right, 1)
        row = Adw.ActionRow(title="Left / right", subtitle="Center is normal")
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -100, 100, 5)
        sc.set_value((right - left) * 100 / top)
        sc.add_mark(0, Gtk.PositionType.BOTTOM, None)
        sc.set_size_request(320, -1)

        def bal(s):
            v = s.get_value()
            o = run("pactl", "get-sink-volume", "@DEFAULT_SINK@").stdout
            cur = max([int(x) for x in re.findall(r"(\d+)%", o)[:2]] or [100])
            l_, r_ = (cur if v <= 0 else round(cur * (100 - v) / 100)), (cur if v >= 0 else round(cur * (100 + v) / 100))
            run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{l_}%", f"{r_}%")
        sc.connect("value-changed", bal)
        row.add_suffix(sc)
        g.add(row)
        page.add(g)

    def build_eq(self, page):
        eq = self.s["eq"]
        g = Adw.PreferencesGroup(title="Equalizer",
                                 description="Bass, treble and a 10-band equalizer for everything you play, on "
                                             "speakers and headphones. Volume is lowered automatically when you boost, "
                                             "so it never distorts.")
        self._eq_timer = 0
        g.add(switch("Equalizer", None, eq["enabled"], lambda v: self.eq_set(enabled=v)))
        keys = list(EQ_PRESETS)
        self.eq_preset = combo("Preset", None, [(k, EQ_PRESETS[k][0]) for k in keys] + [("custom", "Custom")],
                               eq.get("preset", "flat"), lambda v: v != "custom" and self.eq_set(preset=v))
        g.add(self.eq_preset)
        self.eq_scales = {}
        for key, title, sub in (("bass", "Bass", "Low end: kick drums, bass lines"),
                                ("treble", "Treble", "High end: cymbals, clarity, detail")):
            r = Adw.ActionRow(title=title, subtitle=sub)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -12, 12, 0.5)
            sc.set_value(float(eq[key]))
            sc.add_mark(0, Gtk.PositionType.BOTTOM, None)
            sc.set_size_request(320, -1)
            sc.set_format_value_func(lambda _s, v: f"{v:+.1f} dB")
            sc.set_draw_value(True)
            sc.connect("value-changed", lambda s_, k=key: self.eq_set(**{k: round(s_.get_value(), 1)}))
            r.add_suffix(sc)
            g.add(r)
            self.eq_scales[key] = sc
        r = Adw.ActionRow(title="Volume boost", subtitle="Louder without crackling: a limiter catches the peaks")
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 12, 0.5)
        sc.set_value(float(eq.get("boost", 0)))
        sc.set_size_request(320, -1)
        sc.set_draw_value(True)
        sc.set_format_value_func(lambda _s, v: f"+{v:.1f} dB")
        sc.connect("value-changed", lambda s_: self.eq_set(boost=round(s_.get_value(), 1)))
        r.add_suffix(sc)
        g.add(r)
        page.add(g)

        g2 = Adw.PreferencesGroup(title="10-band equalizer")
        box = Gtk.Box(spacing=4, homogeneous=True, margin_top=6, margin_bottom=6)
        box.add_css_class("card")
        box.set_margin_start(0)
        self.eq_bands = []
        for i, f in enumerate(EQ_BANDS):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=10, margin_bottom=10)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -12, 12, 0.5)
            sc.set_inverted(True)
            sc.set_size_request(-1, 170)
            sc.set_value(float(eq["bands"][i]))
            sc.add_mark(0, Gtk.PositionType.RIGHT, None)
            sc.set_draw_value(True)
            sc.set_value_pos(Gtk.PositionType.TOP)
            sc.set_format_value_func(lambda _s, v: f"{v:+.0f}")
            sc.connect("value-changed", lambda s_, idx=i: self.eq_band(idx, s_.get_value()))
            col.append(sc)
            lab = Gtk.Label(label=f"{f // 1000}k" if f >= 1000 else str(f))
            lab.add_css_class("dim-label")
            col.append(lab)
            box.append(col)
            self.eq_bands.append(sc)
        reset = Gtk.Button(label="Reset to flat", valign=Gtk.Align.CENTER)
        reset.add_css_class("flat")
        reset.connect("clicked", lambda *_: self.eq_set(preset="flat"))
        g2.set_header_suffix(reset)
        g2.add(box)
        page.add(g2)

    def eq_band(self, idx, v):
        if getattr(self, "_eq_loading", False):
            return
        self.s["eq"]["bands"][idx] = round(v, 1)
        self.s["eq"]["preset"] = "custom"
        self.eq_preset.set_selected(len(EQ_PRESETS))
        self.eq_commit()

    def eq_set(self, enabled=None, preset=None, **vals):
        if getattr(self, "_eq_loading", False):
            return
        eq = self.s["eq"]
        if enabled is not None:
            eq["enabled"] = enabled
            save(self.s)
            bg(lambda: (eq_write_conf(eq), eq_apply(eq, gains=False, enabled=True)),
               lambda _: self.toast("Equalizer " + ("on" if enabled else "off")))
            return
        if preset:
            eq["preset"] = preset
            eq["bands"] = [float(x) for x in EQ_PRESETS[preset][1]]
            if preset == "flat":
                eq["bass"] = eq["treble"] = 0.0
            self._eq_loading = True  # move the sliders without re-triggering
            for sc, v in zip(self.eq_bands, eq["bands"]):
                sc.set_value(v)
            for k in ("bass", "treble"):
                self.eq_scales[k].set_value(eq[k])
            self.eq_preset.set_selected(list(EQ_PRESETS).index(preset))
            self._eq_loading = False
        eq.update(vals)
        self.eq_commit()

    def eq_commit(self):
        save(self.s)
        if self._eq_timer:
            GLib.source_remove(self._eq_timer)

        def go():
            self._eq_timer = 0
            eq = dict(self.s["eq"])
            bg(lambda: (eq_apply(eq), eq_write_conf(eq)))
            return False
        self._eq_timer = GLib.timeout_add(120, go)

    # ======================================================================= input
    def page_input(self, page):
        i = self.s["input"]

        def upd(k, v):
            self.s["input"][k] = v
            save(self.s)
            bg(lambda: write_input(self.s))
        t = Adw.PreferencesGroup(title="Touchpad")
        t.add(switch("Natural scrolling", "Content moves with your fingers", i["natural_scroll"], lambda v: upd("natural_scroll", v)))
        t.add(switch("Tap to click", None, i["tap_to_click"], lambda v: upd("tap_to_click", v)))
        t.add(switch("Disable while typing", None, i["disable_while_typing"], lambda v: upd("disable_while_typing", v)))
        page.add(t)
        m = Adw.PreferencesGroup(title="Pointer")
        sp = Adw.ActionRow(title="Pointer speed")
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -1, 1, 0.05)
        sc.set_value(float(i["sensitivity"]))
        sc.add_mark(0, Gtk.PositionType.BOTTOM, None)
        sc.set_size_request(320, -1)
        self._sens_timer = 0

        def sens(s):
            if self._sens_timer:
                GLib.source_remove(self._sens_timer)
            self._sens_timer = GLib.timeout_add(300, lambda: (upd("sensitivity", round(s.get_value(), 2)),
                                                              setattr(self, "_sens_timer", 0), False)[2])
        sc.connect("value-changed", sens)
        sp.add_suffix(sc)
        m.add(sp)
        m.add(combo("Acceleration", "Flat is best for games and precise pointing",
                    [("flat", "Flat (no acceleration)"), ("adaptive", "Adaptive")], i["accel_profile"],
                    lambda v: upd("accel_profile", v)))
        page.add(m)
        k = Adw.PreferencesGroup(title="Keyboard")
        rr = Adw.SpinRow.new_with_range(10, 60, 1)
        rr.set_title("Key repeat speed")
        rr.set_subtitle("Characters per second while a key is held")
        rr.set_value(i["repeat_rate"])
        rr.connect("notify::value", lambda r, _: upd("repeat_rate", int(r.get_value())))
        k.add(rr)
        rd = Adw.SpinRow.new_with_range(150, 1000, 50)
        rd.set_title("Delay before repeating (ms)")
        rd.set_value(i["repeat_delay"])
        rd.connect("notify::value", lambda r, _: upd("repeat_delay", int(r.get_value())))
        k.add(rd)
        lay = Adw.EntryRow(title="Keyboard layouts (comma separated, e.g. us,in)", text=i["kb_layout"])
        lay.set_show_apply_button(True)
        lay.connect("apply", lambda r: upd("kb_layout", r.get_text().strip() or "us"))
        k.add(lay)
        kb = Adw.ButtonRow(title="Keyboard shortcuts…")
        kb.connect("activated", lambda *_: subprocess.Popen([os.path.join(BIN, "keybinds")]))
        k.add(kb)
        page.add(k)

    # ======================================================================= network
    def page_network(self, page):
        g = Adw.PreferencesGroup(title="Wi-Fi")
        wifi_on = run("nmcli", "radio", "wifi").stdout.strip() == "enabled"
        g.add(switch("Wi-Fi", None, wifi_on, lambda v: bg(lambda: run("nmcli", "radio", "wifi", "on" if v else "off"))))
        act = run("nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active").stdout
        cur = next((l.split(":")[0] for l in act.splitlines() if "wireless" in l or "ethernet" in l), "Not connected")
        r = Adw.ActionRow(title="Connected to", subtitle=cur)
        g.add(r)
        b = Adw.ButtonRow(title="Choose a network…")
        b.connect("activated", lambda *_: subprocess.Popen([os.path.join(BIN, "panel"), "network"]))
        g.add(b)
        b2 = Adw.ButtonRow(title="Advanced connection settings…")
        b2.connect("activated", lambda *_: subprocess.Popen(["uwsm", "app", "--", "nm-connection-editor"]))
        g.add(b2)
        page.add(g)
        bt = Adw.PreferencesGroup(title="Bluetooth")
        on = "Powered: yes" in run("bluetoothctl", "show").stdout
        bt.add(switch("Bluetooth", None, on, lambda v: bg(lambda: run("bluetoothctl", "power", "on" if v else "off"))))
        bt_conn = []
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            objs = bus.call_sync("org.bluez", "/", "org.freedesktop.DBus.ObjectManager",
                                 "GetManagedObjects", None, GLib.VariantType("(a{oa{sa{sv}}})"),
                                 Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
            for ifaces in objs.values():
                d = ifaces.get("org.bluez.Device1")
                if d and d.get("Connected"):
                    bt_conn.append(str(d.get("Alias") or d.get("Name") or d.get("Address") or ""))
        except Exception:  # noqa: BLE001
            pass
        bt.add(Adw.ActionRow(title="Connected to", subtitle=", ".join(bt_conn) if bt_conn else "Not connected"))
        b3 = Adw.ButtonRow(title="Devices…")
        b3.connect("activated", lambda *_: subprocess.Popen([os.path.join(BIN, "panel"), "bluetooth"]))
        bt.add(b3)
        page.add(bt)
        air = Adw.PreferencesGroup(title="Airplane mode")
        air.add(switch("Airplane mode", "Turns off Wi-Fi and Bluetooth", not wifi_on and not on,
                       lambda v: bg(lambda: (run("nmcli", "radio", "all", "off" if v else "on"),
                                             run("bluetoothctl", "power", "off" if v else "on")))))
        page.add(air)

    # ======================================================================= notifications
    def page_notifications(self, page):
        g = Adw.PreferencesGroup(title="Notifications")
        dnd = run("swaync-client", "-D").stdout.strip() == "true"
        g.add(switch("Do Not Disturb", "Hide pop-ups (they still go to the notification center). Shortcut: SUPER+SHIFT+A",
                     dnd, lambda v: run("swaync-client", "-dn" if v else "-df")))
        b = Adw.ButtonRow(title="Open the notification center")
        b.connect("activated", lambda *_: run("swaync-client", "-t", "-sw"))
        g.add(b)
        c = Adw.ButtonRow(title="Clear all notifications")
        c.connect("activated", lambda *_: (run("swaync-client", "-C"), self.toast("Cleared")))
        g.add(c)
        page.add(g)

    # ======================================================================= appearance
    def page_appearance(self, page):
        g = Adw.PreferencesGroup(title="Look and feel")
        for title, sub, cmd in (("Theme, bar and workspaces", "Colors, bar style, bar features (SUPER+SHIFT+T)", "appearance"),
                                ("Desktop pets", "Coco, Mochi and Yuzu: switch them on or off, rename, size", "appearance pets"),
                                ("Wallpapers", "Pictures and live wallpapers (SUPER+SHIFT+W)", "wallpaper-engine"),
                                ("Keyboard shortcuts", "View and change every shortcut (SUPER+F1)", "keybinds"),
                                ("App grid", "Launcher options: layout, icon size", "launcher")):
            r = Adw.ActionRow(title=title, subtitle=sub, activatable=True)
            r.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            r.connect("activated", lambda *_, c=cmd: subprocess.Popen([os.path.join(BIN, c.split()[0])] + c.split()[1:]))
            g.add(r)
        page.add(g)

    # ======================================================================= about
    def page_about(self, page):
        kit = Adw.PreferencesGroup()
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_bottom=8)
        logo = Gtk.Image.new_from_icon_name("enishi")
        logo.set_pixel_size(96)
        head.append(logo)
        name = Gtk.Label(label="Enishi OS")
        name.add_css_class("title-1")
        head.append(name)
        rel = read("/etc/enishi-release").splitlines()
        sub = Gtk.Label(label=(rel[0] if rel else "Enishi OS") + "\nCachyOS + Hyprland, built for gaming",
                        justify=Gtk.Justification.CENTER)
        sub.add_css_class("dim-label")
        head.append(sub)
        kit.add(head)
        page.add(kit)
        st = admin("status") or {}
        g = Adw.PreferencesGroup(title="This computer")
        model = f"{read('/sys/class/dmi/id/sys_vendor')} {read('/sys/class/dmi/id/product_name')}".replace("Micro-Star International Co., Ltd.", "MSI")
        cpu = re.search(r"model name\s*:\s*(.+)", read("/proc/cpuinfo"))
        gpus = [re.sub(r".*: ", "", l) for l in run("lspci").stdout.splitlines() if re.search(r"VGA|3D", l)]
        mem = int(re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo")).group(1)) / 2**20
        du = shutil.disk_usage("/")
        osr = dict(l.split("=", 1) for l in read("/etc/os-release").splitlines() if "=" in l)
        up = float(read("/proc/uptime", "0").split()[0])
        hv = json.loads(run("hyprctl", "version", "-j").stdout or "{}").get("tag", "")
        for t, v in (("Model", model), ("Processor", cpu.group(1) if cpu else "?"),
                     ("Graphics", " + ".join(g.replace("Corporation ", "") for g in gpus)),
                     ("Memory", f"{mem:.0f} GB"), ("Storage", f"{du.used / 2**30:.0f} GB used of {du.total / 2**30:.0f} GB"),
                     ("System", f"{osr.get('PRETTY_NAME', 'Linux').strip(chr(34))} · Linux {platform.release()}"),
                     ("Desktop", f"Enishi · Hyprland {hv}"),
                     ("Performance control", BACKEND_TEXT.get(st.get("backend", ""), "power-profiles-daemon")),
                     ("Uptime", f"{int(up // 3600)} h {int(up % 3600 // 60)} min")):
            r = Adw.ActionRow(title=t, subtitle=v)
            r.set_subtitle_selectable(True)
            g.add(r)
        page.add(g)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="dev.local.Settings")

    def do_activate(self):
        if self.props.active_window:
            self.props.active_window.present()
            return
        prov = Gtk.CssProvider()
        prov.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = Settings(self)
        win.present()
        if os.environ.get("SETTINGS_SCROLL"):  # testing aid: SETTINGS_SCROLL=0.0-1.0 scrolls the visible page
            GLib.timeout_add(1500, lambda: (scroll_to(win, float(os.environ["SETTINGS_SCROLL"])), False)[1])


def scroll_to(win, frac):
    def walk(w):
        while w:
            if isinstance(w, Gtk.ScrolledWindow) and w.get_mapped():
                a = w.get_vadjustment()
                if a.get_upper() - a.get_page_size() > 50:
                    a.set_value((a.get_upper() - a.get_page_size()) * frac)
            walk(w.get_first_child())
            w = w.get_next_sibling()
    walk(win.get_first_child())


if __name__ == "__main__":
    sys.exit(App().run(sys.argv[:1]))
