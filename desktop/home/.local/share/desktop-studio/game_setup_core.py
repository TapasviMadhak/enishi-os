#!/usr/bin/env python3
"""Core backend for Enishi OS Game Setup (FitGirl, DODI, and generic Windows setup.exe).

Handles:
- Repack detection (FitGirl / DODI / generic Inno Setup / Windows installer)
- Tailored Wine environment for running setup.exe without decompression hangs
- Pre/post-install filesystem snapshotting & smart game .exe discovery
- Proton / umu-run / Wine runtime discovery and hybrid NVIDIA GPU offload detection
- Generating ~/.local/bin/<cmd> launchers (with Hyprland gaming workspace + gaming-mode --auto)
- Generating ~/.local/share/applications/enishi-game-<cmd>.desktop entries
- Persistent game library registry in ~/.local/share/enishi-games/games.json
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HOME = Path.home()
BIN_DIR = HOME / ".local/bin"
APPS_DIR = HOME / ".local/share/applications"
GAMES_ROOT = HOME / "Games"
REGISTRY_DIR = HOME / ".local/share/enishi-games"
REGISTRY_FILE = REGISTRY_DIR / "games.json"
ENISHI_GPU_STATE = HOME / ".local/state/enishi/gpu"

# Common non-game executables to exclude or heavily penalize when scanning installed files
IGNORE_EXE_PATTERNS = (
    r"^unins\d*\.exe$",
    r"^uninstall.*\.exe$",
    r"^setup.*\.exe$",
    r"^redist.*\.exe$",
    r"^vc_?redist.*\.exe$",
    r"^vcredist.*\.exe$",
    r"^dxsetup\.exe$",
    r"^dxwebsetup\.exe$",
    r"^dotnet.*\.exe$",
    r"^ndp\d+.*\.exe$",
    r"^oalinst\.exe$",
    r"^physx.*\.exe$",
    r"^ue\d*prereq.*\.exe$",
    r"^quicksfv\.exe$",
    r"^verify.*\.exe$",
    r"^crash.*handler.*\.exe$",
    r"^unitycrashhandler.*\.exe$",
    r"^bs_ndp.*\.exe$",
    r"^7z\.exe$",
    r"^7za\.exe$",
    r"^isdone.*\.exe$",
    r"^cls-.*\.exe$",
    r"^xtool\.exe$",
    r"^srep\.exe$",
    r"^lolz.*\.exe$",
    r"^rz\.exe$",
    r"^oo2reck\.exe$",
    r"^hdiffz\.exe$",
    r"^language.*\.exe$",
    r"^register.*\.exe$",
    r"^activation.*\.exe$",
    r"^eac_?setup.*\.exe$",
    r"^easyanticheat.*\.exe$",
    r"^battleye.*\.exe$",
    r"^beservice.*\.exe$",
    r"^ubisoftconnect.*\.exe$",
    r"^upc\.exe$",
    r"^epicwebhelper\.exe$",
    r"^cefprocess.*\.exe$",
    r"^webhelper.*\.exe$",
    r"^subprocess.*\.exe$",
)
IGNORE_EXE_RE = re.compile("|".join(IGNORE_EXE_PATTERNS), re.IGNORECASE)

IGNORE_DIR_PARTS = {
    "_redist",
    "redist",
    "_commonredist",
    "directx",
    "vcredist",
    "dotnet",
    "__installer",
    "support",
    "md5",
    "windows",
    "programdata",
    "temp",
    "windows nt",
    "internet explorer",
    "windows media player",
}

STRIP_NAME_PATTERNS = [
    r"\[.*?fitgirl.*?\]",
    r"\(.*?fitgirl.*?\)",
    r"\[.*?dodi.*?\]",
    r"\(.*?dodi.*?\)",
    r"\bfitgirl\s*repack\b",
    r"\bdodi\s*repack\b",
    r"\brepack\b",
    r"\bmultilingual\b",
    r"\bmulti\d+\b",
    r"\bbuild\s*\d+\b",
    r"\bv?\d+\.\d+(?:\.\d+)*\b",
    r"\+\s*(?:all\s*)?dlcs?",
    r"\bcomplete\s+edition\b",
    r"\bgoty\b",
    r"\bdeluxe\s+edition\b",
    r"\bdefinitive\s+edition\b",
    r"\bultimate\s+edition\b",
    r"\bportable\b",
    r"\bpre-?installed\b",
]


@dataclass
class RepackInfo:
    kind: str  # "fitgirl" | "dodi" | "generic"
    label: str
    suggested_name: str
    suggested_cmd: str
    tips: List[str] = field(default_factory=list)
    is_inno: bool = True


@dataclass
class RuntimeOption:
    id: str          # "umu:<proton_path>" or "wine"
    label: str
    runner: str      # "umu-run" or "wine"
    proton_path: str # path to proton dir if umu-run, else ""


@dataclass
class GameEntry:
    cmd: str
    name: str
    repack_kind: str
    game_dir: str
    prefix_dir: str
    exe_path: str
    runner: str = "umu-run"
    proton_path: str = ""
    game_id: str = "umu-default"
    fps_cap: int = 0
    mangohud: bool = False
    nvidia_offload: bool = False
    gaming_mode: bool = True
    gaming_workspace: bool = True
    launch_args: str = ""
    extra_env: Dict[str, str] = field(default_factory=dict)


def has_gaming_runtime() -> Tuple[bool, bool]:
    """Return (has_wine, has_umu)."""
    return bool(shutil.which("wine")), bool(shutil.which("umu-run"))


def detect_hybrid_nvidia() -> bool:
    """Match enishi-firstrun GPU detection: true on dual-GPU NVIDIA hybrid laptops."""
    try:
        if ENISHI_GPU_STATE.is_file():
            val = ENISHI_GPU_STATE.read_text().strip()
            if val == "hybrid-nvidia":
                return True
            if val:
                return False
    except OSError:
        pass

    vendors = set()
    pci = Path("/sys/bus/pci/devices")
    if pci.is_dir():
        for dev in pci.iterdir():
            try:
                cls = (dev / "class").read_text().strip()
                if cls.startswith("0x03"):
                    vendors.add((dev / "vendor").read_text().strip().lower())
            except OSError:
                continue
    return "0x10de" in vendors and len(vendors) >= 2


def discover_runtimes() -> List[RuntimeOption]:
    """Discover available Proton installations (for umu-run) plus system Wine."""
    options: List[RuntimeOption] = []
    seen: set[str] = set()
    has_umu = bool(shutil.which("umu-run"))

    if has_umu:
        search_dirs = [
            Path("/usr/share/steam/compatibilitytools.d"),
            HOME / ".local/share/Steam/compatibilitytools.d",
            HOME / ".steam/root/compatibilitytools.d",
            HOME / ".steam/steam/compatibilitytools.d",
            HOME / ".local/share/Steam/steamapps/common",
        ]
        found: List[Path] = []
        for base in search_dirs:
            if not base.is_dir():
                continue
            for child in sorted(base.iterdir()):
                if not child.is_dir():
                    continue
                if (child / "proton").is_file():
                    resolved = str(child.resolve())
                    if resolved not in seen:
                        seen.add(resolved)
                        found.append(child)

        # Prioritize proton-cachyos-slr, then proton-cachyos, then GE-Proton, then others
        def rank(p: Path) -> Tuple[int, str]:
            n = p.name.lower()
            if "proton-cachyos-slr" in n:
                return (0, n)
            if "proton-cachyos" in n:
                return (1, n)
            if "ge-proton" in n:
                return (2, n)
            if "experimental" in n:
                return (3, n)
            return (4, n)

        for p in sorted(found, key=rank):
            options.append(
                RuntimeOption(
                    id=f"umu:{p}",
                    label=f"Proton ({p.name}) via umu-run",
                    runner="umu-run",
                    proton_path=str(p),
                )
            )
        if not options:
            options.append(
                RuntimeOption(
                    id="umu:GE-Proton",
                    label="GE-Proton (auto-download via umu-run)",
                    runner="umu-run",
                    proton_path="GE-Proton",
                )
            )

    if shutil.which("wine"):
        options.append(
            RuntimeOption(
                id="wine",
                label="System Wine",
                runner="wine",
                proton_path="",
            )
        )

    return options


def clean_game_name(raw: str) -> str:
    """Turn a repack folder name into a clean human-readable game title."""
    name = raw
    for pat in STRIP_NAME_PATTERNS:
        name = re.sub(pat, " ", name, flags=re.IGNORECASE)
    name = re.sub(r"[\[\]\(\)\{\}]", " ", name)
    name = re.sub(r"[._]+", " ", name)
    name = re.sub(r"\s*-\s*$", "", name)
    name = re.sub(r"\s+", " ", name).strip(" -_")
    return name or "My Game"


def make_cmd_slug(name: str) -> str:
    """Generate a clean terminal command name (e.g. 'Watch Dogs' -> 'watchdogs')."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    # Prefer compact single-word style if short (like 'watchdogs'), otherwise hyphenated
    compact = re.sub(r"[^a-z0-9]+", "", name.lower())
    if compact and len(compact) <= 14:
        slug = compact
    slug = re.sub(r"-+", "-", slug).strip("-")
    if not slug or not slug[0].isalnum():
        slug = "game"
    return slug[:32]


