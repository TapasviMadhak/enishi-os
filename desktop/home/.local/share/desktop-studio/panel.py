#!/usr/bin/env python3
"""Drop-down panels for the bar: calendar, bluetooth, network, system, audio.

  panel <name>     toggle a panel (opening one closes any other)
Run through ~/.local/bin/panel (preloads gtk4-layer-shell).
"""
import calendar
import datetime as dt
import json
import os
os.environ.pop("LD_PRELOAD", None)  # layer-shell is already loaded; apps we launch must not inherit it (crashes Electron/GTK3 apps)
import re
import signal
import subprocess
import sys
import threading
import time

NAME = sys.argv[1] if len(sys.argv) > 1 else "calendar"
RUN = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "desktop-panels")
os.makedirs(RUN, exist_ok=True)
PIDF = os.path.join(RUN, "panel.pid")
HOME = os.path.expanduser("~")
import pwd  # noqa: E402
USER = pwd.getpwuid(os.getuid()).pw_name

# ---- toggle: close an open panel; if it was the same one, we're done
try:
    old_pid, old_name = open(PIDF).read().split()
    os.kill(int(old_pid), signal.SIGTERM)
    if old_name == NAME:
        os.remove(PIDF)
        sys.exit(0)
except (OSError, ValueError):
    pass
open(PIDF, "w").write(f"{os.getpid()} {NAME}")

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LS  # noqa: E402

# Fast /proc and /sys readers (replaces slow psutil import and double scans)
_PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
_CLK_TCK = os.sysconf("SC_CLK_TCK")
_NCPU = os.cpu_count() or 1


def _read_text(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def _proc_cpu_totals():
    line = _read_text("/proc/stat").split("\n", 1)[0]
    parts = line.split()
    if len(parts) < 5 or parts[0] != "cpu":
        return 0, 0
    vals = [int(x) for x in parts[1:9]]
    total = sum(vals)
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return total, idle


def _proc_meminfo():
    info = {}
    for line in _read_text("/proc/meminfo").splitlines():
        p = line.split()
        if len(p) >= 2:
            info[p[0].rstrip(":")] = int(p[1]) * 1024
    return info


def _cpu_freq_ghz():
    txt = _read_text("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq").strip()
    if txt:
        try:
            return int(txt) / 1e6
        except ValueError:
            pass
    for line in _read_text("/proc/cpuinfo").splitlines():
        if line.startswith("cpu MHz"):
            try:
                return float(line.split(":", 1)[1]) / 1000.0
            except ValueError:
                pass
    return 0.0


def _coretemp():
    base = "/sys/devices/platform/coretemp.0/hwmon"
    try:
        for h in os.listdir(base):
            v = _read_text(os.path.join(base, h, "temp1_input")).strip()
            if v:
                return int(v) / 1000.0
    except OSError:
        pass
    try:
        for h in sorted(os.listdir("/sys/class/hwmon")):
            d = os.path.join("/sys/class/hwmon", h)
            name = _read_text(os.path.join(d, "name")).strip()
            if name in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
                v = _read_text(os.path.join(d, "temp1_input")).strip()
                if v:
                    return int(v) / 1000.0
    except OSError:
        pass
    return None


def _battery_info():
    ps = "/sys/class/power_supply"
    try:
        for name in sorted(os.listdir(ps)):
            d = os.path.join(ps, name)
            if _read_text(f"{d}/type").strip() != "Battery":
                continue
            cap = _read_text(f"{d}/capacity").strip()
            if not cap:
                continue
            status = _read_text(f"{d}/status").strip()
            plugged = status in ("Charging", "Full", "Not charging")
            return float(cap), plugged
    except OSError:
        pass
    return None


def _uptime_sec():
    try:
        return float(_read_text("/proc/uptime").split()[0])
    except (ValueError, IndexError):
        return 0.0


def _scan_procs(my_uid, me_pid):
    """Single-pass /proc scan returning {pid: (name, cpu_ticks, rss_bytes)} for current user."""
    out = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return out
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == me_pid:
            continue
        pdir = f"/proc/{entry}"
        try:
            if os.stat(pdir).st_uid != my_uid:
                continue
            stat_txt = open(f"{pdir}/stat").read()
            rpar = stat_txt.rfind(")")
            if rpar < 0:
                continue
            name = stat_txt[stat_txt.find("(") + 1:rpar]
            if protected(name):
                continue
            fields = stat_txt[rpar + 2:].split()
            ticks = int(fields[11]) + int(fields[12])
            rss = int(fields[21]) * _PAGE_SIZE
            out[pid] = (name, ticks, rss)
        except (OSError, ValueError, IndexError):
            continue
    return out


def _get_power_profile():
    try:
        bus = _bt_bus()
        res = bus.call_sync("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
                            "org.freedesktop.DBus.Properties", "Get",
                            GLib.Variant("(ss)", ("net.hadess.PowerProfiles", "ActiveProfile")),
                            GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, 500, None)
        return res.unpack()[0]
    except Exception:  # noqa: BLE001
        return sh("powerprofilesctl", "get").strip()


def _set_power_profile(prof):
    try:
        bus = _bt_bus()
        bus.call_sync("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
                      "org.freedesktop.DBus.Properties", "Set",
                      GLib.Variant("(ssv)", ("net.hadess.PowerProfiles", "ActiveProfile", GLib.Variant("s", prof))),
                      None, Gio.DBusCallFlags.NONE, 1000, None)
    except Exception:  # noqa: BLE001
        sh("powerprofilesctl", "set", prof)


def _max_volume_setting():
    try:
        with open(os.path.join(HOME, ".config/desktop-studio/settings.json")) as f:
            v = int(json.load(f).get("sound", {}).get("max_volume", 150))
            return v if 50 <= v <= 200 else 150
    except Exception:  # noqa: BLE001
        return 150


def sh(*cmd, timeout=10):
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout).stdout
    except Exception:  # noqa: BLE001
        return ""


CACHE_DIR = os.path.join(HOME, ".cache/desktop-studio")


def cache_get(key):
    try:
        return json.load(open(os.path.join(CACHE_DIR, f"panel-{key}.json")))
    except Exception:  # noqa: BLE001
        return None


def cache_put(key, val):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        json.dump(val, open(os.path.join(CACHE_DIR, f"panel-{key}.json"), "w"))
    except OSError:
        pass


def bg(fn, done=None):
    def work():
        r = fn()
        if done:
            GLib.idle_add(done, r)
    threading.Thread(target=work, daemon=True).start()


def font_css(css):
    """Swap the default fonts in a CSS string for the ones picked in Appearance → Fonts."""
    try:
        f = json.load(open(os.path.join(HOME, ".cache/desktop-studio/fonts.json")))
    except (OSError, ValueError):
        return css
    return css.replace('"Inter"', f'"{f["ui"]}"').replace('"JetBrainsMono Nerd Font Propo"', f'"{f["bar"]}"') \
              .replace('"JetBrainsMono Nerd Font"', f'"{f["icon"]}"')


