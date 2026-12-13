#!/usr/bin/env python3
"""Keyboard Shortcuts — view, search and edit Hyprland keybinds.

Source of truth : ~/.config/hypr/keybinds.json
Generated file  : ~/.config/hypr/config/keybinds.lua  (loaded by hyprland.lua)

  keybinds              open the GUI
  keybinds --generate   regenerate keybinds.lua from the JSON and reload Hyprland
"""
import json
import os
import shutil
import subprocess
import sys

HOME = os.path.expanduser("~")
JSON_PATH = os.path.join(HOME, ".config/hypr/keybinds.json")
LUA_PATH = os.path.join(HOME, ".config/hypr/config/keybinds.lua")
DEFAULTS = os.path.join(HOME, ".local/share/hypr-keybinds/defaults.json")

MODS = ["SUPER", "CONTROL", "ALT", "SHIFT"]
MOD_ALIASES = {"CTRL": "CONTROL", "WIN": "SUPER", "MOD4": "SUPER", "META": "SUPER"}
CATEGORY_ORDER = ["Apps", "Launchers", "System", "Screenshots", "Windows",
                  "Focus & move", "Workspaces", "Media & hardware"]
PRETTY = {"SUPER": "Super", "CONTROL": "Ctrl", "ALT": "Alt", "SHIFT": "Shift",
          "Return": "Enter", "period": ".", "slash": "/", "equal": "=", "minus": "-",
          "mouse_down": "Scroll ↓", "mouse_up": "Scroll ↑", "Left": "←", "Right": "→",
          "Up": "↑", "Down": "↓", "Print": "PrtSc", "Escape": "Esc", "space": "Space",
          "XF86AudioRaiseVolume": "Vol +", "XF86AudioLowerVolume": "Vol −",
          "XF86AudioMute": "Mute", "XF86AudioMicMute": "Mic mute",
          "XF86MonBrightnessUp": "Bright +", "XF86MonBrightnessDown": "Bright −",
          "XF86AudioPlay": "Play", "XF86AudioPause": "Pause", "XF86AudioNext": "Next",
          "XF86AudioPrev": "Prev", "XF86Calculator": "Calc"}


# ---------------------------------------------------------------- data / generation
def load():
    with open(JSON_PATH) as f:
        return json.load(f)


def save(data):
    tmp = JSON_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, JSON_PATH)


def normalize(keys):
    parts = [p.strip() for p in keys.split("+") if p.strip()]
    mods, key = set(), ""
    for p in parts:
        u = MOD_ALIASES.get(p.upper(), p.upper())
        if u in MODS:
            mods.add(u)
        else:
            key = p
    if len(key) == 1 or (key[:1] in 'fF' and key[1:].isdigit()):
        key = key.upper()
    return " + ".join([m for m in MODS if m in mods] + ([key] if key else []))


def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def generate_lua(data):
    out = ["-- GENERATED from ~/.config/hypr/keybinds.json by the shortcut editor (SUPER+F1).",
           "-- Do not edit by hand: your changes would be overwritten.", ""]
    for b in data["binds"]:
        if not b.get("keys"):
            continue
        if b["type"] == "exec":
            disp = f"hl.dsp.exec_cmd({lua_str(b['command'])})"
        else:
            disp = b["dispatch"]
        opts = [f"{fl} = true" for fl in b.get("flags", [])]
        opts.append(f"desc = {lua_str(b.get('desc', ''))}")
        out.append(f"hl.bind({lua_str(normalize(b['keys']))}, {disp}, {{ {', '.join(opts)} }})")
    return "\n".join(out) + "\n"