def validate_cmd_name(cmd: str) -> Optional[str]:
    """Return an error string if cmd is invalid or shadows a system binary, else None."""
    if not cmd:
        return "Command name cannot be empty."
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", cmd):
        return "Use lowercase letters, numbers, '-' or '_' (starting with a letter or number)."
    existing = shutil.which(cmd)
    if existing:
        existing_path = Path(existing).resolve()
        if existing_path.parent != BIN_DIR.resolve():
            return f"'{cmd}' already exists as a system command ({existing}). Pick another name."
    return None


def detect_repack(setup_exe: str | Path) -> RepackInfo:
    """Inspect setup.exe and its surrounding folder to identify FitGirl, DODI, or generic."""
    exe = Path(setup_exe)
    folder = exe.parent
    names_lower: List[str] = []
    try:
        names_lower = [p.name.lower() for p in folder.iterdir()]
    except OSError:
        pass

    joined = " ".join(names_lower) + " " + folder.name.lower() + " " + exe.name.lower()

    is_fitgirl = (
        any(n.startswith("fg-") and n.endswith(".bin") for n in names_lower)
        or "fitgirl" in joined
        or any("verify bin files before installation" in n for n in names_lower)
    )
    is_dodi = (
        any(n.endswith(".doi") for n in names_lower)
        or "dodi" in joined
        or any(n.startswith("data") and n.endswith(".doi") for n in names_lower)
    )

    folder_label = folder.name
    if folder_label.lower() in {"downloads", "setup", "installer", "disc1", "dvd1", "game"}:
        folder_label = exe.stem
    suggested_name = clean_game_name(folder_label)
    suggested_cmd = make_cmd_slug(suggested_name)

    if is_fitgirl:
        return RepackInfo(
            kind="fitgirl",
            label="FitGirl Repack",
            suggested_name=suggested_name,
            suggested_cmd=suggested_cmd,
            tips=[
                "Check 'Limit installer to 2 GB of RAM' if you have 16 GB RAM or less.",
                "Uncheck 'Update DirectX' and 'Install Visual C++' — Proton/umu handles these automatically and avoids hangs at 99%.",
                "Enishi runs setup in a clean 64-bit prefix and blocks duplicate Wine desktop shortcuts.",
            ],
            is_inno=True,
        )
    if is_dodi:
        return RepackInfo(
            kind="dodi",
            label="DODI Repack",
            suggested_name=suggested_name,
            suggested_cmd=suggested_cmd,
            tips=[
                "Press the Up Arrow key (↑) on the DODI splash screen to enter the installer.",
                "Uncheck optional DirectX / VC++ redistributables at the end if offered — Proton/umu handles them.",
                "Enishi runs setup in a clean 64-bit prefix and blocks duplicate Wine desktop shortcuts.",
            ],
            is_inno=True,
        )
    return RepackInfo(
        kind="generic",
        label="Windows Game Installer",
        suggested_name=suggested_name,
        suggested_cmd=suggested_cmd,
        tips=[
            "Install into the suggested folder so Enishi can automatically find the game executable.",
            "After setup finishes, Enishi will detect the game .exe and create your terminal & app-grid launcher.",
        ],
        is_inno=False,
    )