CSS = """
window.panel { background: transparent; }
.backdrop { background: transparent; }
.card {
  background: alpha(@surface, 0.96); color: @on_surface;
  border: 1px solid alpha(@outline_variant, 0.9); border-radius: 22px; padding: 18px;
  font-family: "Inter", sans-serif; font-size: 13px;
}
.title { font-size: 16px; font-weight: 700; }
.section { font-size: 10px; font-weight: 700; letter-spacing: 0.8px; color: @outline; margin-top: 4px; }
.dim { color: @on_surface_variant; }
.muted { color: @outline; }
.accent { color: @primary; }
.bigtime { font-size: 46px; font-weight: 800; color: @on_surface; font-family: "Inter", sans-serif; letter-spacing: -1px; }
.bigdate { font-size: 15px; font-weight: 600; color: @primary; }
.month { font-size: 15px; font-weight: 700; }
.dayname { font-size: 11px; font-weight: 700; color: @outline; }
.day { min-width: 38px; min-height: 34px; border-radius: 12px; font-weight: 600; }
.day.other { color: alpha(@outline, 0.55); }
.day.weekend { color: @tertiary; }
.day.today { background: @primary; color: @on_primary; font-weight: 800; }
.navbtn, .flat-btn { background: transparent; border: none; box-shadow: none; border-radius: 10px; min-height: 28px; padding: 2px 10px; color: @on_surface; }
.navbtn:hover, .flat-btn:hover { background: alpha(@primary, 0.15); }
.pillbtn { background: alpha(@primary, 0.16); color: @primary; border: none; box-shadow: none; border-radius: 99px; padding: 4px 14px; font-weight: 700; }
.pillbtn:hover { background: @primary; color: @on_primary; }
.pillbtn.danger { background: alpha(@error, 0.16); color: @error; }
.pillbtn.danger:hover { background: @error; color: @on_error; }
.row { background: alpha(@surface_container_high, 0.6); border-radius: 14px; padding: 6px 12px; }
.row:hover { background: alpha(@surface_container_highest, 0.9); }
.row.active { background: alpha(@primary, 0.14); }
.icon { color: @primary; font-family: "JetBrainsMono Nerd Font"; font-size: 18px; min-width: 26px; }
.stat { font-size: 12px; }
.statval { font-weight: 700; font-family: "JetBrainsMono Nerd Font"; }
levelbar trough { background: alpha(@surface_container_highest, 0.9); border-radius: 99px; min-height: 7px; border: none; }
levelbar block.filled { background: @primary; border-radius: 99px; }
levelbar block.empty { background: transparent; }
levelbar.hot block.filled { background: @error; }
.weather { background: alpha(@surface_container_high, 0.6); border-radius: 14px; padding: 10px 14px; }
.sep { background: alpha(@outline_variant, 0.6); min-height: 1px; margin: 4px 0; }
switch { background: @surface_container_highest; border-radius: 99px; }
switch:checked { background: @primary; }
switch slider { background: @on_surface; border-radius: 99px; }
entry { background: @surface_container_high; color: @on_surface; border-radius: 10px; border: 1px solid @outline_variant; padding: 4px 10px; }
scale trough { background: @surface_container_highest; border-radius: 99px; min-height: 6px; }
scale highlight { background: @primary; border-radius: 99px; }
scale slider { background: @primary; border-radius: 99px; min-width: 16px; min-height: 16px; box-shadow: none; }
.seg { background: alpha(@surface_container_high, 0.7); border-radius: 99px; padding: 3px; }
.seg button { background: transparent; border: none; box-shadow: none; border-radius: 99px; padding: 4px 12px; color: @on_surface_variant; }
.seg button.on { background: @primary; color: @on_primary; }
scrolledwindow, viewport { background: transparent; }
.art { border-radius: 16px; background: alpha(@surface_container_high, 0.8); }
.songtitle { font-size: 16px; font-weight: 800; }
.mediabtn { font-family: "JetBrainsMono Nerd Font Propo"; font-size: 18px; min-width: 40px; min-height: 40px; border-radius: 99px; color: @on_surface_variant; }
.mediabtn.on { color: @primary; background: alpha(@primary, 0.15); }
.playbtn { font-family: "JetBrainsMono Nerd Font Propo"; font-size: 22px; min-width: 52px; min-height: 52px; padding: 0; border-radius: 99px;
           background: @primary; color: @on_primary; border: none; box-shadow: none; }
.playbtn:hover { background: alpha(@primary, 0.85); }
"""


def lbl(text, *classes, xalign=0, **kw):
    w = Gtk.Label(label=text, xalign=xalign, **kw)
    for cl in classes:
        w.add_css_class(cl)
    return w


def btn(text, cb, *classes):
    b = Gtk.Button(label=text)
    for cl in classes:
        b.add_css_class(cl)
    b.connect("clicked", lambda *_: cb())
    return b


def vbox(spacing=8, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kw)


def hbox(spacing=8, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing, **kw)


def clear(box):
    while (ch := box.get_first_child()):
        box.remove(ch)


# =========================================================================== calendar
class CalendarPanel:
    width = 380

    def __init__(self):
        today = dt.date.today()
        self.y, self.m = today.year, today.month
        root = vbox(12)
        self.time = lbl("", "bigtime")
        self.date = lbl("", "bigdate")
        self.sub = lbl("", "dim")
        root.append(self.time)
        root.append(self.date)
        root.append(self.sub)
        root.append(Gtk.Separator(css_classes=["sep"]))
        nav = hbox(4)
        self.mlabel = lbl("", "month", hexpand=True)
        nav.append(self.mlabel)
        nav.append(btn("Today", self.go_today, "pillbtn"))
        nav.append(btn("‹", lambda: self.shift(-1), "navbtn"))
        nav.append(btn("›", lambda: self.shift(1), "navbtn"))
        root.append(nav)
        self.grid = Gtk.Grid(column_spacing=4, row_spacing=4, column_homogeneous=True)
        root.append(self.grid)
        sc = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        sc.connect("scroll", lambda c, dx, dy: (self.shift(1 if dy > 0 else -1), True)[1])
        self.grid.add_controller(sc)
        self.weather = vbox(4)
        self.weather.add_css_class("weather")
        root.append(self.weather)
        self.widget = root
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)
        self.draw()
        self.fill_weather()

    def tick(self):
        now = dt.datetime.now()
        self.time.set_text(now.strftime("%H:%M"))
        self.date.set_text(now.strftime("%A, %-d %B %Y"))
        self.sub.set_text(f"Week {now.isocalendar()[1]}  ·  Day {now.timetuple().tm_yday} of {365 + calendar.isleap(now.year)}")
        return True

    def shift(self, d):
        self.m += d
        if self.m < 1:
            self.m, self.y = 12, self.y - 1
        elif self.m > 12:
            self.m, self.y = 1, self.y + 1
        self.draw()

    def go_today(self):
        t = dt.date.today()
        self.y, self.m = t.year, t.month
        self.draw()

    def draw(self):
        clear(self.grid)
        self.mlabel.set_text(dt.date(self.y, self.m, 1).strftime("%B %Y"))
        for i, d in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
            self.grid.attach(lbl(d, "dayname", xalign=0.5), i, 0, 1, 1)
        today = dt.date.today()
        cal = calendar.Calendar(0)
        weeks = cal.monthdatescalendar(self.y, self.m)
        while len(weeks) < 6:
            last = weeks[-1][-1]
            weeks.append([last + dt.timedelta(days=i + 1) for i in range(7)])
        for r, week in enumerate(weeks):
            for col, day in enumerate(week):
                w = lbl(str(day.day), "day", xalign=0.5)
                if day.month != self.m:
                    w.add_css_class("other")
                elif col >= 5:
                    w.add_css_class("weekend")
                if day == today:
                    w.add_css_class("today")
                self.grid.attach(w, col, r + 1, 1, 1)

    def fill_weather(self):
        try:
            d = json.load(open(os.path.join(HOME, ".cache/desktop-studio/weather.json")))
            cur = d["current_condition"][0]
            city = d["nearest_area"][0]["areaName"][0]["value"]
            self.weather.append(lbl(f"{city}  ·  {cur['temp_C']}°C  {cur['weatherDesc'][0]['value']}", "accent"))
            for day in d["weather"][:3]:
                name = dt.datetime.strptime(day["date"], "%Y-%m-%d").strftime("%A")
                desc = day["hourly"][4]["weatherDesc"][0]["value"]
                row = hbox()
                row.append(lbl(name, hexpand=True))
                row.append(lbl(desc, "dim"))
                row.append(lbl(f"{day['mintempC']}° / {day['maxtempC']}°", "statval"))
                self.weather.append(row)
        except Exception:  # noqa: BLE001
            self.weather.set_visible(False)


# =========================================================================== bluetooth
BT_ICONS = {"audio-headset": 0xF02CB, "audio-headphones": 0xF02CB, "audio-speakers": 0xF04C3,
            "audio-card": 0xF04C3, "input-mouse": 0xF037D, "input-keyboard": 0xF030C,
            "input-gaming": 0xF0EB5, "phone": 0xF011C, "computer": 0xF0379,
            "multimedia-player": 0xF0387, "video-display": 0xF0379, "watch": 0xF0563}
MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")

# Bluetooth SIG Company Identifiers (ManufacturerData keys)
BT_COMPANIES = {
    2: "Intel", 6: "Microsoft", 10: "Qualcomm", 15: "Broadcom", 29: "Qualcomm",
    76: "Apple", 87: "JBL / Harman", 117: "Samsung", 130: "Sennheiser",
    135: "Garmin", 158: "Bose", 199: "Logitech", 224: "Google", 301: "Sony",
    343: "Anker / Soundcore", 379: "Jabra", 637: "Huawei", 741: "Espressif",
    911: "Xiaomi", 1332: "Razer", 1766: "boAt", 1858: "OnePlus / OPPO",
    2340: "Noise", 2761: "Nothing",
}

BT_UUID_VENDORS = {
    "fe2c": "Fast Pair Audio", "fd69": "Samsung", "fd5a": "Samsung",
    "fe95": "Xiaomi", "fd6f": "Exposure Notification", "feed": "Tile",
}
BT_AUDIO_UUIDS = {"110b", "110a", "110c", "110e", "111e", "111f", "1108", "110d", "1203", "184e", "1853", "fe2c"}
BT_HID_UUIDS = {"1124", "1812"}

AGENT_PATH = "/org/enishi/bt_agent"
AGENT_XML = """
<node>
  <interface name="org.bluez.Agent1">
    <method name="Release"/>
    <method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
    <method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
    <method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
    <method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
    <method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
    <method name="RequestAuthorization"><arg type="o" direction="in"/></method>
    <method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
    <method name="Cancel"/>
  </interface>
</node>
"""