def config_errors():
    try:
        r = subprocess.run(["hyprctl", "configerrors"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except Exception as e:  # noqa: BLE001
        return str(e)


def apply(data):
    """Write JSON + Lua, reload Hyprland; roll back if Hyprland reports errors.
    Returns None on success or an error string."""
    old_json = open(JSON_PATH).read() if os.path.exists(JSON_PATH) else None
    old_lua = open(LUA_PATH).read() if os.path.exists(LUA_PATH) else None
    save(data)
    with open(LUA_PATH, "w") as f:
        f.write(generate_lua(data))
    subprocess.run(["hyprctl", "reload"], capture_output=True)
    err = config_errors()
    if err:
        if old_json is not None:
            open(JSON_PATH, "w").write(old_json)
        if old_lua is not None:
            open(LUA_PATH, "w").write(old_lua)
        subprocess.run(["hyprctl", "reload"], capture_output=True)
        return err
    return None


def submap(name):
    subprocess.run(["hyprctl", "dispatch", f'hl.dsp.submap("{name}")'], capture_output=True)


if len(sys.argv) > 1 and sys.argv[1] == "--generate":
    e = apply(load())
    print(e or "ok")
    sys.exit(1 if e else 0)

# ---------------------------------------------------------------- GUI
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

CSS = b"""
.keycap {
  font-family: "JetBrainsMono Nerd Font", monospace;
  font-size: 0.85em; font-weight: bold;
  padding: 2px 8px; border-radius: 7px; min-width: 14px;
  background: alpha(@accent_bg_color, 0.18); color: @accent_color;
  border: 1px solid alpha(@accent_bg_color, 0.45);
  box-shadow: inset 0 -2px alpha(@accent_bg_color, 0.35);
}
.plus { opacity: 0.5; font-size: 0.8em; }
.recording .keycap { background: @accent_bg_color; color: @accent_fg_color; }
.cmd { font-family: monospace; font-size: 0.85em; }
"""

MODIFIER_KEYVALS = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
                    "Super_L", "Super_R", "Meta_L", "Meta_R", "ISO_Level3_Shift", "Hyper_L", "Hyper_R"}


def keycaps(keys):
    box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
    parts = [p.strip() for p in normalize(keys).split("+")] if keys else []
    if not parts:
        lbl = Gtk.Label(label="unassigned")
        lbl.add_css_class("dim-label")
        box.append(lbl)
    for i, p in enumerate(parts):
        if i:
            plus = Gtk.Label(label="+")
            plus.add_css_class("plus")
            box.append(plus)
        cap = Gtk.Label(label=PRETTY.get(p, p))
        cap.add_css_class("keycap")
        box.append(cap)
    return box


class EditDialog(Adw.Dialog):
    def __init__(self, win, index):
        super().__init__(title="Edit shortcut" if index is not None else "New shortcut",
                         content_width=520)
        self.win, self.index = win, index
        b = dict(win.data["binds"][index]) if index is not None else {
            "category": "Apps", "desc": "", "keys": "", "type": "exec", "command": "", "flags": []}
        self.bind = b
        self.recording = False

        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        hb.pack_start(cancel)
        self.save_btn = Gtk.Button(label="Save")
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", self.on_save)
        hb.pack_end(self.save_btn)
        tv.add_top_bar(hb)

        page = Adw.PreferencesPage()
        grp = Adw.PreferencesGroup()
        page.add(grp)

        # Shortcut recorder
        self.key_row = Adw.ActionRow(title="Shortcut", subtitle="Click Record, then press the keys")
        self.caps_holder = Gtk.Box(valign=Gtk.Align.CENTER)
        self.caps_holder.append(keycaps(b["keys"]))
        self.key_row.add_suffix(self.caps_holder)
        self.rec_btn = Gtk.Button(label="Record", valign=Gtk.Align.CENTER)
        self.rec_btn.connect("clicked", self.toggle_record)
        self.key_row.add_suffix(self.rec_btn)
        grp.add(self.key_row)

        self.keys_entry = Adw.EntryRow(title="Shortcut (text, e.g. SUPER + SHIFT + Q)", text=b["keys"])
        self.keys_entry.connect("changed", self.on_keys_typed)
        grp.add(self.keys_entry)

        self.desc = Adw.EntryRow(title="Description", text=b.get("desc", ""))
        grp.add(self.desc)
        cats = sorted({x["category"] for x in win.data["binds"]} | set(CATEGORY_ORDER),
                      key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else 99)
        self.cats = cats
        self.cat = Adw.ComboRow(title="Category", model=Gtk.StringList.new(cats))
        self.cat.set_selected(cats.index(b["category"]) if b["category"] in cats else 0)
        grp.add(self.cat)

        grp2 = Adw.PreferencesGroup(title="Action")
        page.add(grp2)
        if b["type"] == "exec":
            self.cmd = Adw.EntryRow(title="Command to run", text=b.get("command", ""))
            grp2.add(self.cmd)
            hint = Adw.ActionRow(subtitle="Tip: prefix GUI apps with “uwsm app -- ”. Example: uwsm app -- brave")
            hint.add_css_class("dim-label")
            grp2.add(hint)
        else:
            self.cmd = Adw.EntryRow(title="Hyprland dispatcher (Lua)", text=b.get("dispatch", ""))
            grp2.add(self.cmd)
        self.locked = Adw.SwitchRow(title="Works on lock screen", active="locked" in b.get("flags", []))
        self.repeat = Adw.SwitchRow(title="Repeat while held", active="repeating" in b.get("flags", []))
        grp2.add(self.locked)
        grp2.add(self.repeat)

        self.warn = Gtk.Label(wrap=True, xalign=0, margin_start=18, margin_end=18, margin_bottom=12)
        self.warn.add_css_class("error")

        if index is not None:
            grp3 = Adw.PreferencesGroup()
            page.add(grp3)
            delete = Gtk.Button(label="Delete shortcut", halign=Gtk.Align.CENTER)
            delete.add_css_class("destructive-action")
            delete.add_css_class("pill")
            delete.connect("clicked", self.on_delete)
            grp3.add(delete)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(page)
        box.append(self.warn)
        page.set_vexpand(True)
        tv.set_content(box)
        self.set_child(tv)
        self.set_content_height(640)

        kc = Gtk.EventControllerKey()
        kc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        kc.connect("key-pressed", self.on_key)
        self.add_controller(kc)
        self.connect("closed", lambda *_: self.stop_record())
        self.check_conflict()

    # recording ------------------------------------------------------
    def toggle_record(self, *_):
        if self.recording:
            self.stop_record()
        else:
            self.recording = True
            submap("keyrecord")
            self.rec_btn.set_label("Press keys… (Esc cancels)")
            self.rec_btn.add_css_class("suggested-action")
            self.key_row.add_css_class("recording")

    def stop_record(self):
        if self.recording:
            self.recording = False
            submap("reset")
            self.rec_btn.set_label("Record")
            self.rec_btn.remove_css_class("suggested-action")
            self.key_row.remove_css_class("recording")

    def on_key(self, ctrl, keyval, keycode, state):
        if not self.recording:
            return False
        display = Gdk.Display.get_default()
        ok, base, *_ = display.translate_key(keycode, Gdk.ModifierType(0), 0)
        name = Gdk.keyval_name(base if ok else keyval) or ""
        if name in MODIFIER_KEYVALS:
            return True
        mods = []
        if state & Gdk.ModifierType.SUPER_MASK:
            mods.append("SUPER")
        if state & Gdk.ModifierType.CONTROL_MASK:
            mods.append("CONTROL")
        if state & Gdk.ModifierType.ALT_MASK:
            mods.append("ALT")
        if state & Gdk.ModifierType.SHIFT_MASK:
            mods.append("SHIFT")
        if name == "Escape" and not mods:
            self.stop_record()
            return True
        combo = normalize(" + ".join(mods + [name]))
        self.keys_entry.set_text(combo)
        self.stop_record()
        return True

    def on_keys_typed(self, *_):
        child = self.caps_holder.get_first_child()
        if child:
            self.caps_holder.remove(child)
        self.caps_holder.append(keycaps(self.keys_entry.get_text()))
        self.check_conflict()

    def check_conflict(self):
        k = normalize(self.keys_entry.get_text())
        clash = [x for i, x in enumerate(self.win.data["binds"])
                 if i != self.index and k and normalize(x["keys"]) == k]
        if clash:
            self.warn.set_text(f"⚠ {k} is already used by “{clash[0]['desc']}”. "
                               "Saving will remove it from that action.")
        else:
            self.warn.set_text("")
        return clash

    # save/delete ----------------------------------------------------
    def on_save(self, *_):
        k = normalize(self.keys_entry.get_text())
        cmd = self.cmd.get_text().strip()
        if not k or not cmd:
            self.warn.set_text("A shortcut and a command are both required.")
            return
        b = self.bind
        b["keys"] = k
        b["desc"] = self.desc.get_text().strip() or cmd
        b["category"] = self.cats[self.cat.get_selected()]
        if b["type"] == "exec":
            b["command"] = cmd
        else:
            b["dispatch"] = cmd
        b["flags"] = (["locked"] if self.locked.get_active() else []) + \
                     (["repeating"] if self.repeat.get_active() else [])
        data = json.loads(json.dumps(self.win.data))
        for x in data["binds"]:  # steal key from conflicting binds
            if normalize(x["keys"]) == k:
                x["keys"] = ""
        if self.index is None:
            data["binds"].append(b)
        else:
            data["binds"][self.index] = b
        data["binds"] = [x for i, x in enumerate(data["binds"]) if x["keys"] or i == self.index]
        if self.win.commit(data):
            self.close()

    def on_delete(self, *_):
        data = json.loads(json.dumps(self.win.data))
        del data["binds"][self.index]
        if self.win.commit(data):
            self.close()


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Keyboard Shortcuts", default_width=820, default_height=680)
        self.data = load()
        self.toasts = Adw.ToastOverlay()
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add shortcut")
        add.connect("clicked", lambda *_: EditDialog(self, None).present(self))
        hb.pack_start(add)
        menu = Gio_menu()
        mb = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        hb.pack_end(mb)
        self.search = Gtk.SearchEntry(placeholder_text="Search shortcuts, keys or commands…", hexpand=True)
        self.search.connect("search-changed", lambda *_: self.rebuild())
        clamp = Adw.Clamp(maximum_size=420, child=self.search)
        hb.set_title_widget(clamp)
        tv.add_top_bar(hb)

        self.scroller = Gtk.ScrolledWindow(vexpand=True)
        tv.set_content(self.scroller)
        self.toasts.set_child(tv)
        self.set_content(self.toasts)

        act = Gio.SimpleAction.new("reset", None)
        act.connect("activate", self.on_reset)
        self.add_action(act)
        act2 = Gio.SimpleAction.new("openjson", None)
        act2.connect("activate", lambda *_: subprocess.Popen(["xdg-open", JSON_PATH]))
        self.add_action(act2)

        kc = Gtk.EventControllerKey()
        kc.connect("key-pressed", self.on_key)
        self.add_controller(kc)
        self.rebuild()
        self.search.grab_focus()

    def on_key(self, ctrl, keyval, keycode, state):
        if keyval == Gdk.KEY_Escape and not self.get_visible_dialog():
            self.close()
            return True
        return False

    def commit(self, data):
        err = apply(data)
        if err:
            self.toasts.add_toast(Adw.Toast(title=f"Hyprland rejected it, rolled back: {err[:120]}", timeout=6))
            return False
        self.data = load()
        self.rebuild()
        self.toasts.add_toast(Adw.Toast(title="Saved — shortcuts reloaded", timeout=2))
        return True

    def on_reset(self, *_):
        dlg = Adw.AlertDialog(heading="Reset all shortcuts?",
                              body="Your changes will be replaced by the original shortcut set.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("reset", "Reset")
        dlg.set_response_appearance("reset", Adw.ResponseAppearance.DESTRUCTIVE)

        def done(d, res):
            if d.choose_finish(res) == "reset":
                self.commit(json.load(open(DEFAULTS)))
        dlg.choose(self, None, done)

    def rebuild(self):
        q = self.search.get_text().lower().strip()
        page = Adw.PreferencesPage()
        groups = {}
        binds = list(enumerate(self.data["binds"]))
        binds.sort(key=lambda ib: (CATEGORY_ORDER.index(ib[1]["category"])
                                   if ib[1]["category"] in CATEGORY_ORDER else 99))
        for i, b in binds:
            text = " ".join([b.get("desc", ""), b.get("keys", ""), b.get("command", ""),
                             " ".join(PRETTY.get(p.strip(), p.strip()) for p in b.get("keys", "").split("+"))]).lower()
            if q and not all(w in text for w in q.split()):
                continue
            cat = b["category"]
            if cat not in groups:
                groups[cat] = Adw.PreferencesGroup(title=GLib.markup_escape_text(cat))
                page.add(groups[cat])
            row = Adw.ActionRow(title=GLib.markup_escape_text(b.get("desc", "")), activatable=True)
            if b["type"] == "exec":
                row.set_subtitle(GLib.markup_escape_text(b["command"]))
                row.set_subtitle_lines(1)
                row.add_css_class("cmd-row")
            row.add_suffix(keycaps(b["keys"]))
            row.add_suffix(Gtk.Image(icon_name="document-edit-symbolic", opacity=0.5))
            row.connect("activated", lambda _r, idx=i: EditDialog(self, idx).present(self))
            groups[cat].add(row)
        if not groups:
            page = Adw.StatusPage(icon_name="system-search-symbolic", title="No matching shortcuts")
        self.scroller.set_child(page)


from gi.repository import Gio  # noqa: E402


def Gio_menu():
    m = Gio.Menu()
    m.append("Open keybinds.json", "win.openjson")
    m.append("Reset to defaults", "win.reset")
    return m


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="dev.local.Keybinds", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        win = self.props.active_window
        if win:
            win.close()  # pressing the hotkey again closes it
            return
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Window(self).present()

    def do_shutdown(self):
        submap("reset")  # never leave the user stuck in the recording submap
        Adw.Application.do_shutdown(self)


if __name__ == "__main__":
    sys.exit(App().run(sys.argv[:1]))