def wine_path_from_linux(path: Path) -> str:
    """Convert an absolute Linux path into a Wine Z:\\ path."""
    return "Z:" + str(path.resolve()).replace("/", "\\")


def detect_steam_appid(game_dir: Path) -> Optional[str]:
    """Scan installed game files for a Steam AppID (steam_appid.txt, tenoke.ini, steam_emu.ini, etc.)."""
    targets = {
        "steam_appid.txt",
        "tenoke.ini",
        "steam_emu.ini",
        "codex.ini",
        "rune.ini",
        "flt.ini",
        "goldberg_appid.txt",
    }
    if not game_dir.is_dir():
        return None
    for dirpath, dirnames, filenames in os.walk(game_dir):
        dirnames[:] = [d for d in dirnames if d.lower() not in {"prefix", "prefix-setup", "dosdevices"}]
        for fn in filenames:
            low = fn.lower()
            if low not in targets:
                continue
            p = Path(dirpath) / fn
            try:
                text = p.read_text(errors="ignore")[:8192]
            except OSError:
                continue
            if low.endswith(".txt"):
                m = re.search(r"\b(\d{4,8})\b", text)
                if m:
                    return m.group(1)
            else:
                m = re.search(r"^\s*(?:AppId|id)\s*=\s*(\d{4,8})\b", text, flags=re.IGNORECASE | re.MULTILINE)
                if m:
                    return m.group(1)
    return None