def _bt_is_mac(text, mac=""):
    t = (text or "").strip()
    if not t:
        return True
    if mac and t.replace("-", ":").upper() == mac.replace("-", ":").upper():
        return True
    return bool(MAC_RE.match(t))


def _bt_display_name(name, alias, mac):
    """Return a real human-readable device name, or '' if BlueZ only knows the MAC address."""
    for candidate in (alias, name):
        c = (candidate or "").strip()
        if c and not _bt_is_mac(c, mac):
            return c
    return ""


def _bt_infer_hint(d):
    """Infer device kind, icon and vendor when a device hasn't broadcast its Name string yet."""
    icon = str(d.get("Icon") or "")
    cls = d.get("Class")
    app = d.get("Appearance")
    uuids = {str(u).lower()[4:8] for u in (d.get("UUIDs") or []) if len(str(u)) >= 8}
    mfg = d.get("ManufacturerData") or {}

    vendor = ""
    is_beacon = False
    for cid, payload in mfg.items():
        cid_int = int(cid)
        vendor = BT_COMPANIES.get(cid_int, vendor)
        # Apple Continuity (0x004C): 0x07 = AirPods/Beats proximity pairing; 0x10/0x09/0x0c/0x12 = background Continuity/FindMy
        if cid_int == 76 and payload:
            first = int(payload[0])
            if first == 0x07:
                return "AirPods / Beats", "audio-headphones", False
            if first in (0x10, 0x12, 0x09, 0x0C, 0x05):
                is_beacon = True

    if not vendor:
        for u in uuids:
            if u in BT_UUID_VENDORS:
                vendor = BT_UUID_VENDORS[u]
                if u in ("fd69", "fd5a", "fd6f"):
                    is_beacon = True
                break

    kind = ""
    if icon in ("audio-headphones", "audio-headset"):
        kind = "Headphones"
    elif icon in ("audio-speakers", "audio-card"):
        kind = "Speaker / Audio"
    elif icon == "input-mouse":
        kind = "Mouse"
    elif icon == "input-keyboard":
        kind = "Keyboard"
    elif icon == "input-gaming":
        kind = "Controller"
    elif icon == "phone":
        kind = "Phone"
    elif icon == "computer":
        kind = "Computer"
    elif icon == "watch":
        kind = "Watch"

    if not kind and cls is not None:
        major = (int(cls) >> 8) & 0x1F
        minor = (int(cls) >> 2) & 0x3F
        if major == 4:
            kind, icon = ("Headphones", "audio-headphones") if minor in (1, 2, 6) else ("Audio Device", icon or "audio-card")
        elif major == 5:
            if minor & 0x20 and minor & 0x10:
                kind, icon = "Keyboard / Mouse", icon or "input-keyboard"
            elif minor & 0x20:
                kind, icon = "Mouse", icon or "input-mouse"
            elif minor & 0x10:
                kind, icon = "Keyboard", icon or "input-keyboard"
            else:
                kind, icon = "Controller", icon or "input-gaming"
        elif major == 2:
            kind, icon = "Phone", icon or "phone"
        elif major == 1:
            kind, icon = "Computer", icon or "computer"
        elif major == 7:
            kind, icon = "Watch", icon or "watch"

    if not kind and app is not None:
        cat = (int(app) >> 6) & 0x3FF
        if cat == 15:
            sub = int(app) & 0x3F
            if sub == 2:
                kind, icon = "Mouse", icon or "input-mouse"
            elif sub == 1:
                kind, icon = "Keyboard", icon or "input-keyboard"
            elif sub in (3, 4):
                kind, icon = "Controller", icon or "input-gaming"
            else:
                kind, icon = "Input Device", icon or "input-keyboard"
        elif cat in (33, 34):
            kind, icon = "Audio Device", icon or "audio-headphones"
        elif cat == 3:
            kind, icon = "Watch", icon or "watch"
        elif cat == 1:
            kind, icon = "Phone", icon or "phone"

    if not kind:
        if uuids & BT_AUDIO_UUIDS:
            kind, icon = "Audio Device", icon or "audio-headphones"
            is_beacon = False
        elif uuids & BT_HID_UUIDS:
            kind, icon = "Input Device", icon or "input-mouse"
            is_beacon = False

    if vendor and kind:
        label = kind if vendor.lower() in kind.lower() else f"{vendor} {kind}"
    elif kind:
        label = kind
    elif vendor:
        label = f"{vendor} Device"
    else:
        label = ""

    # Random-MAC BLE packets with no name, no class, no audio/HID service are background phone/tracker beacons
    addr_type = str(d.get("AddressType") or "public")
    if addr_type == "random" and not kind and cls is None and app is None and not (uuids & (BT_AUDIO_UUIDS | BT_HID_UUIDS)):
        is_beacon = True

    return label, icon, is_beacon


_BUS_SINGLETON = None


def _bt_bus():
    global _BUS_SINGLETON
    if _BUS_SINGLETON is None:
        _BUS_SINGLETON = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    return _BUS_SINGLETON


def _bt_register_agent():
    """Register an in-process BlueZ pairing agent so SSP passkey confirmation & audio authorization succeed."""
    try:
        bus = _bt_bus()
        node = Gio.DBusNodeInfo.new_for_xml(AGENT_XML)

        def on_call(_conn, _sender, _path, _iface, method, _params, inv):
            if method == "RequestPinCode":
                inv.return_value(GLib.Variant("(s)", ("0000",)))
            elif method == "RequestPasskey":
                inv.return_value(GLib.Variant("(u)", (0,)))
            else:
                inv.return_value(None)

        reg_id = bus.register_object(AGENT_PATH, node.interfaces[0], on_call, None, None)
        bus.call_sync("org.bluez", "/org/bluez", "org.bluez.AgentManager1", "RegisterAgent",
                      GLib.Variant("(os)", (AGENT_PATH, "NoInputNoOutput")), None,
                      Gio.DBusCallFlags.NONE, 2000, None)
        bus.call_sync("org.bluez", "/org/bluez", "org.bluez.AgentManager1", "RequestDefaultAgent",
                      GLib.Variant("(o)", (AGENT_PATH,)), None, Gio.DBusCallFlags.NONE, 2000, None)
        return reg_id
    except Exception:  # noqa: BLE001
        return 0


def _bt_unregister_agent(reg_id):
    if not reg_id:
        return
    try:
        bus = _bt_bus()
        bus.call_sync("org.bluez", "/org/bluez", "org.bluez.AgentManager1", "UnregisterAgent",
                      GLib.Variant("(o)", (AGENT_PATH,)), None, Gio.DBusCallFlags.NONE, 1000, None)
    except Exception:  # noqa: BLE001
        pass
    try:
        _bt_bus().unregister_object(reg_id)
    except Exception:  # noqa: BLE001
        pass


def _bt_gather(known_names=None):
    """Read adapter + all devices directly from BlueZ D-Bus (fast, exposes real Name vs Alias)."""
    known_names = known_names or {}
    try:
        bus = _bt_bus()
        res = bus.call_sync("org.bluez", "/", "org.freedesktop.DBus.ObjectManager",
                            "GetManagedObjects", None, GLib.VariantType("(a{oa{sa{sv}}})"),
                            Gio.DBusCallFlags.NONE, 2500, None)
        objs = res.unpack()[0]
        adapter_path, powered, discovering = None, False, False
        devs = []
        for path, ifaces in objs.items():
            if "org.bluez.Adapter1" in ifaces and adapter_path is None:
                a = ifaces["org.bluez.Adapter1"]
                adapter_path = path
                powered = bool(a.get("Powered", False))
                discovering = bool(a.get("Discovering", False))
            if "org.bluez.Device1" in ifaces:
                d = ifaces["org.bluez.Device1"]
                mac = str(d.get("Address") or "")
                if not mac:
                    continue
                display = _bt_display_name(d.get("Name"), d.get("Alias"), mac) or known_names.get(mac, "")
                hint, hint_icon, is_beacon = _bt_infer_hint(d)
                paired = bool(d.get("Paired", False))
                connected = bool(d.get("Connected", False))
                bat_iface = ifaces.get("org.bluez.Battery1") or {}
                bat = bat_iface.get("Percentage")
                rssi = d.get("RSSI")
                devs.append({
                    "mac": mac,
                    "path": path,
                    "name": display or hint or f"Device ({mac[-5:]})",
                    "real_name": display,
                    "named": bool(display),
                    "pairable_candidate": bool(display) or paired or connected or not is_beacon,
                    "paired": paired,
                    "connected": connected,
                    "icon": str(d.get("Icon") or hint_icon or ""),
                    "battery": str(int(bat)) if bat is not None else None,
                    "rssi": int(rssi) if rssi is not None else -999,
                })
        devs.sort(key=lambda d: (not d["connected"], not d["paired"], not d["named"],
                                 not d["pairable_candidate"],
                                 -d["rssi"] if not d["paired"] else 0, d["name"].lower()))
        return powered, discovering, adapter_path or "/org/bluez/hci0", devs
    except Exception:  # noqa: BLE001
        pass

    # Fallback to bluetoothctl if D-Bus is unavailable
    show = sh("bluetoothctl", "show")
    powered = "Powered: yes" in show
    discovering = "Discovering: yes" in show
    devs = []
    for line in sh("bluetoothctl", "devices").splitlines():
        p = line.split(" ", 2)
        if len(p) < 3 or p[0] != "Device":
            continue
        mac, fallback = p[1], p[2]
        info = sh("bluetoothctl", "info", mac)
        g = lambda k: (re.search(rf"^\s*{k}: (.*)$", info, re.M) or [None, ""])[1]  # noqa: E731
        display = _bt_display_name(g("Name") or fallback, g("Alias"), mac) or known_names.get(mac, "")
        bat = re.search(r"Battery Percentage: .*\((\d+)\)", info)
        rssi_m = re.search(r"^\s*RSSI:.*?\((-?\d+)\)|^\s*RSSI:\s*(-?\d+)", info, re.M)
        rssi = int(rssi_m.group(1) or rssi_m.group(2)) if rssi_m else -999
        paired = g("Paired") == "yes"
        connected = g("Connected") == "yes"
        devs.append({
            "mac": mac, "path": None, "name": display or f"Device ({mac[-5:]})",
            "real_name": display, "named": bool(display),
            "pairable_candidate": bool(display) or paired or connected,
            "paired": paired, "connected": connected,
            "icon": g("Icon"), "battery": bat.group(1) if bat else None, "rssi": rssi,
        })
    devs.sort(key=lambda d: (not d["connected"], not d["paired"], not d["named"],
                             -d["rssi"] if not d["paired"] else 0, d["name"].lower()))
    return powered, discovering, "/org/bluez/hci0", devs


