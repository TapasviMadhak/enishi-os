#!/usr/bin/env python3
"""Enishi OS Game Setup — GTK4/libadwaita installer & launcher manager for FitGirl, DODI & Windows games."""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import game_setup_core as core  # noqa: E402

CSS = b"""
.repack-card {
    background: alpha(@accent_bg_color, 0.10);
    border: 1px solid alpha(@accent_bg_color, 0.35);
    border-radius: 12px;
    padding: 12px 14px;
}
.repack-badge {
    background: @accent_bg_color;
    color: @accent_fg_color;
    border-radius: 999px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 700;
}
.cmd-chip {
    font-family: monospace;
    font-size: 12px;
    padding: 2px 8px;
    border-radius: 6px;
    background: alpha(@window_fg_color, 0.08);
}
.error-text {
    color: @error_color;
    font-size: 12px;
}
.ok-text {
    color: @success_color;
    font-size: 12px;
}
.log-view {
    font-family: monospace;
    font-size: 11px;
}
"""


class GameConfigDialog(Adw.Window):
    """Per-game settings & tools dialog (FPS cap, HUD, Steam AppID, exe path, winetricks, logs)."""

    def __init__(self, parent: "GameSetupWindow", entry: core.GameEntry):
        super().__init__(
            title=f"{entry.name} — Settings",
            transient_for=parent,
            modal=True,
            default_width=520,
            default_height=560,
        )
        self.parent_win = parent
        self.entry = entry
        self.runtimes = core.discover_runtimes()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Adw.HeaderBar()
        save_btn = Gtk.Button(label="Save")
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save)
        header.pack_end(save_btn)
        root.append(header)

        scroll = Gtk.ScrolledWindow(vexpand=True)
        clamp = Adw.Clamp(maximum_size=500, margin_top=14, margin_bottom=20, margin_start=14, margin_end=14)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Basic info
        g_basic = Adw.PreferencesGroup(title="Game &amp; Executable")
        self.name_row = Adw.EntryRow(title="Game Name", text=entry.name)
        g_basic.add(self.name_row)

        self.exe_row = Adw.EntryRow(title="Game Executable (.exe)", text=entry.exe_path)
        browse_exe = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Browse .exe")
        browse_exe.add_css_class("flat")
        browse_exe.connect("clicked", self._on_browse_exe)
        self.exe_row.add_suffix(browse_exe)
        g_basic.add(self.exe_row)

        cmd_row = Adw.ActionRow(
            title="Terminal Command",
            subtitle=f"Run `{entry.cmd}` in terminal (override with FPS=60 {entry.cmd} or HUD=1 {entry.cmd})",
        )
        chip = Gtk.Label(label=entry.cmd, valign=Gtk.Align.CENTER)
        chip.add_css_class("cmd-chip")
        cmd_row.add_suffix(chip)
        g_basic.add(cmd_row)
        box.append(g_basic)

        # Runtime settings
        g_rt = Adw.PreferencesGroup(title="Runtime &amp; Performance")
        rt_labels = Gtk.StringList.new([r.label for r in self.runtimes] or ["System Wine"])
        self.rt_row = Adw.ComboRow(title="Runtime", model=rt_labels)
        for idx, r in enumerate(self.runtimes):
            if r.runner == entry.runner and r.proton_path == entry.proton_path:
                self.rt_row.set_selected(idx)
                break
        g_rt.add(self.rt_row)

        self.game_id_row = Adw.EntryRow(
            title="Steam AppID / GAMEID (optional)",
            text="" if entry.game_id == "umu-default" else entry.game_id,
        )
        g_rt.add(self.game_id_row)

        self.args_row = Adw.EntryRow(
            title="Launch Arguments (e.g. -dx11)",
            text=entry.launch_args,
        )
        g_rt.add(self.args_row)

        adj = Gtk.Adjustment(value=entry.fps_cap, lower=0, upper=360, step_increment=5, page_increment=15)
        self.fps_row = Adw.SpinRow(title="Default FPS Cap", subtitle="0 = uncapped", adjustment=adj)
        g_rt.add(self.fps_row)

        self.ws_row = Adw.SwitchRow(
            title="Switch to Gaming Workspace",
            subtitle="Focuses Hyprland's gaming workspace on launch",
            active=entry.gaming_workspace,
        )
        g_rt.add(self.ws_row)

        self.gm_row = Adw.SwitchRow(
            title="Auto Gaming Mode",
            subtitle="Turns on Gaming mode while playing and restores on exit",
            active=entry.gaming_mode,
        )
        g_rt.add(self.gm_row)

        self.nv_row = Adw.SwitchRow(
            title="NVIDIA Hybrid Offload",
            subtitle="Run on discrete NVIDIA GPU with persistent shader cache",
            active=entry.nvidia_offload,
        )
        g_rt.add(self.nv_row)

        self.hud_row = Adw.SwitchRow(
            title="MangoHud Overlay",
            subtitle="Show FPS and temperatures by default",
            active=entry.mangohud,
        )
        g_rt.add(self.hud_row)
        box.append(g_rt)

        # Tools
        g_tools = Adw.PreferencesGroup(title="Prefix Tools &amp; Files")
        open_dir_row = Adw.ActionRow(title="Open Game Folder", subtitle=entry.game_dir)
        btn_dir = Gtk.Button(label="Open", valign=Gtk.Align.CENTER)
        btn_dir.connect("clicked", lambda *_: subprocess.Popen(["xdg-open", entry.game_dir]))
        open_dir_row.add_suffix(btn_dir)
        g_tools.add(open_dir_row)

        log_path = Path(entry.game_dir) / "game.log"
        log_row = Adw.ActionRow(title="View Last Game Log", subtitle=str(log_path))
        btn_log = Gtk.Button(label="Open Log", valign=Gtk.Align.CENTER)
        btn_log.connect("clicked", lambda *_: self._open_log(log_path))
        log_row.add_suffix(btn_log)
        g_tools.add(log_row)

        wt_row = Adw.ActionRow(
            title="Install VC++ 2022 (Winetricks)",
            subtitle="Fix missing VCRUNTIME140 / MSVCP140 DLL errors in this prefix",
        )
        btn_wt = Gtk.Button(label="Run", valign=Gtk.Align.CENTER)
        btn_wt.connect("clicked", lambda *_: core.run_winetricks_in_terminal(entry, "vcrun2022"))
        wt_row.add_suffix(btn_wt)
        g_tools.add(wt_row)
        box.append(g_tools)

        clamp.set_child(box)
        scroll.set_child(clamp)
        root.append(scroll)
        self.set_content(root)

    def _open_log(self, log_path: Path):
        if not log_path.exists():
            self.parent_win.toast("No game.log yet — launch the game first.")
            return
        subprocess.Popen(["xdg-open", str(log_path)])

    def _on_browse_exe(self, *_):
        dlg = Gtk.FileDialog(title="Select Game Executable (.exe)")
        flt = Gtk.FileFilter()
        flt.set_name("Windows Executables (*.exe)")
        flt.add_pattern("*.exe")
        flt.add_pattern("*.EXE")
        flts = Gio.ListStore.new(Gtk.FileFilter)
        flts.append(flt)
        dlg.set_filters(flts)
        start_dir = Path(self.entry.game_dir)
        if start_dir.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(start_dir)))

        def done(d, res):
            try:
                f = d.open_finish(res)
                if f and f.get_path():
                    self.exe_row.set_text(f.get_path())
            except GLib.Error:
                pass

        dlg.open(self, None, done)

    def _on_save(self, *_):
        rt_idx = self.rt_row.get_selected()
        rt = self.runtimes[rt_idx] if 0 <= rt_idx < len(self.runtimes) else None
        self.entry.name = self.name_row.get_text().strip() or self.entry.name
        self.entry.exe_path = self.exe_row.get_text().strip() or self.entry.exe_path
        if rt:
            self.entry.runner = rt.runner
            self.entry.proton_path = rt.proton_path
        gid = self.game_id_row.get_text().strip()
        self.entry.game_id = gid if gid else "umu-default"
        self.entry.launch_args = self.args_row.get_text().strip()
        self.entry.fps_cap = int(self.fps_row.get_value())
        self.entry.gaming_workspace = self.ws_row.get_active()
        self.entry.gaming_mode = self.gm_row.get_active()
        self.entry.nvidia_offload = self.nv_row.get_active()
        self.entry.mangohud = self.hud_row.get_active()

        core.upsert_game(self.entry)
        self.parent_win.refresh_library()
        self.parent_win.toast(f"Updated launcher `{self.entry.cmd}`")
        self.close()


class GameSetupWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, initial_setup: Optional[str] = None):
        super().__init__(application=app, title="EZ Game Setup", default_width=760, default_height=720)
        self.runtimes = core.discover_runtimes()
        self.selected_setup: Optional[Path] = None
        self.repack_info: Optional[core.RepackInfo] = None
        self.installer_proc: Optional[subprocess.Popen] = None
        self.before_snapshot: set[str] = set()
        self.detected_exes: List[Path] = []
        self.manual_exe: Optional[Path] = None

        self.toast_overlay = Adw.ToastOverlay()
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # HeaderBar with ViewSwitcher
        header = Adw.HeaderBar()
        self.view_stack = Adw.ViewStack()
        switcher = Adw.ViewSwitcher(stack=self.view_stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)
        root.append(header)

        # Missing Wine/Gaming runtime warning banner
        has_wine, _has_umu = core.has_gaming_runtime()
        self.runtime_banner = Adw.Banner(
            title="Wine / Gaming module is not installed yet.",
            button_label="Open Welcome",
            revealed=not has_wine,
        )
        self.runtime_banner.connect("button-clicked", self._open_welcome)
        root.append(self.runtime_banner)

        # Pages
        self.install_page = self._build_install_page()
        self.library_page = self._build_library_page()

        p1 = self.view_stack.add_titled(self.install_page, "install", "Install Game")
        p1.set_icon_name("system-software-install-symbolic")
        p2 = self.view_stack.add_titled(self.library_page, "library", "Library")
        p2.set_icon_name("input-gaming-symbolic")

        root.append(self.view_stack)
        self.toast_overlay.set_child(root)
        self.set_content(self.toast_overlay)

        self.refresh_library()
        if initial_setup and Path(initial_setup).is_file():
            self._load_setup_file(Path(initial_setup))

    def toast(self, msg: str):
        self.toast_overlay.add_toast(Adw.Toast.new(msg))

    def _open_welcome(self, *_):
        welcome_bin = core.BIN_DIR / "welcome"
        if welcome_bin.exists():
            subprocess.Popen([str(welcome_bin)])
        else:
            self.toast("Install the Gaming module (cachyos-gaming-meta) to run Windows games.")

    # ------------------------------------------------------------------ Install Page
    def _build_install_page(self) -> Gtk.Widget:
        scroll = Gtk.ScrolledWindow(vexpand=True)
        clamp = Adw.Clamp(maximum_size=680, margin_top=16, margin_bottom=24, margin_start=16, margin_end=16)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        # 1. Source selection
        g_src = Adw.PreferencesGroup(
            title="1. Choose Repack Installer",
            description="Supports FitGirl Repack, DODI Repack, and standard Windows setup.exe installers.",
        )
        self.setup_row = Adw.ActionRow(
            title="setup.exe",
            subtitle="No installer selected yet",
        )
        btn_box = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        pick_btn = Gtk.Button(label="Browse setup.exe")
        pick_btn.add_css_class("suggested-action")
        pick_btn.connect("clicked", self._on_browse_setup)
        import_btn = Gtk.Button(label="Import .exe")
        import_btn.set_tooltip_text("Already extracted/installed game? Skip setup.exe and create launcher directly")
        import_btn.connect("clicked", self._on_import_existing_exe)
        btn_box.append(pick_btn)
        btn_box.append(import_btn)
        self.setup_row.add_suffix(btn_box)
        g_src.add(self.setup_row)
        box.append(g_src)

        # Repack detection card (hidden until setup.exe selected)
        self.repack_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        self.repack_card.add_css_class("repack-card")
        top_line = Gtk.Box(spacing=8)
        self.repack_badge = Gtk.Label(label="Repack")
        self.repack_badge.add_css_class("repack-badge")
        self.repack_hint_title = Gtk.Label(label="Auto-configured for Wine installation", xalign=0)
        self.repack_hint_title.add_css_class("heading")
        top_line.append(self.repack_badge)
        top_line.append(self.repack_hint_title)
        self.repack_card.append(top_line)
        self.repack_tips_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.repack_card.append(self.repack_tips_box)
        box.append(self.repack_card)

        # 2. Game details
        g_meta = Adw.PreferencesGroup(title="2. Game &amp; Terminal Command")
        self.name_entry = Adw.EntryRow(title="Game Name")
        self.name_entry.connect("changed", self._on_name_changed)
        g_meta.add(self.name_entry)

        self.cmd_entry = Adw.EntryRow(title="Terminal Command (added to ~/.local/bin)")
        self.cmd_entry.connect("changed", self._on_cmd_changed)
        g_meta.add(self.cmd_entry)

        self.cmd_status = Gtk.Label(xalign=0, margin_start=4)
        g_meta.add(self.cmd_status)

        self.dir_entry = Adw.EntryRow(title="Install Folder", text=str(core.GAMES_ROOT))
        dir_btn = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Choose folder")
        dir_btn.add_css_class("flat")
        dir_btn.connect("clicked", self._on_browse_install_dir)
        self.dir_entry.add_suffix(dir_btn)
        g_meta.add(self.dir_entry)

        self.prefill_switch = Adw.SwitchRow(
            title="Pre-fill install path in setup.exe",
            subtitle="Passes /DIR=Z:\\... to FitGirl and DODI (Inno Setup) so files land in this folder",
            active=True,
        )
        g_meta.add(self.prefill_switch)
        box.append(g_meta)

        # 3. Runtime & Enishi options
        g_rt = Adw.PreferencesGroup(
            title="3. Runtime &amp; Enishi Gaming Integration",
            description="Applied automatically to the generated terminal command and app-grid shortcut.",
        )
        rt_labels = Gtk.StringList.new([r.label for r in self.runtimes] or ["System Wine"])
        self.rt_combo = Adw.ComboRow(title="Game Runtime", model=rt_labels)
        g_rt.add(self.rt_combo)

        self.game_id_entry = Adw.EntryRow(title="Steam AppID (optional, for umu protonfixes)")
        g_rt.add(self.game_id_entry)

        fps_adj = Gtk.Adjustment(value=0, lower=0, upper=360, step_increment=5, page_increment=15)
        self.fps_spin = Adw.SpinRow(
            title="Default FPS Cap",
            subtitle="0 = uncapped (always overridable via FPS=60 yourgame)",
            adjustment=fps_adj,
        )
        g_rt.add(self.fps_spin)

        self.ws_switch = Adw.SwitchRow(
            title="Open Gaming Workspace Automatically",
            subtitle="Switches Hyprland to the dedicated gaming workspace on launch",
            active=True,
        )
        g_rt.add(self.ws_switch)

        self.gm_switch = Adw.SwitchRow(
            title="Turn On Gaming Mode Automatically",
            subtitle="Runs gaming-mode on --auto while playing and restores on exit",
            active=True,
        )
        g_rt.add(self.gm_switch)

        self.nv_switch = Adw.SwitchRow(
            title="NVIDIA Hybrid GPU Offload",
            subtitle="Auto-detected from your hardware; includes persistent shader cache",
            active=core.detect_hybrid_nvidia(),
        )
        g_rt.add(self.nv_switch)

        self.hud_switch = Adw.SwitchRow(
            title="Enable MangoHud by Default",
            subtitle="Show FPS and temperatures (can always be toggled with HUD=1 yourgame)",
            active=False,
        )
        g_rt.add(self.hud_switch)
        box.append(g_rt)

        # 4. Run Setup controls
        run_bar = Gtk.Box(spacing=10, halign=Gtk.Align.END)
        self.stop_btn = Gtk.Button(label="Stop Setup", visible=False)
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.connect("clicked", self._on_stop_setup)

        self.skip_to_finish_btn = Gtk.Button(label="Setup Done → Pick Game .exe", visible=False)
        self.skip_to_finish_btn.connect("clicked", self._scan_and_show_finish)

        self.run_btn = Gtk.Button(label="Run setup.exe")
        self.run_btn.add_css_class("suggested-action")
        self.run_btn.add_css_class("pill")
        self.run_btn.set_sensitive(False)
        self.run_btn.connect("clicked", self._on_run_setup)

        run_bar.append(self.stop_btn)
        run_bar.append(self.skip_to_finish_btn)
        run_bar.append(self.run_btn)
        box.append(run_bar)

        # Status + live log expander
        self.status_box = Gtk.Box(spacing=10, visible=False)
        self.spinner = Gtk.Spinner()
        self.status_label = Gtk.Label(xalign=0, hexpand=True, wrap=True)
        self.status_box.append(self.spinner)
        self.status_box.append(self.status_label)
        box.append(self.status_box)

        self.log_expander = Gtk.Expander(label="Installer Output Log", visible=False)
        self.log_buf = Gtk.TextBuffer()
        log_view = Gtk.TextView(buffer=self.log_buf, editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        log_view.add_css_class("log-view")
        log_scroll = Gtk.ScrolledWindow(min_content_height=140, max_content_height=220)
        log_scroll.set_child(log_view)
        self.log_expander.set_child(log_scroll)
        box.append(self.log_expander)

        # 5. Finish & Create Launcher card (shown after setup finishes or when importing .exe)
        self.finish_group = Adw.PreferencesGroup(
            title="4. Finish &amp; Create Launcher",
            description="Confirm the detected game executable to add the terminal command and app shortcut.",
            visible=False,
        )
        self.exe_combo = Adw.ComboRow(title="Detected Game Executable")
        self.finish_group.add(self.exe_combo)

        exe_actions = Gtk.Box(spacing=8, margin_top=10, halign=Gtk.Align.END)
        rescan_btn = Gtk.Button(label="Rescan")
        rescan_btn.connect("clicked", self._scan_and_show_finish)
        browse_final_btn = Gtk.Button(label="Browse .exe…")
        browse_final_btn.connect("clicked", self._on_browse_final_exe)
        self.finish_btn = Gtk.Button(label="Finish & Add Command to PATH")
        self.finish_btn.add_css_class("suggested-action")
        self.finish_btn.add_css_class("pill")
        self.finish_btn.connect("clicked", self._on_finish_create_launcher)
        exe_actions.append(rescan_btn)
        exe_actions.append(browse_final_btn)
        exe_actions.append(self.finish_btn)
        self.finish_group.add(exe_actions)
        box.append(self.finish_group)

        clamp.set_child(box)
        scroll.set_child(clamp)
        return scroll

    # ------------------------------------------------------------------ Library Page
    def _build_library_page(self) -> Gtk.Widget:
        self.lib_stack = Gtk.Stack(vexpand=True)

        empty = Adw.StatusPage(
            icon_name="input-gaming-symbolic",
            title="No Games Configured Yet",
            description="Install a FitGirl or DODI repack from the Install tab — Enishi will configure Wine/Proton and create a terminal command for you.",
        )
        go_btn = Gtk.Button(label="Install a Game", halign=Gtk.Align.CENTER)
        go_btn.add_css_class("suggested-action")
        go_btn.add_css_class("pill")
        go_btn.connect("clicked", lambda *_: self.view_stack.set_visible_child_name("install"))
        empty.set_child(go_btn)
        self.lib_stack.add_named(empty, "empty")

        scroll = Gtk.ScrolledWindow(vexpand=True)
        clamp = Adw.Clamp(maximum_size=680, margin_top=16, margin_bottom=24, margin_start=16, margin_end=16)
        self.lib_group = Adw.PreferencesGroup(
            title="Installed Games",
            description="Launch from here, from your app grid (SUPER+Z), or by typing the command in any terminal.",
        )
        clamp.set_child(self.lib_group)
        scroll.set_child(clamp)
        self.lib_stack.add_named(scroll, "list")
        self._lib_rows: List[Gtk.Widget] = []

        return self.lib_stack

    def refresh_library(self):
        for r in self._lib_rows:
            self.lib_group.remove(r)
        self._lib_rows.clear()

        entries = core.load_registry()
        if not entries:
            self.lib_stack.set_visible_child_name("empty")
            return

        self.lib_stack.set_visible_child_name("list")
        for entry in entries:
            fps_txt = f"{entry.fps_cap} FPS" if entry.fps_cap > 0 else "Uncapped"
            rt_txt = "Proton/umu" if entry.runner == "umu-run" else "Wine"
            row = Adw.ActionRow(
                title=entry.name,
                subtitle=f"Terminal: {entry.cmd}  ·  {rt_txt}  ·  {fps_txt}",
            )
            row.add_prefix(Gtk.Image.new_from_icon_name("input-gaming-symbolic"))

            actions = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
            play_btn = Gtk.Button(label="Play")
            play_btn.add_css_class("suggested-action")
            play_btn.connect("clicked", lambda _b, e=entry: self._launch_game(e))

            cfg_btn = Gtk.Button(icon_name="emblem-system-symbolic", tooltip_text="Settings & Tools")
            cfg_btn.add_css_class("flat")
            cfg_btn.connect("clicked", lambda _b, e=entry: GameConfigDialog(self, e).present())

            del_btn = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Remove Game")
            del_btn.add_css_class("flat")
            del_btn.connect("clicked", lambda _b, e=entry: self._confirm_remove(e))

            actions.append(play_btn)
            actions.append(cfg_btn)
            actions.append(del_btn)
            row.add_suffix(actions)
            self.lib_group.add(row)
            self._lib_rows.append(row)

    def _launch_game(self, entry: core.GameEntry):
        bin_path = core.BIN_DIR / entry.cmd
        if not bin_path.exists():
            core.write_game_launcher(entry)
        try:
            subprocess.Popen([str(bin_path)], start_new_session=True)
            self.toast(f"Launching {entry.name}…")
        except OSError as e:
            self.toast(f"Failed to launch {entry.name}: {e}")

    def _confirm_remove(self, entry: core.GameEntry):
        dlg = Adw.Window(
            title=f"Remove {entry.name}?",
            transient_for=self,
            modal=True,
            default_width=400,
        )
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        root.append(Gtk.Label(label=f"Remove '{entry.name}'?", xalign=0, css_classes=["title-3"]))
        root.append(
            Gtk.Label(
                label=f"This removes the `{entry.cmd}` terminal command and app-grid shortcut.",
                xalign=0,
                wrap=True,
            )
        )
        del_files = Gtk.CheckButton(label=f"Also delete game files in {entry.game_dir}")
        root.append(del_files)

        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=6)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: dlg.close())
        remove = Gtk.Button(label="Remove")
        remove.add_css_class("destructive-action")

        def do_rm(*_):
            core.delete_game(entry.cmd, delete_files=del_files.get_active())
            self.refresh_library()
            self.toast(f"Removed `{entry.cmd}`")
            dlg.close()

        remove.connect("clicked", do_rm)
        btns.append(cancel)
        btns.append(remove)
        root.append(btns)
        dlg.set_content(root)
        dlg.present()

    # ------------------------------------------------------------------ Setup Handlers
    def _on_browse_setup(self, *_):
        dlg = Gtk.FileDialog(title="Select Game setup.exe")
        flt = Gtk.FileFilter()
        flt.set_name("Windows Installers (*.exe)")
        flt.add_pattern("*.exe")
        flt.add_pattern("*.EXE")
        flts = Gio.ListStore.new(Gtk.FileFilter)
        flts.append(flt)
        dlg.set_filters(flts)
        dl_dir = core.HOME / "Downloads"
        if dl_dir.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(dl_dir)))

        def done(d, res):
            try:
                f = d.open_finish(res)
                if f and f.get_path():
                    self._load_setup_file(Path(f.get_path()))
            except GLib.Error:
                pass

        dlg.open(self, None, done)

    def _on_import_existing_exe(self, *_):
        dlg = Gtk.FileDialog(title="Select Installed Game .exe")
        flt = Gtk.FileFilter()
        flt.set_name("Windows Executables (*.exe)")
        flt.add_pattern("*.exe")
        flt.add_pattern("*.EXE")
        flts = Gio.ListStore.new(Gtk.FileFilter)
        flts.append(flt)
        dlg.set_filters(flts)
        if core.GAMES_ROOT.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(core.GAMES_ROOT)))

        def done(d, res):
            try:
                f = d.open_finish(res)
                if f and f.get_path():
                    exe = Path(f.get_path())
                    self.selected_setup = None
                    self.repack_info = None
                    self.repack_card.set_visible(False)
                    self.setup_row.set_subtitle(f"Imported: {exe}")
                    guess = core.clean_game_name(exe.parent.name if exe.parent.name.lower() != "bin" else exe.parent.parent.name)
                    self.name_entry.set_text(guess)
                    self.cmd_entry.set_text(core.make_cmd_slug(guess))
                    self.dir_entry.set_text(str(exe.parent))
                    self.manual_exe = exe
                    self.detected_exes = [exe]
                    self.exe_combo.set_model(Gtk.StringList.new([str(exe)]))
                    self.exe_combo.set_selected(0)
                    self.finish_group.set_visible(True)
                    self.toast("Game .exe selected — review settings and click Finish.")
            except GLib.Error:
                pass

        dlg.open(self, None, done)

    def _load_setup_file(self, path: Path):
        self.selected_setup = path
        self.manual_exe = None
        self.finish_group.set_visible(False)
        info = core.detect_repack(path)
        self.repack_info = info

        self.setup_row.set_subtitle(str(path))
        self.repack_badge.set_label(info.label)
        self.repack_hint_title.set_label(
            "Tailored Wine installer profile ready" if info.kind in {"fitgirl", "dodi"} else "Standard Wine installer profile ready"
        )

        # Rebuild tips list
        child = self.repack_tips_box.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.repack_tips_box.remove(child)
            child = nxt
        for tip in info.tips:
            lbl = Gtk.Label(label=f"• {tip}", xalign=0, wrap=True)
            lbl.add_css_class("dim-label")
            self.repack_tips_box.append(lbl)
        self.repack_card.set_visible(True)

        self.name_entry.set_text(info.suggested_name)
        self.cmd_entry.set_text(info.suggested_cmd)
        safe_folder = "".join(c for c in info.suggested_name if c.isalnum() or c in " -_").strip() or info.suggested_cmd
        self.dir_entry.set_text(str(core.GAMES_ROOT / safe_folder))
        self.prefill_switch.set_active(info.is_inno)
        self._update_run_sensitivity()

    def _on_name_changed(self, *_):
        if not self.cmd_entry.get_text().strip():
            self.cmd_entry.set_text(core.make_cmd_slug(self.name_entry.get_text()))

    def _on_cmd_changed(self, *_):
        cmd = self.cmd_entry.get_text().strip()
        err = core.validate_cmd_name(cmd)
        self.cmd_status.remove_css_class("error-text")
        self.cmd_status.remove_css_class("ok-text")
        if err:
            self.cmd_status.set_label(err)
            self.cmd_status.add_css_class("error-text")
        else:
            self.cmd_status.set_label(f"Will create: ~/.local/bin/{cmd}  (available directly in terminal)")
            self.cmd_status.add_css_class("ok-text")
        self._update_run_sensitivity()

    def _update_run_sensitivity(self):
        has_wine, _ = core.has_gaming_runtime()
        cmd_ok = core.validate_cmd_name(self.cmd_entry.get_text().strip()) is None
        self.run_btn.set_sensitive(
            bool(has_wine and self.selected_setup and cmd_ok and self.installer_proc is None)
        )

    def _on_browse_install_dir(self, *_):
        dlg = Gtk.FileDialog(title="Choose Game Install Folder")
        if core.GAMES_ROOT.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(core.GAMES_ROOT)))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
                if f and f.get_path():
                    self.dir_entry.set_text(f.get_path())
            except GLib.Error:
                pass

        dlg.select_folder(self, None, done)

    def _append_log(self, text: str):
        end = self.log_buf.get_end_iter()
        self.log_buf.insert(end, text)

    def _on_run_setup(self, *_):
        if not self.selected_setup:
            return
        cmd_name = self.cmd_entry.get_text().strip()
        err = core.validate_cmd_name(cmd_name)
        if err:
            self.toast(err)
            return

        game_dir = Path(self.dir_entry.get_text().strip() or str(core.GAMES_ROOT / cmd_name))
        # Use a dedicated Wine installer prefix so Proton/umu gets a clean prefix at game_dir/prefix
        setup_prefix = game_dir / "prefix-setup"
        install_target = core.prepare_game_dirs(game_dir, setup_prefix)
        repack_kind = self.repack_info.kind if self.repack_info else "generic"

        self.before_snapshot = core.snapshot_executables([game_dir, setup_prefix / "drive_c"])
        self.log_buf.set_text("")
        self.log_expander.set_visible(True)
        self.finish_group.set_visible(False)
        self.status_box.set_visible(True)
        self.spinner.start()
        self.status_label.set_label("Preparing 64-bit Wine installer prefix and launching setup.exe…")
        self.stop_btn.set_visible(True)
        self.skip_to_finish_btn.set_visible(True)
        self.run_btn.set_sensitive(False)

        env = core.build_installer_env(setup_prefix, repack_kind)
        installer_cmd = core.build_installer_command(
            self.selected_setup,
            install_target,
            repack_kind,
            prefill_dir=self.prefill_switch.get_active(),
        )

        def worker():
            GLib.idle_add(self._append_log, f"[enishi] Installer WINEPREFIX={setup_prefix}\n")
            GLib.idle_add(self._append_log, f"[enishi] Install target={install_target}\n")
            GLib.idle_add(self._append_log, f"[enishi] Running: {' '.join(shlex.quote(a) for a in installer_cmd)}\n\n")

            # Initialize prefix cleanly if drive_c doesn't exist yet
            if not (setup_prefix / "drive_c").is_dir():
                GLib.idle_add(self.status_label.set_label, "Initializing Wine prefix (first time only)…")
                try:
                    subprocess.run(
                        ["wineboot", "-u"],
                        env=env,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=90,
                    )
                except Exception as exc:
                    GLib.idle_add(self._append_log, f"[enishi] wineboot note: {exc}\n")

            GLib.idle_add(
                self.status_label.set_label,
                f"Running {self.selected_setup.name} — complete the installer window, then Enishi will auto-detect the game.",
            )

            try:
                proc = subprocess.Popen(
                    installer_cmd,
                    cwd=str(self.selected_setup.parent),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                )
                self.installer_proc = proc
                assert proc.stdout is not None
                for line in proc.stdout:
                    GLib.idle_add(self._append_log, line)
                rc = proc.wait()
            except Exception as exc:
                rc = -1
                GLib.idle_add(self._append_log, f"\n[enishi] Error launching installer: {exc}\n")
            finally:
                self.installer_proc = None

            GLib.idle_add(self._on_setup_finished, rc)

        threading.Thread(target=worker, daemon=True).start()

    def _on_stop_setup(self, *_):
        if self.installer_proc and self.installer_proc.poll() is None:
            self.installer_proc.terminate()
        game_dir = Path(self.dir_entry.get_text().strip() or str(core.GAMES_ROOT))
        core.kill_prefix_processes(game_dir / "prefix-setup")
        self.toast("Stopped installer process.")

    def _on_setup_finished(self, rc: int):
        self.spinner.stop()
        self.stop_btn.set_visible(False)
        self._update_run_sensitivity()
        if rc == 0:
            self.status_label.set_label("Setup finished! Pick the detected game .exe below to create your launcher.")
        else:
            self.status_label.set_label(
                f"Setup exited (code {rc}). If the game finished installing, pick its .exe below."
            )
        self._scan_and_show_finish()

    def _scan_and_show_finish(self, *_):
        game_dir = Path(self.dir_entry.get_text().strip() or str(core.GAMES_ROOT))
        setup_prefix = game_dir / "prefix-setup"
        game_name = self.name_entry.get_text().strip() or self.cmd_entry.get_text().strip()

        found = core.find_game_executables(game_dir, setup_prefix, game_name, before_snapshot=self.before_snapshot)
        if not found:
            # Fallback scan without snapshot filter (in case user re-ran setup or installed elsewhere inside game_dir)
            found = core.find_game_executables(game_dir, setup_prefix, game_name, before_snapshot=None)

        # Auto-fill Steam AppID if found in tenoke.ini / steam_appid.txt / steam_emu.ini
        if not self.game_id_entry.get_text().strip():
            detected_id = core.detect_steam_appid(game_dir)
            if detected_id:
                self.game_id_entry.set_text(detected_id)

        self.detected_exes = found
        if found:
            labels = []
            for p in found:
                try:
                    labels.append(str(p.relative_to(game_dir)))
                except ValueError:
                    labels.append(str(p))
            self.exe_combo.set_model(Gtk.StringList.new(labels))
            self.exe_combo.set_selected(0)
        else:
            self.exe_combo.set_model(Gtk.StringList.new(["No .exe auto-detected — click 'Browse .exe…'"]))
            self.exe_combo.set_selected(0)

        self.finish_group.set_visible(True)

    def _on_browse_final_exe(self, *_):
        dlg = Gtk.FileDialog(title="Select Installed Game .exe")
        flt = Gtk.FileFilter()
        flt.set_name("Windows Executables (*.exe)")
        flt.add_pattern("*.exe")
        flt.add_pattern("*.EXE")
        flts = Gio.ListStore.new(Gtk.FileFilter)
        flts.append(flt)
        dlg.set_filters(flts)
        game_dir = Path(self.dir_entry.get_text().strip() or str(core.GAMES_ROOT))
        if game_dir.is_dir():
            dlg.set_initial_folder(Gio.File.new_for_path(str(game_dir)))

        def done(d, res):
            try:
                f = d.open_finish(res)
                if f and f.get_path():
                    exe = Path(f.get_path())
                    self.manual_exe = exe
                    self.detected_exes = [exe] + [p for p in self.detected_exes if p != exe]
                    self.exe_combo.set_model(Gtk.StringList.new([str(p) for p in self.detected_exes]))
                    self.exe_combo.set_selected(0)
            except GLib.Error:
                pass

        dlg.open(self, None, done)

    def _on_finish_create_launcher(self, *_):
        cmd_name = self.cmd_entry.get_text().strip()
        err = core.validate_cmd_name(cmd_name)
        if err:
            self.toast(err)
            return

        if not self.detected_exes:
            self.toast("Please select the game .exe first.")
            return
        idx = self.exe_combo.get_selected()
        if idx < 0 or idx >= len(self.detected_exes):
            self.toast("Please select a valid game .exe.")
            return
        exe_path = self.detected_exes[idx]

        game_dir = Path(self.dir_entry.get_text().strip() or str(exe_path.parent))
        setup_prefix = game_dir / "prefix-setup"
        # Keep setup_prefix only if the game actually installed inside its drive_c;
        # otherwise give Proton/umu a fresh, clean prefix at game_dir/prefix!
        try:
            exe_path.resolve().relative_to(setup_prefix.resolve())
            prefix_dir = setup_prefix
        except ValueError:
            prefix_dir = game_dir / "prefix"
            prefix_dir.mkdir(parents=True, exist_ok=True)

        rt_idx = self.rt_combo.get_selected()
        rt = self.runtimes[rt_idx] if 0 <= rt_idx < len(self.runtimes) else None
        gid = self.game_id_entry.get_text().strip() or "umu-default"

        entry = core.GameEntry(
            cmd=cmd_name,
            name=self.name_entry.get_text().strip() or cmd_name,
            repack_kind=self.repack_info.kind if self.repack_info else "generic",
            game_dir=str(game_dir),
            prefix_dir=str(prefix_dir),
            exe_path=str(exe_path),
            runner=rt.runner if rt else "wine",
            proton_path=rt.proton_path if rt else "",
            game_id=gid,
            fps_cap=int(self.fps_spin.get_value()),
            mangohud=self.hud_switch.get_active(),
            nvidia_offload=self.nv_switch.get_active(),
            gaming_mode=self.gm_switch.get_active(),
            gaming_workspace=self.ws_switch.get_active(),
        )
        core.upsert_game(entry)
        self.refresh_library()
        self.view_stack.set_visible_child_name("library")
        self.toast(f"Ready! Run `{cmd_name}` in terminal or launch from Library / App Grid.")


class GameSetupApp(Adw.Application):
    def __init__(self, initial_setup: Optional[str] = None):
        super().__init__(application_id="dev.local.GameSetup", flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.initial_setup = initial_setup

    def do_activate(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        win = GameSetupWindow(self, initial_setup=self.initial_setup)
        win.present()


def main():
    initial = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None
    app = GameSetupApp(initial_setup=initial)
    sys.exit(app.run([]))


if __name__ == "__main__":
    main()