def prepare_game_dirs(game_dir: Path, prefix_dir: Path) -> Path:
    """Create game directory, install target directory, and Wine prefix directory."""
    install_target = game_dir / "game"
    game_dir.mkdir(parents=True, exist_ok=True)
    install_target.mkdir(parents=True, exist_ok=True)
    prefix_dir.mkdir(parents=True, exist_ok=True)
    return install_target


def build_installer_env(prefix_dir: Path, repack_kind: str, safe_sync: bool = False) -> Dict[str, str]:
    """Build a fast, reliable Wine environment for FitGirl / DODI / Windows setup.exe."""
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix_dir)
    env["WINEARCH"] = "win64"
    # Skip Mono & Gecko prompts and stop winemenubuilder from creating duplicate Wine .desktop files
    env["WINEDLLOVERRIDES"] = "mscoree,mshtml=;winemenubuilder.exe=d"
    # Silence verbose Wine debug logging (big speedup during extraction)
    env["WINEDEBUG"] = "-all"
    # Allow 32-bit Inno Setup decompression helpers to address >2GB safely
    env["WINE_LARGE_ADDRESS_AWARE"] = "1"
    if safe_sync:
        # Optional fallback for rare repacks that deadlock under esync/fsync
        env["WINEESYNC"] = "0"
        env["WINEFSYNC"] = "0"
    if repack_kind in {"fitgirl", "dodi"}:
        env.setdefault("SDL_AUDIODRIVER", "pulseaudio")
    return env