class BluetoothPanel:
    width = 390

    def __init__(self):
        root = vbox(10)
        head = hbox()
        head.append(lbl(chr(0xF00AF), "icon"))
        head.append(lbl("Bluetooth", "title", hexpand=True))
        self.sw = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.sw.connect("state-set", self.on_power)
        head.append(self.sw)
        root.append(head)
        self.status = lbl("", "dim")
        root.append(self.status)
        sc = Gtk.ScrolledWindow(min_content_height=120, max_content_height=400, propagate_natural_height=True,
                                hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list = vbox(6)
        sc.set_child(self.list)
        root.append(sc)
        foot = hbox()
        self.scan_btn = btn("Scan for devices", self.toggle_scan, "pillbtn")
        foot.append(self.scan_btn)
        foot.append(Gtk.Box(hexpand=True))
        foot.append(btn("Settings…", lambda: (subprocess.Popen(["uwsm", "app", "--", "blueman-manager"]), app_quit()), "flat-btn"))
        root.append(foot)
        self.widget = root
        self.scanning = False
        self.show_nearby = False
        self.show_unnamed = False
        self.auto_scanned = False
        self.adapter_path = "/org/bluez/hci0"
        self.scan_timer = 0
        self.phase_timers = []
        self.seen_devices = {}
        self.known_names = {}
        self.last_data = None
        self.agent_reg = 0
        ON_CLOSE.append(self._cleanup)

        cached = cache_get("bluetooth")
        if cached and isinstance(cached, list) and len(cached) >= 2:
            for cd in cached[1]:
                if isinstance(cd, dict) and cd.get("mac") and not _bt_is_mac(cd.get("name"), cd.get("mac")):
                    self.known_names[cd["mac"]] = cd["name"]
            self.show((cached[0], False, self.adapter_path, cached[1]), live=False)
        else:
            self.status.set_text("Loading devices…")
        bg(_bt_register_agent, lambda rid: setattr(self, "agent_reg", rid))
        self.refresh()
        GLib.timeout_add(1500, self._tick)

    def _cleanup(self):
        self.stop_scan_sync()
        _bt_unregister_agent(self.agent_reg)
        self.agent_reg = 0

    def _tick(self):
        self.refresh()
        return True

    def _clear_phase_timers(self):
        for tid in self.phase_timers:
            GLib.source_remove(tid)
        self.phase_timers.clear()

    def _set_filter(self, transport="auto"):
        path = self.adapter_path or "/org/bluez/hci0"
        filt = GLib.Variant("(a{sv})", ({"Transport": GLib.Variant("s", transport)} if transport else {},))
        try:
            _bt_bus().call_sync("org.bluez", path, "org.bluez.Adapter1", "SetDiscoveryFilter",
                                filt, None, Gio.DBusCallFlags.NONE, 2000, None)
        except Exception:  # noqa: BLE001
            pass

    def on_power(self, sw, state):
        if not state:
            self.stop_scan()
        bg(lambda: sh("bluetoothctl", "power", "on" if state else "off"), lambda _: self.refresh())
        return False

    def toggle_scan(self):
        if self.scanning:
            self.stop_scan()
            return
        self.scanning = True
        self.show_nearby = True
        self.scan_btn.set_label("Stop scanning")
        self.status.set_text("Scanning for nearby devices…")

        def start():
            path = self.adapter_path or "/org/bluez/hci0"
            try:
                self._set_filter("auto")
                _bt_bus().call_sync("org.bluez", path, "org.bluez.Adapter1",
                                    "StartDiscovery", None, None, Gio.DBusCallFlags.NONE, 2500, None)
                return True
            except Exception:  # noqa: BLE001
                pass
            sh("bluetoothctl", "--timeout", "25", "scan", "on", timeout=27)
            return False

        bg(start, lambda _: self.refresh())
        self._clear_phase_timers()
        # Run a dedicated Classic BR/EDR pass mid-scan so headphones/speakers complete Remote Name Request
        self.phase_timers.append(GLib.timeout_add_seconds(
            6, lambda: (self.scanning and bg(lambda: self._set_filter("bredr")), False)[1]))
        self.phase_timers.append(GLib.timeout_add_seconds(
            13, lambda: (self.scanning and bg(lambda: self._set_filter("auto")), False)[1]))
        if self.scan_timer:
            GLib.source_remove(self.scan_timer)
        self.scan_timer = GLib.timeout_add_seconds(25, lambda: (self.stop_scan(), False)[1])

    def stop_scan_sync(self):
        self._clear_phase_timers()
        if not self.scanning or not self.adapter_path:
            return
        try:
            _bt_bus().call_sync("org.bluez", self.adapter_path, "org.bluez.Adapter1",
                                "StopDiscovery", None, None, Gio.DBusCallFlags.NONE, 1000, None)
            self._set_filter("")
        except Exception:  # noqa: BLE001
            pass

    def stop_scan(self):
        self._clear_phase_timers()
        if self.scan_timer:
            GLib.source_remove(self.scan_timer)
            self.scan_timer = 0
        was = self.scanning
        self.scanning = False
        self.scan_btn.set_label("Scan for devices")
        if was and self.adapter_path:
            path = self.adapter_path

            def stop():
                try:
                    _bt_bus().call_sync("org.bluez", path, "org.bluez.Adapter1",
                                        "StopDiscovery", None, None, Gio.DBusCallFlags.NONE, 2000, None)
                    self._set_filter("")
                except Exception:  # noqa: BLE001
                    pass
            bg(stop, lambda _: self.refresh())
        elif self.last_data:
            self.show(self.last_data)

    def refresh(self):
        known = dict(self.known_names)

        def gather():
            powered, discovering, adapter_path, devs = _bt_gather(known)
            cache_put("bluetooth", [powered, [d for d in devs if d["paired"] or d["connected"]]])
            return powered, discovering, adapter_path, devs
        bg(gather, self.show)

    def _add_device_row(self, d):
        row = hbox(10)
        row.add_css_class("row")
        if d["connected"]:
            row.add_css_class("active")
        row.append(lbl(chr(BT_ICONS.get(d["icon"], 0xF00AF)), "icon"))
        txt = vbox(0, hexpand=True)
        txt.append(lbl(d["name"], ellipsize=3, max_width_chars=24))
        sub = "Connected" if d["connected"] else ("Paired" if d["paired"] else "Available")
        if not d.get("named", not _bt_is_mac(d["name"], d["mac"])):
            sub += f" · {d['mac']}"
        if d.get("battery"):
            sub += f" · {d['battery']}%"
        txt.append(lbl(sub, "dim"))
        row.append(txt)
        mac = d["mac"]
        if d["connected"]:
            row.append(btn("Disconnect", lambda m=mac: self.act("disconnect", m), "pillbtn"))
        elif d["paired"]:
            row.append(btn("Connect", lambda m=mac: self.act("connect", m), "pillbtn"))
            row.append(btn(chr(0xF01B4), lambda m=mac: self.act("remove", m), "flat-btn"))
        else:
            row.append(btn("Pair", lambda m=mac: self.pair(m), "pillbtn"))
        self.list.append(row)

    def show(self, res, live=True):
        powered, discovering, adapter_path, devs = res
        if adapter_path:
            self.adapter_path = adapter_path
        if discovering:
            self.show_nearby = True

        # Remember resolved names & discovered devices across scan passes so BlueZ's TemporaryTimeout doesn't wipe them
        live_macs = set()
        for d in devs:
            mac = d["mac"]
            live_macs.add(mac)
            if d.get("real_name"):
                self.known_names[mac] = d["real_name"]
            elif mac in self.known_names:
                d["real_name"] = self.known_names[mac]
                d["name"] = self.known_names[mac]
                d["named"] = True
                d["pairable_candidate"] = True
            self.seen_devices[mac] = d
        if live:
            for mac, prev in list(self.seen_devices.items()):
                if mac not in live_macs and not prev.get("paired") and not prev.get("connected"):
                    devs.append(prev)
            devs.sort(key=lambda d: (not d["connected"], not d["paired"], not d.get("named", False),
                                     not d.get("pairable_candidate", False),
                                     -d.get("rssi", -999) if not d["paired"] else 0, d["name"].lower()))
        self.last_data = (powered, discovering, self.adapter_path, devs)

        self.sw.handler_block_by_func(self.on_power)
        self.sw.set_active(powered)
        self.sw.handler_unblock_by_func(self.on_power)
        self.scan_btn.set_sensitive(powered)
        clear(self.list)
        if not powered:
            self.status.set_text("Bluetooth is off")
            return

        mine = [d for d in devs if d["connected"] or d["paired"]]
        # Auto-start scanning once when opening the panel if nothing is connected yet
        if live and powered and not self.auto_scanned and not any(d["connected"] for d in mine) and not discovering:
            self.auto_scanned = True
            GLib.idle_add(lambda: (self.toggle_scan(), False)[1])

        nearby_main = [d for d in devs if not d["connected"] and not d["paired"]
                       and d.get("pairable_candidate", d.get("named", False))]
        nearby_beacons = [d for d in devs if not d["connected"] and not d["paired"]
                          and not d.get("pairable_candidate", d.get("named", False))]

        n = sum(d["connected"] for d in mine)
        if self.scanning or discovering:
            self.status.set_text(f"{n} connected · scanning…" if n else "Scanning for nearby devices…")
        else:
            self.status.set_text(f"{n} connected" if n else "No device connected")

        if mine:
            self.list.append(lbl("MY DEVICES", "section"))
            for d in mine:
                self._add_device_row(d)

        show_avail = self.show_nearby or self.scanning or discovering or bool(nearby_main)
        if show_avail and (nearby_main or self.scanning or discovering or (self.show_unnamed and nearby_beacons)):
            self.list.append(lbl("NEARBY DEVICES", "section"))
            for d in nearby_main:
                self._add_device_row(d)
            if not nearby_main and not (self.show_unnamed and nearby_beacons):
                self.list.append(lbl(
                    "Searching for devices in pairing mode…" if (self.scanning or discovering)
                    else "No pairable devices found nearby.\nPut your device in pairing mode and click Scan.", "dim"))
            if nearby_beacons:
                if self.show_unnamed:
                    for d in nearby_beacons:
                        self._add_device_row(d)
                label = (f"Hide {len(nearby_beacons)} background beacons" if self.show_unnamed
                         else f"Show {len(nearby_beacons)} background beacons")
                toggle = btn(label, self.toggle_unnamed, "flat-btn")
                toggle.set_halign(Gtk.Align.START)
                self.list.append(toggle)
        elif not mine:
            self.list.append(lbl("No paired devices yet.\nPut your device in pairing mode and click Scan.", "dim"))

    def toggle_unnamed(self):
        self.show_unnamed = not self.show_unnamed
        if self.last_data:
            self.show(self.last_data, live=False)

    def act(self, what, mac):
        if what == "remove":
            self.seen_devices.pop(mac, None)
            self.known_names.pop(mac, None)
        self.status.set_text(f"{what.capitalize()}ing…")
        bg(lambda: sh("bluetoothctl", what, mac, timeout=20), lambda _: self.refresh())

    def pair(self, mac):
        self.stop_scan()
        self.status.set_text("Pairing & connecting…")
        dev = self.seen_devices.get(mac) or {}
        path = dev.get("path")

        def do_pair():
            if path:
                try:
                    bus = _bt_bus()
                    try:
                        bus.call_sync("org.bluez", path, "org.bluez.Device1", "Pair", None, None,
                                      Gio.DBusCallFlags.NONE, 25000, None)
                    except Exception as e:  # noqa: BLE001
                        if "AlreadyExists" not in str(e):
                            raise
                    bus.call_sync("org.bluez", path, "org.freedesktop.DBus.Properties", "Set",
                                  GLib.Variant("(ssv)", ("org.bluez.Device1", "Trusted", GLib.Variant("b", True))),
                                  None, Gio.DBusCallFlags.NONE, 3000, None)
                    bus.call_sync("org.bluez", path, "org.bluez.Device1", "Connect", None, None,
                                  Gio.DBusCallFlags.NONE, 20000, None)
                    return
                except Exception:  # noqa: BLE001
                    pass
            sh("bluetoothctl", "--agent", "NoInputNoOutput", "pair", mac, timeout=25)
            sh("bluetoothctl", "trust", mac)
            sh("bluetoothctl", "connect", mac, timeout=20)

        bg(do_pair, lambda _: self.refresh())


# =========================================================================== network
def nm_split(line):
    return [p.replace("\\:", ":") for p in re.split(r"(?<!\\):", line)]


class NetworkPanel:
    width = 380

    def __init__(self):
        root = vbox(10)
        head = hbox()
        head.append(lbl(chr(0xF05A9), "icon"))
        head.append(lbl("Wi-Fi", "title", hexpand=True))
        self.sw = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.sw.connect("state-set", self.on_power)
        head.append(self.sw)
        root.append(head)
        self.status = lbl("", "dim")
        root.append(self.status)
        sc = Gtk.ScrolledWindow(min_content_height=120, max_content_height=400, propagate_natural_height=True,
                                hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.list = vbox(6)
        sc.set_child(self.list)
        root.append(sc)
        foot = hbox()
        foot.append(btn("Rescan", lambda: self.refresh(rescan=True), "pillbtn"))
        foot.append(Gtk.Box(hexpand=True))
        foot.append(btn("Settings…", lambda: (subprocess.Popen(["uwsm", "app", "--", "nm-connection-editor"]), app_quit()), "flat-btn"))
        root.append(foot)
        self.widget = root
        self.expanded = None
        self.pw_text = ""
        self.last = None
        cached = cache_get("network")
        if cached:
            self.show(cached)
            self.status.set_text(self.status.get_text() + "  ·  updating…")
        else:
            self.status.set_text("Looking for networks…")
            self.list.append(Gtk.Spinner(spinning=True, height_request=40))
        self.refresh(fast=True)
        if os.environ.get("PANEL_WIFI_ASK"):  # test hook: open the password box for this SSID
            GLib.timeout_add(300, lambda: (self.ask_pw(os.environ["PANEL_WIFI_ASK"]), False)[1])

    def on_power(self, sw, state):
        bg(lambda: sh("nmcli", "radio", "wifi", "on" if state else "off"), lambda _: GLib.timeout_add(1500, self.refresh))
        return False

    def refresh(self, rescan=False, fast=False):
        if rescan:
            self.status.set_text("Scanning…")

        def gather():
            on = sh("nmcli", "radio", "wifi").strip() == "enabled"
            known = set(sh("nmcli", "-t", "-f", "NAME", "connection", "show").splitlines())
            nets, seen = [], set()
            out = sh("nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list",
                     "--rescan", "yes" if rescan else ("no" if fast else "auto"), timeout=20)
            for line in out.splitlines():
                p = nm_split(line)
                if len(p) < 4 or not p[1] or p[1] in seen:
                    continue
                seen.add(p[1])
                nets.append({"active": p[0] == "*", "ssid": p[1], "signal": int(p[2] or 0),
                             "secure": p[3] not in ("", "--"), "known": p[1] in known})
            nets.sort(key=lambda n: (not n["active"], -n["signal"]))
            cache_put("network", [on, nets])
            return on, nets

        def done(res):
            self.show(res)
            if fast:  # quick list shown; now refresh with a background scan
                self.refresh()
        bg(gather, done)
        return False

    def show(self, res):
        self.last = res
        on, nets = res
        self.sw.handler_block_by_func(self.on_power)
        self.sw.set_active(on)
        self.sw.handler_unblock_by_func(self.on_power)
        clear(self.list)
        if not on:
            self.status.set_text("Wi-Fi is off")
            return
        act = [n for n in nets if n["active"]]
        self.status.set_text(f"Connected to {act[0]['ssid']}" if act else "Not connected")
        bars = [0xF092F, 0xF091F, 0xF0922, 0xF0925, 0xF0928]
        for n in nets[:14]:
            outer = vbox(6)
            outer.add_css_class("row")
            if n["active"]:
                outer.add_css_class("active")
            row = hbox(10)
            row.append(lbl(chr(bars[min(4, n["signal"] // 20)]), "icon"))
            txt = vbox(0, hexpand=True)
            txt.append(lbl(n["ssid"], ellipsize=3, max_width_chars=22))
            txt.append(lbl(("Connected · " if n["active"] else ("Saved · " if n["known"] else ""))
                           + ("Secured" if n["secure"] else "Open") + f" · {n['signal']}%", "dim"))
            row.append(txt)
            ssid = n["ssid"]
            if n["active"]:
                row.append(btn("Disconnect", lambda s=ssid: self.run(["nmcli", "connection", "down", "id", s]), "pillbtn"))
            elif n["known"] or not n["secure"]:
                cmd = ["nmcli", "connection", "up", "id", ssid] if n["known"] else ["nmcli", "device", "wifi", "connect", ssid]
                row.append(btn("Connect", lambda c=cmd: self.run(c), "pillbtn"))
            else:
                row.append(btn("Connect", lambda s=ssid: self.ask_pw(s), "pillbtn"))
            outer.append(row)
            if self.expanded == ssid:
                pw = Gtk.PasswordEntry(show_peek_icon=True, hexpand=True, placeholder_text="Password")
                pw.set_text(self.pw_text)
                pw.connect("changed", lambda e: setattr(self, "pw_text", e.get_text()))
                prow = hbox()
                prow.append(pw)
                go = lambda *_, s=ssid, e=pw: self.run(["nmcli", "device", "wifi", "connect", s, "password", e.get_text()])  # noqa: E731
                pw.connect("activate", go)
                prow.append(btn("Join", go, "pillbtn"))
                outer.append(prow)
                def focus(e=pw):  # must return False, or idle_add re-runs it forever (re-selecting the text)
                    e.grab_focus()
                    e.set_position(-1)
                    return False
                GLib.idle_add(focus)
            self.list.append(outer)

    def ask_pw(self, ssid):
        self.expanded = ssid
        self.pw_text = ""
        if self.last:
            self.show(self.last)  # just open the password box; no rescan
        else:
            self.refresh()

    def run(self, cmd):
        self.status.set_text("Working…")
        self.expanded = None
        self.pw_text = ""

        def done(out):
            GLib.timeout_add(800, self.refresh)
        bg(lambda: subprocess.run(cmd, capture_output=True, text=True, timeout=40), done)


# =========================================================================== system / tasks
class Spark(Gtk.DrawingArea):
    def __init__(self):
        super().__init__(content_height=46, hexpand=True)
        self.vals = [0.0] * 40
        self.set_draw_func(self.draw)

    def push(self, v):
        self.vals = self.vals[1:] + [v]
        self.queue_draw()

    def draw(self, area, cr, w, h):
        rgba = self.get_color()
        n = len(self.vals)
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, 0.18)
        cr.move_to(0, h)
        for i, v in enumerate(self.vals):
            cr.line_to(i * w / (n - 1), h - v / 100 * (h - 2))
        cr.line_to(w, h)
        cr.close_path()
        cr.fill()
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, 1)
        cr.set_line_width(2)
        for i, v in enumerate(self.vals):
            (cr.move_to if i == 0 else cr.line_to)(i * w / (n - 1), h - v / 100 * (h - 2))
        cr.stroke()


# core session processes never offered for killing
PROTECTED = {"Hyprland", "start-hyprland", "systemd", "(sd-pam)", "uwsm", "waybar", "swaync", "hypridle",
             "swayosd-server", "awww-daemon", "Xwayland", "pipewire", "pipewire-pulse", "wireplumber",
             "dconf-service", "hyprpolkitagent", "gnome-keyring-daemon", "xdg-permission-store",
             "at-spi-bus-launcher", "at-spi2-registryd", "sh", "bash", "zsh", "fish", "python3", "wl-paste",
             "cliphist", "gvfsd", "fusermount3", "ssh-agent", "gpg-agent", "mpvpaper"}


def protected(name):
    return name in PROTECTED or name.startswith(("dbus", "xdg-", "gvfs", "kworker", "at-spi"))


class SystemPanel:
    width = 430

    def __init__(self):
        root = vbox(10)
        head = hbox()
        head.append(lbl(chr(0xF0EE0), "icon"))
        head.append(lbl("System", "title", hexpand=True))
        self.uptime = lbl("", "dim")
        head.append(self.uptime)
        root.append(head)
        self.spark = Spark()
        self.spark.add_css_class("accent")
        root.append(self.spark)
        self.bars = {}
        for key, name in (("cpu", "CPU"), ("ram", "Memory"), ("swap", "Swap"), ("disk", "Disk /"),
                          ("temp", "Temperature"), ("bat", "Battery")):
            row = hbox(10)
            row.append(lbl(name, "stat", width_chars=11))
            lb = Gtk.LevelBar(min_value=0, max_value=100, hexpand=True, valign=Gtk.Align.CENTER)
            row.append(lb)
            val = lbl("", "statval", xalign=1, width_chars=13)
            row.append(val)
            self.bars[key] = (lb, val)
            root.append(row)
        # power profile
        pp = hbox()
        pp.append(lbl("Power mode", "stat", hexpand=True))
        self.seg = hbox(2)
        self.seg.add_css_class("seg")
        self.ppbtn = {}
        for prof, text in (("power-saver", "Saver"), ("balanced", "Balanced"), ("performance", "Performance")):
            b = btn(text, lambda p=prof: self.set_profile(p))
            self.ppbtn[prof] = b
            self.seg.append(b)
        pp.append(self.seg)
        root.append(pp)
        root.append(Gtk.Separator(css_classes=["sep"]))
        th = hbox()
        th.append(lbl("Top apps", "title", hexpand=True))
        self.sortseg = hbox(2)
        self.sortseg.add_css_class("seg")
        self.sort = "cpu"
        self.sortbtn = {}
        for k, t in (("cpu", "CPU"), ("mem", "Memory")):
            b = btn(t, lambda k=k: self.set_sort(k))
            self.sortbtn[k] = b
            self.sortseg.append(b)
        th.append(self.sortseg)
        root.append(th)
        self.procs = vbox(4)
        root.append(self.procs)
        foot = hbox()
        foot.append(lbl("× ends an app (all its processes)", "muted", hexpand=True))
        foot.append(btn("Mission Center", lambda: (subprocess.Popen(["uwsm", "app", "--", "missioncenter"]), app_quit()), "pillbtn"))
        root.append(foot)
        self.widget = root
        self._prev_cpu = _proc_cpu_totals()
        self._prev_procs = {}
        self._prev_ts = time.monotonic()
        self.set_sort("cpu")
        bg(_get_power_profile, self._apply_profile)
        GLib.idle_add(lambda: (self.update(), False)[1])
        GLib.timeout_add(700, lambda: (self.update(), False)[1])
        GLib.timeout_add_seconds(2, self.update)

    def set_sort(self, k):
        self.sort = k
        for kk, b in self.sortbtn.items():
            (b.add_css_class if kk == k else b.remove_css_class)("on")

    def _apply_profile(self, cur):
        for p, b in self.ppbtn.items():
            (b.add_css_class if p == cur else b.remove_css_class)("on")
        return False

    def profile(self):
        bg(_get_power_profile, self._apply_profile)

    def set_profile(self, p):
        self._apply_profile(p)
        bg(lambda: _set_power_profile(p), lambda _: self.profile())

    def setbar(self, key, pct, text, hot=False):
        lb, val = self.bars[key]
        lb.set_value(max(0, min(100, pct)))
        (lb.add_css_class if hot else lb.remove_css_class)("hot")
        val.set_text(text)

    def update(self):
        now = time.monotonic()
        tot, idle = _proc_cpu_totals()
        ptot, pidle = self._prev_cpu
        dt_tot = tot - ptot
        cpu = (1.0 - (idle - pidle) / dt_tot) * 100.0 if dt_tot > 0 else 0.0
        self._prev_cpu = (tot, idle)
        self.spark.push(cpu)
        ghz = _cpu_freq_ghz()
        self.setbar("cpu", cpu, f"{cpu:4.0f}%  {ghz:.1f}GHz" if ghz > 0 else f"{cpu:.0f}%", cpu > 85)
        mi = _proc_meminfo()
        mtot = mi.get("MemTotal", 1)
        mavail = mi.get("MemAvailable", 0)
        mused = max(0, mtot - mavail)
        mpct = mused * 100.0 / mtot
        self.setbar("ram", mpct, f"{mused / 2**30:.1f}/{mtot / 2**30:.0f} GB", mpct > 90)
        stot = mi.get("SwapTotal", 0)
        sused = max(0, stot - mi.get("SwapFree", 0))
        spct = (sused * 100.0 / stot) if stot else 0.0
        self.setbar("swap", spct, f"{sused / 2**30:.1f}/{stot / 2**30:.0f} GB")
        st = os.statvfs("/")
        dtot = st.f_blocks * st.f_frsize
        dfree = st.f_bavail * st.f_frsize
        dused = max(0, dtot - dfree)
        dpct = (dused * 100.0 / dtot) if dtot else 0.0
        self.setbar("disk", dpct, f"{dused / 2**30:.0f}/{dtot / 2**30:.0f} GB", dpct > 90)
        t = _coretemp()
        if t is not None:
            self.setbar("temp", t, f"{t:.0f}°C", t > 85)
        else:
            self.setbar("temp", 0, "n/a")
        b = _battery_info()
        if b:
            pct, plugged = b
            state = "charging" if plugged else ""
            self.setbar("bat", pct, f"{pct:.0f}% {state}"[:13], pct < 15 and not plugged)
        up = _uptime_sec()
        self.uptime.set_text(f"up {int(up // 3600)}h {int(up % 3600 // 60)}m")
        self.fill_procs(now - self._prev_ts)
        self._prev_ts = now
        return True

    def fill_procs(self, elapsed=1.0):
        cur = _scan_procs(os.getuid(), os.getpid())
        prev = self._prev_procs
        self._prev_procs = cur
        denom = max(0.05, elapsed) * _CLK_TCK
        apps = {}
        for pid, (name, ticks, rss) in cur.items():
            p_entry = prev.get(pid)
            pct = ((ticks - p_entry[1]) / denom * 100.0) if (p_entry and p_entry[0] == name and ticks >= p_entry[1]) else 0.0
            a = apps.setdefault(name, {"cpu": 0.0, "mem": 0, "pids": []})
            a["cpu"] += pct
            a["mem"] += rss
            a["pids"].append(pid)
        top = sorted(apps.items(), key=lambda kv: -kv[1][self.sort])[:6]
        clear(self.procs)
        for name, a in top:
            row = hbox(10)
            row.add_css_class("row")
            row.append(lbl(name, hexpand=True, ellipsize=3, max_width_chars=20))
            if len(a["pids"]) > 1:
                row.append(lbl(f"×{len(a['pids'])}", "muted"))
            row.append(lbl(f"{a['cpu'] / _NCPU:4.1f}%", "statval", width_chars=6, xalign=1))
            row.append(lbl(f"{a['mem'] / 2**20:5.0f} MB", "statval", width_chars=8, xalign=1))
            kill = btn("×", lambda pids=a["pids"], n=name: self.end(pids, n), "pillbtn", "danger")
            kill.set_tooltip_text(f"End {name}")
            row.append(kill)
            self.procs.append(row)

    def end(self, pids, name):
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass

        def later():
            for p in pids:
                try:
                    os.kill(p, 0)
                    os.kill(p, signal.SIGKILL)
                except OSError:
                    pass
            subprocess.Popen(["notify-send", "-i", "process-stop", "Task ended", name])
            return False
        GLib.timeout_add(2500, later)


def audio_devices(kind, runner, default=None):
    """[(name, friendly description)] for real outputs/inputs: no monitors, no EQ node, no unplugged HDMI."""
    import json as _j
    import re as _r
    try:
        items = _j.loads(runner("pactl", "-f", "json", "list", kind + "s") or "[]")
    except ValueError:
        items = []
    if default is None:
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


# =========================================================================== media
def pc(*args, player=None, timeout=3):
    cmd = ["playerctl"] + (["-p", player] if player else []) + list(args)
    return sh(*cmd, timeout=timeout).strip()


def fmt_time(sec):
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


class MediaPanel:
    width = 400
    ART = os.path.join(HOME, ".cache/desktop-studio/art")

    def __init__(self):
        os.makedirs(self.ART, exist_ok=True)
        root = vbox(12)
        self.players = [p for p in pc("-l").splitlines() if p]
        pref = next((p for p in self.players if pc("status", player=p) == "Playing"), None)
        self.player = pref or (self.players[0] if self.players else None)

        head = hbox(10)
        head.append(lbl(chr(0xF075A), "icon"))
        head.append(lbl("Now playing", "title", hexpand=True))
        if len(self.players) > 1:
            self.pick = Gtk.DropDown.new_from_strings([p.split(".")[0].capitalize() for p in self.players])
            self.pick.set_selected(self.players.index(self.player))
            self.pick.connect("notify::selected", lambda d, _: self.switch(self.players[d.get_selected()]))
            head.append(self.pick)
        root.append(head)

        if not self.player:
            root.append(lbl("Nothing is playing.\nPlay music or a video in any app.", "dim"))
            import shutil
            if shutil.which("spotify-launcher"):
                b = btn("Open Spotify", lambda: (subprocess.Popen(["uwsm", "app", "--", "spotify-launcher"]), app_quit()), "pillbtn")
                b.set_halign(Gtk.Align.START)
                root.append(b)
            self.widget = root
            return

        top = hbox(14)
        self.art = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, valign=Gtk.Align.CENTER,
                               hexpand=False, vexpand=False, overflow=Gtk.Overflow.HIDDEN)
        self.art.set_size_request(120, 120)
        self.art.add_css_class("art")
        top.append(self.art)
        info = vbox(4, valign=Gtk.Align.CENTER, hexpand=True)
        self.t_title = lbl("", "songtitle", wrap=True, max_width_chars=22, lines=2, ellipsize=3)
        self.t_artist = lbl("", "accent", ellipsize=3, max_width_chars=26)
        self.t_album = lbl("", "dim", ellipsize=3, max_width_chars=26)
        for w in (self.t_title, self.t_artist, self.t_album):
            info.append(w)
        top.append(info)
        root.append(top)

        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.seek.set_draw_value(False)
        self.seeking = False
        drag = Gtk.GestureClick()
        drag.connect("pressed", lambda *_: setattr(self, "seeking", True))
        drag.connect("released", lambda *_: self.do_seek())
        self.seek.add_controller(drag)
        root.append(self.seek)
        times = hbox()
        self.t_pos = lbl("0:00", "dim", hexpand=True)
        self.t_len = lbl("0:00", "dim", xalign=1)
        times.append(self.t_pos)
        times.append(self.t_len)
        root.append(times)

        ctl = hbox(6, halign=Gtk.Align.CENTER)
        self.b_shuffle = btn(chr(0xF049D), lambda: self.toggle("shuffle"), "flat-btn", "mediabtn")
        self.b_prev = btn(chr(0xF04AE), lambda: self.cmd("previous"), "flat-btn", "mediabtn")
        self.b_play = btn(chr(0xF040A), lambda: self.cmd("play-pause"), "playbtn")
        self.b_next = btn(chr(0xF04AD), lambda: self.cmd("next"), "flat-btn", "mediabtn")
        self.b_loop = btn(chr(0xF0456), lambda: self.toggle("loop"), "flat-btn", "mediabtn")
        for b in (self.b_shuffle, self.b_prev, self.b_play, self.b_next, self.b_loop):
            ctl.append(b)
        root.append(ctl)

        vol = hbox(10)
        vol.append(lbl(chr(0xF057E), "icon"))
        self.vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.vol.set_hexpand(True)
        self.vol.set_draw_value(False)
        self.vol_lock = False
        self.vol.connect("value-changed", self.set_vol)
        vol.append(self.vol)
        self.vol_lbl = lbl("", "statval", width_chars=4, xalign=1)
        vol.append(self.vol_lbl)
        root.append(vol)

        foot = hbox()
        foot.append(lbl("Player volume · sound settings for EQ", "muted", hexpand=True))
        foot.append(btn("Sound…", lambda: (subprocess.Popen([os.path.join(HOME, ".local/bin/settings-app"), "sound"]), app_quit()), "flat-btn"))
        foot.append(btn("Open player", self.focus_player, "pillbtn"))
        root.append(foot)
        self.widget = root
        self.art_url = None
        self.refresh()
        GLib.timeout_add(1000, lambda: (self.refresh(), True)[1])

    def switch(self, p):
        self.player = p
        self.art_url = None
        self.refresh()

    def cmd(self, c):
        pc(c, player=self.player)
        GLib.timeout_add(250, lambda: (self.refresh(), False)[1])

    def toggle(self, what):
        if what == "shuffle":
            pc("shuffle", "toggle", player=self.player)
        else:
            cur = pc("loop", player=self.player)
            pc("loop", {"None": "Playlist", "Playlist": "Track"}.get(cur, "None"), player=self.player)
        GLib.timeout_add(250, lambda: (self.refresh(), False)[1])

    def do_seek(self):
        pc("position", str(int(self.seek.get_value())), player=self.player)
        self.seeking = False

    def set_vol(self, sc):
        if self.vol_lock:
            return
        pc("volume", f"{sc.get_value() / 100:.2f}", player=self.player)
        self.vol_lbl.set_text(f"{int(sc.get_value())}%")

    def focus_player(self):
        name = self.player.split(".")[0].lower()
        sh("hyprctl", "dispatch", 'hl.dsp.focus({ window = "class:(?i)%s" })' % name)
        app_quit()

    def refresh(self):
        p = self.player

        def gather():
            fmt = "{{status}}\t{{title}}\t{{artist}}\t{{album}}\t{{mpris:artUrl}}\t{{mpris:length}}\t{{position}}\t{{volume}}"
            parts = (pc("metadata", "--format", fmt, player=p) + "\t" * 8).split("\t")
            return parts, pc("shuffle", player=p), pc("loop", player=p)
        bg(gather, self.show)
        return False

    def show(self, res):
        parts, shuffle, loop = res
        status, title, artist, album, art, length, pos, vol = parts[:8]
        self.t_title.set_text(title or "Unknown title")
        self.t_artist.set_text(artist or "")
        self.t_album.set_text(album or "")
        self.b_play.set_label(chr(0xF03E4) if status == "Playing" else chr(0xF040A))
        try:
            ln, ps = int(length or 0) / 1e6, int(pos or 0) / 1e6
        except ValueError:
            ln, ps = 0, 0
        if ln > 0 and not self.seeking:
            self.seek.set_range(0, ln)
            self.seek.set_value(ps)
        self.t_pos.set_text(fmt_time(ps))
        self.t_len.set_text(fmt_time(ln))
        for b, on in ((self.b_shuffle, shuffle == "On"), (self.b_loop, loop in ("Playlist", "Track"))):
            (b.add_css_class if on else b.remove_css_class)("on")
        self.b_loop.set_label(chr(0xF0458) if loop == "Track" else chr(0xF0456))
        try:
            v = float(vol)
            self.vol_lock = True
            self.vol.set_value(v * 100)
            self.vol_lbl.set_text(f"{int(v * 100)}%")
            self.vol_lock = False
        except ValueError:
            pass
        if art and art != self.art_url:
            self.art_url = art
            bg(lambda: self.fetch_art(art), self.set_art)

    def set_art(self, path):
        """Square-crop + scale to a fixed 120 px thumbnail (a Gtk.Picture would grow to the image size)."""
        if not path:
            return
        try:
            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf
            pb = GdkPixbuf.Pixbuf.new_from_file(path)
            side = min(pb.get_width(), pb.get_height())
            pb = pb.new_subpixbuf((pb.get_width() - side) // 2, (pb.get_height() - side) // 2, side, side)
            pb = pb.scale_simple(150, 150, GdkPixbuf.InterpType.BILINEAR)
            self.art.set_paintable(Gdk.Texture.new_for_pixbuf(pb))
        except Exception:  # noqa: BLE001
            pass

    def fetch_art(self, url):
        if url.startswith("file://"):
            return url[7:]
        import hashlib
        import urllib.request
        path = os.path.join(self.ART, hashlib.md5(url.encode()).hexdigest() + ".jpg")
        if not os.path.exists(path):
            try:
                data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "desktop-panel"}), timeout=8).read()
                open(path, "wb").write(data)
            except Exception:  # noqa: BLE001
                return None
        return path


# =========================================================================== audio
class AudioPanel:
    width = 400

    def __init__(self):
        root = vbox(10)
        head = hbox()
        head.append(lbl(chr(0xF057E), "icon"))
        head.append(lbl("Sound", "title", hexpand=True))
        root.append(head)
        self.out_scale = self.slider(root, "Output", "@DEFAULT_SINK@")
        self.sinks = vbox(4)
        root.append(self.sinks)
        root.append(Gtk.Separator(css_classes=["sep"]))
        self.in_scale = self.slider(root, "Microphone", "@DEFAULT_SOURCE@", source=True)
        foot = hbox()
        foot.append(Gtk.Box(hexpand=True))
        foot.append(btn("Mixer…", lambda: (subprocess.Popen(["uwsm", "app", "--", "pavucontrol"]), app_quit()), "flat-btn"))
        root.append(foot)
        self.widget = root
        self.fill_sinks()

    def slider(self, root, name, target, source=False):
        row = hbox(10)
        mute = Gtk.ToggleButton(label=chr(0xF036D) if source else chr(0xF057E))
        mute.add_css_class("flat-btn")
        row.append(mute)
        col = vbox(2, hexpand=True)
        col.append(lbl(name, "stat"))
        top = 100 if source else _max_volume_setting()
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, top, 1)
        sc.set_draw_value(False)
        if top > 100:
            sc.add_mark(100, Gtk.PositionType.BOTTOM, None)
        col.append(sc)
        row.append(col)
        val = lbl("", "statval", width_chars=5, xalign=1)
        row.append(val)
        root.append(row)
        kind = "source" if source else "sink"
        info = sh("pactl", f"get-{kind}-volume", target)
        m = re.search(r"(\d+)%", info)
        v = int(m.group(1)) if m else 0
        sc.set_value(v)
        val.set_text(f"{v}%")
        muted = "yes" in sh("pactl", f"get-{kind}-mute", target)
        mute.set_active(muted)
        sc.connect("value-changed", lambda s: (sh("pactl", f"set-{kind}-volume", target, f"{int(s.get_value())}%"),
                                               val.set_text(f"{int(s.get_value())}%")))
        mute.connect("toggled", lambda b: sh("pactl", f"set-{kind}-mute", target, "1" if b.get_active() else "0"))
        return sc

    def fill_sinks(self):
        clear(self.sinks)
        default = sh("pactl", "get-default-sink").strip()
        for name, nice in audio_devices("sink", sh, default=default):
            row = hbox(10)
            row.add_css_class("row")
            if name == default:
                row.add_css_class("active")
            icon = 0xF02CB if "bluez" in name else 0xF02CE if "usb" in name.lower() else 0xF04C3
            row.append(lbl(chr(icon), "icon"))
            row.append(lbl(nice, hexpand=True, ellipsize=3, max_width_chars=28))
            if name != default:
                row.append(btn("Use", lambda n=name: (sh("pactl", "set-default-sink", n), self.fill_sinks()), "pillbtn"))
            self.sinks.append(row)


# =========================================================================== window
PANELS = {"calendar": (CalendarPanel, "center"), "bluetooth": (BluetoothPanel, "right"),
          "network": (NetworkPanel, "right"), "system": (SystemPanel, "right"), "audio": (AudioPanel, "right"),
          "media": (MediaPanel, "center")}

app = None
ON_CLOSE = []


def app_quit(*_):
    for fn in list(ON_CLOSE):
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass
    ON_CLOSE.clear()
    try:
        if open(PIDF).read().split()[0] == str(os.getpid()):
            os.remove(PIDF)
    except (OSError, IndexError):
        pass
    if app:
        app.quit()


def on_activate(a):
    prov = Gtk.CssProvider()
    colors = os.path.join(HOME, ".config/waybar/colors.css")
    prov.load_from_string((open(colors).read() if os.path.exists(colors) else "") + font_css(CSS))
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    cls, side = PANELS.get(NAME, PANELS["calendar"])
    panel = cls()
    win = Gtk.ApplicationWindow(application=a)
    win.add_css_class("panel")
    LS.init_for_window(win)
    LS.set_namespace(win, "desktop-panel")
    LS.set_layer(win, LS.Layer.TOP)
    # covers the screen below the bar (exclusive zone 0 keeps the bar clickable): moving the
    # mouse can't steal focus and close the panel; a click outside the card closes it.
    LS.set_keyboard_mode(win, LS.KeyboardMode.EXCLUSIVE)
    for e in (LS.Edge.TOP, LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
        LS.set_anchor(win, e, True)
    try:
        pos = open(os.path.join(HOME, ".cache/desktop-studio/bar-position")).read().strip()
    except OSError:
        pos = "top"

    overlay = Gtk.Overlay()
    backdrop = Gtk.Box(hexpand=True, vexpand=True)
    backdrop.add_css_class("backdrop")
    click = Gtk.GestureClick(button=0)
    click.connect("pressed", lambda *_: app_quit())
    backdrop.add_controller(click)
    overlay.set_child(backdrop)

    card = vbox(0, valign=Gtk.Align.START)
    card.add_css_class("card")
    card.set_size_request(panel.width, -1)
    card.append(panel.widget)
    card.add_controller(Gtk.GestureClick(button=0))  # clicks inside the card never reach the backdrop
    if pos == "left":
        card.set_halign(Gtk.Align.START)
        card.set_margin_start(8)
        card.set_margin_top(10)
    else:
        card.set_margin_top(6)
        if side == "right":
            card.set_halign(Gtk.Align.END)
            card.set_margin_end(10)
        else:
            card.set_halign(Gtk.Align.CENTER)
    overlay.add_overlay(card)
    win.set_child(overlay)

    kc = Gtk.EventControllerKey()
    kc.connect("key-pressed", lambda c, kv, *_: (app_quit(), True)[1] if kv == Gdk.KEY_Escape else False)
    win.add_controller(kc)
    win.present()


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (app_quit(), False)[1])
app = Gtk.Application(application_id=None)
app.connect("activate", on_activate)
app.run([])
app_quit()