def kill_prefix_processes(prefix_dir: Path) -> None:
    """Cleanly terminate all Wine processes (including Inno Setup setup.tmp) inside a prefix."""
    ws = shutil.which("wineserver")
    if not ws:
        return
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix_dir)
    subprocess.run([ws, "-k"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_installer_command(
    setup_exe: Path,
    install_target: Path,
    repack_kind: str,
    prefill_dir: bool = True,
) -> List[str]:
    """Build the command line to run setup.exe under Wine."""
    wine_bin = shutil.which("wine") or "wine"
    cmd = [wine_bin, str(setup_exe)]
    if prefill_dir and repack_kind in {"fitgirl", "dodi"}:
        # Both FitGirl and DODI use Inno Setup, which respects /DIR=... as the default install path
        cmd.append(f"/DIR={wine_path_from_linux(install_target)}")
    return cmd


def snapshot_executables(roots: List[Path]) -> set[str]:
    """Record existing .exe paths before running setup.exe so we can spot newly installed ones."""
    found: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            # Prune huge Windows system folders inside prefix
            rel_parts = {p.lower() for p in Path(dirpath).parts}
            if "windows" in rel_parts and "drive_c" in rel_parts:
                dirnames[:] = []
                continue
            for fn in filenames:
                if fn.lower().endswith(".exe"):
                    found.add(str(Path(dirpath) / fn))
    return found


def find_game_executables(
    game_dir: Path,
    prefix_dir: Path,
    game_name: str,
    before_snapshot: Optional[set[str]] = None,
) -> List[Path]:
    """Scan installed files and return candidate game .exe paths, best match first."""
    roots = [game_dir / "game", game_dir, prefix_dir / "drive_c"]
    seen: set[str] = set()
    scored: List[Tuple[float, Path]] = []

    name_tokens = [
        t for t in re.split(r"[^a-z0-9]+", game_name.lower()) if len(t) >= 3
    ]

    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            pdir = Path(dirpath)
            low_parts = [p.lower() for p in pdir.parts]

            # Never recurse into prefix/drive_c/windows or prefix/dosdevices
            if "dosdevices" in low_parts:
                dirnames[:] = []
                continue
            if "drive_c" in low_parts and "windows" in low_parts:
                dirnames[:] = []
                continue

            # Skip obvious redistributable folders
            dirnames[:] = [d for d in dirnames if d.lower() not in IGNORE_DIR_PARTS]

            for fn in filenames:
                if not fn.lower().endswith(".exe"):
                    continue
                full = pdir / fn
                key = str(full.resolve()) if full.exists() else str(full)
                if key in seen:
                    continue
                seen.add(key)

                if before_snapshot and str(full) in before_snapshot:
                    continue
                if IGNORE_EXE_RE.match(fn):
                    continue

                try:
                    size_mb = full.stat().st_size / (1024 * 1024)
                except OSError:
                    size_mb = 0.0

                score = 0.0
                # Prefer executables inside game_dir/game or game_dir (outside prefix)
                try:
                    full.relative_to(game_dir / "game")
                    score += 35.0
                except ValueError:
                    try:
                        full.relative_to(prefix_dir / "drive_c")
                        score += 10.0
                    except ValueError:
                        score += 20.0

                # Reward matching tokens from the game name
                stem = full.stem.lower()
                for tok in name_tokens:
                    if tok in stem:
                        score += 25.0

                # Reward standard game binary locations (bin/, Binaries/Win64/, etc.)
                parent_low = pdir.name.lower()
                if parent_low in {"bin", "win64", "x64", "binaries", "ship"}:
                    score += 12.0
                if "win64-shipping" in stem:
                    score += 20.0

                # Penalize launchers/config tools slightly when a main binary exists
                if any(w in stem for w in ("launcher", "config", "settings", "benchmark", "editor", "server")):
                    score -= 12.0

                # Larger binaries are usually the actual game executable (capped bonus)
                score += min(size_mb * 1.5, 30.0)

                scored.append((score, full))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [p for _, p in scored]


def generate_launch_script(entry: GameEntry) -> str:
    """Generate the ~/.local/bin/<cmd> bash script for launching a game on Enishi OS."""
    env_var_prefix = re.sub(r"[^A-Z0-9]+", "_", entry.cmd.upper()).strip("_") or "GAME"
    exe = Path(entry.exe_path)
    work_dir = exe.parent
    log_path = Path(entry.game_dir) / "game.log"

    lines = [
        "#!/usr/bin/env bash",
        f"# Launch {entry.name} via {entry.runner} (managed by Enishi Game Setup)",
        f"G={shlex.quote(entry.game_dir)}",
        f"export WINEPREFIX={shlex.quote(entry.prefix_dir)}",
    ]

    if entry.runner == "umu-run":
        game_id = entry.game_id.strip() or "umu-default"
        if game_id.isdigit():
            game_id = f"umu-{game_id}"
        lines.append(f"export GAMEID={shlex.quote(game_id)}")
        if entry.proton_path:
            lines.append(f"export PROTONPATH={shlex.quote(entry.proton_path)}")

    # FPS cap (0 = uncapped). Applies to both DX9-11 (DXVK) and DX12 (VKD3D-Proton)
    lines.append(
        f'# FPS cap (0 = uncapped). Override with: FPS=60 {entry.cmd}'
    )
    lines.append(
        f'FPS_CAP="${{FPS:-${{{env_var_prefix}_FPS:-{int(entry.fps_cap)}}}}}"'
    )
    lines.append(
        '[ "${FPS_CAP:-0}" -gt 0 ] 2>/dev/null && export DXVK_FRAME_RATE="$FPS_CAP" VKD3D_FRAME_RATE="$FPS_CAP"'
    )

    if entry.nvidia_offload:
        lines.append(
            "export __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only __GLX_VENDOR_LIBRARY_NAME=nvidia"
        )
        lines.append(
            "export __GL_SHADER_DISK_CACHE=1 __GL_SHADER_DISK_CACHE_SKIP_CLEANUP=1"
        )

    hud_default = "1" if entry.mangohud else "0"
    lines.append(f"# Performance overlay: HUD=1 {entry.cmd}")
    lines.append(
        f'[ "${{HUD:-${{{env_var_prefix}_HUD:-{hud_default}}}}}" = 1 ] && '
        'export MANGOHUD=1 MANGOHUD_CONFIG="fps,frametime,cpu_temp,cpu_mhz,gpu_temp,vram,ram,position=top-left"'
    )

    for k, v in entry.extra_env.items():
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
            lines.append(f"export {k}={shlex.quote(str(v))}")

    if entry.gaming_workspace:
        lines.append(
            'command -v hyprctl >/dev/null 2>&1 && '
            'hyprctl dispatch \'hl.dsp.focus({ workspace = "name:gaming" })\' >/dev/null 2>&1 || true'
        )

    if entry.gaming_mode:
        lines.append('if [ -x "$HOME/.local/bin/gaming-mode" ]; then')
        lines.append('    "$HOME/.local/bin/gaming-mode" on --auto')
        lines.append('    trap \'"$HOME/.local/bin/gaming-mode" off --auto\' EXIT')
        lines.append("fi")

    lines.append(f"cd {shlex.quote(str(work_dir))}")
    extra_args_str = ""
    if entry.launch_args.strip():
        extra_args_str = " " + " ".join(shlex.quote(a) for a in shlex.split(entry.launch_args))
    if entry.runner == "umu-run":
        lines.append(f'umu-run {shlex.quote(str(exe))}{extra_args_str} "$@" > {shlex.quote(str(log_path))} 2>&1')
    else:
        lines.append(f'wine {shlex.quote(str(exe))}{extra_args_str} "$@" > {shlex.quote(str(log_path))} 2>&1')

    return "\n".join(lines) + "\n"


def write_game_launcher(entry: GameEntry) -> Tuple[Path, Path]:
    """Write ~/.local/bin/<cmd> and ~/.local/share/applications/enishi-game-<cmd>.desktop."""
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    APPS_DIR.mkdir(parents=True, exist_ok=True)

    bin_path = BIN_DIR / entry.cmd
    bin_path.write_text(generate_launch_script(entry))
    bin_path.chmod(bin_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    desktop_path = APPS_DIR / f"enishi-game-{entry.cmd}.desktop"
    desktop_content = "\n".join(
        [
            "[Desktop Entry]",
            f"Name={entry.name}",
            f"Comment=Launch {entry.name} (Enishi Game Setup)",
            f"Exec={bin_path}",
            "Icon=input-gaming",
            "Terminal=false",
            "Type=Application",
            "Categories=Game;",
            f"Keywords={entry.cmd};game;enishi;wine;proton;",
            "",
        ]
    )
    desktop_path.write_text(desktop_content)
    return bin_path, desktop_path


def remove_game_launcher(cmd: str) -> None:
    """Remove generated bin script and .desktop file for a game."""
    for p in (BIN_DIR / cmd, APPS_DIR / f"enishi-game-{cmd}.desktop"):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def load_registry() -> List[GameEntry]:
    """Load saved games from ~/.local/share/enishi-games/games.json."""
    if not REGISTRY_FILE.is_file():
        return []
    try:
        raw = json.loads(REGISTRY_FILE.read_text())
        entries: List[GameEntry] = []
        for item in raw:
            if isinstance(item, dict) and item.get("cmd") and item.get("exe_path"):
                entries.append(
                    GameEntry(
                        cmd=item["cmd"],
                        name=item.get("name", item["cmd"]),
                        repack_kind=item.get("repack_kind", "generic"),
                        game_dir=item.get("game_dir", str(Path(item["exe_path"]).parent)),
                        prefix_dir=item.get("prefix_dir", ""),
                        exe_path=item["exe_path"],
                        runner=item.get("runner", "umu-run"),
                        proton_path=item.get("proton_path", ""),
                        game_id=item.get("game_id", "umu-default"),
                        fps_cap=int(item.get("fps_cap", 0)),
                        mangohud=bool(item.get("mangohud", False)),
                        nvidia_offload=bool(item.get("nvidia_offload", False)),
                        gaming_mode=bool(item.get("gaming_mode", True)),
                        gaming_workspace=bool(item.get("gaming_workspace", True)),
                        launch_args=str(item.get("launch_args", "")),
                        extra_env=dict(item.get("extra_env", {})),
                    )
                )
        return entries
    except (OSError, ValueError, TypeError):
        return []


def save_registry(entries: List[GameEntry]) -> None:
    """Persist game entries atomically to ~/.local/share/enishi-games/games.json."""
    REGISTRY_DIR.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps([asdict(e) for e in entries], indent=2) + "\n")
    tmp.replace(REGISTRY_FILE)


def upsert_game(entry: GameEntry) -> List[GameEntry]:
    """Save or update a game in the registry and regenerate its launcher & .desktop file."""
    entries = [e for e in load_registry() if e.cmd != entry.cmd]
    entries.append(entry)
    entries.sort(key=lambda e: e.name.lower())
    save_registry(entries)
    write_game_launcher(entry)
    return entries


def delete_game(cmd: str, delete_files: bool = False) -> List[GameEntry]:
    """Remove a game from the registry and delete its launcher (and optionally game files)."""
    entries = load_registry()
    target = next((e for e in entries if e.cmd == cmd), None)
    remaining = [e for e in entries if e.cmd != cmd]
    save_registry(remaining)
    remove_game_launcher(cmd)
    if delete_files and target and target.game_dir:
        gdir = Path(target.game_dir).resolve()
        # Safety check: only recursively delete inside ~/Games/
        try:
            gdir.relative_to(GAMES_ROOT.resolve())
            if gdir != GAMES_ROOT.resolve() and gdir.is_dir():
                shutil.rmtree(gdir, ignore_errors=True)
        except ValueError:
            pass
    return remaining


def run_winetricks_in_terminal(entry: GameEntry, verbs: str = "") -> Optional[subprocess.Popen]:
    """Open a kitty terminal to run winetricks for this game's prefix."""
    wt = shutil.which("winetricks")
    if not wt:
        return None
    cmd = (
        f"WINEPREFIX={shlex.quote(entry.prefix_dir)} "
        f"winetricks {verbs}; "
        "echo; read -rp 'Press Enter to close. '"
    )
    return subprocess.Popen(
        ["kitty", "--class", "enishi-modules", "--title", f"Winetricks — {entry.name}", "bash", "-c", cmd]
    )
