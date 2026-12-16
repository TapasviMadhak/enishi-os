#!/usr/bin/env python3
"""desktopctl — appearance backend (themes, bar styles, workspace styles).

  desktopctl theme <name>        color theme (dynamic = from wallpaper)
  desktopctl bar <style>         bar style
  desktopctl ws <style>          workspace number style
  desktopctl feature [<module> on|off]   show / hide a bar feature (no args: list)
  desktopctl font bar|term|ui <key>      bar+notifications+launcher+lock font / terminal font / app font
  desktopctl fonts               fonts as json (installed or not)
  desktopctl lock [layout]       rebuild the lock screen (center, side, kanji, card, minimal)
  desktopctl greeter             sync current theme, font & wallpaper to the login screen (noctalia-greeter)
  desktopctl colors [image]      regenerate colors (called by the wallpaper backend)
  desktopctl build               rebuild waybar config from current settings
  desktopctl reload              reload all themed apps
  desktopctl list themes|bars|ws
  desktopctl get                 print current settings (json)
"""
import colorsys
import json
import os
import shutil
import subprocess
import sys
import tempfile

HOME = os.path.expanduser("~")
CONF = os.path.join(HOME, ".config/desktop-studio/appearance.json")
WALL_CONF = os.path.join(HOME, ".config/wallpaper-engine/settings.json")
STATE = os.path.join(HOME, ".cache/wallpaper_path")
CACHE = os.path.join(HOME, ".cache/desktop-studio")
WAYBAR = os.path.join(HOME, ".config/waybar")
BIN = os.path.join(HOME, ".local/bin")
LOGO_SRC = "/usr/share/icons/cachyos.svg"
LOGO = os.path.join(CACHE, "logo.png")
c = chr

DEFAULTS = {"theme": "dynamic", "bar": "islands", "workspaces": "kanji", "workspace_count": 5}

# --------------------------------------------------------------------------- themes
# bg, low (darker), s1, s2, s3 (raised surfaces), fg, dim, muted, border, accent, accent2, accent3, red
THEMES = {
    "dynamic":     {"label": "Dynamic — from wallpaper"},
    "ryoku-red":   {"label": "Red August (ink & bone)", "wall": "ink",
                    "bg": "#000000", "low": "#070707", "s1": "#101010", "s2": "#181818", "s3": "#242424",
                    "fg": "#ece4d4", "dim": "#bdb4a3", "muted": "#6d675e", "border": "#2b2926",
                    "accent": "#e0483e", "accent2": "#ece4d4", "accent3": "#c9a66b", "red": "#ff5f56"},
    "sumi":        {"label": "Sumi (monochrome ink)", "wall": "ink",
                    "bg": "#050505", "low": "#000000", "s1": "#111111", "s2": "#1a1a1a", "s3": "#262626",
                    "fg": "#e8e2d6", "dim": "#b4aea2", "muted": "#6a665f", "border": "#2a2a2a",
                    "accent": "#e8e2d6", "accent2": "#a39e94", "accent3": "#d0c8b8", "red": "#d9534f"},
    "catppuccin":  {"label": "Catppuccin Mocha", "wall": "catppuccin",
                    "bg": "#1e1e2e", "low": "#181825", "s1": "#313244", "s2": "#45475a", "s3": "#585b70",
                    "fg": "#cdd6f4", "dim": "#bac2de", "muted": "#7f849c", "border": "#45475a",
                    "accent": "#cba6f7", "accent2": "#89b4fa", "accent3": "#f5c2e7", "red": "#f38ba8"},
    "tokyonight":  {"label": "Tokyo Night", "wall": "tokyonight",
                    "bg": "#1a1b26", "low": "#16161e", "s1": "#24283b", "s2": "#292e42", "s3": "#414868",
                    "fg": "#c0caf5", "dim": "#a9b1d6", "muted": "#565f89", "border": "#3b4261",
                    "accent": "#7aa2f7", "accent2": "#bb9af7", "accent3": "#7dcfff", "red": "#f7768e"},
    "gruvbox":     {"label": "Gruvbox Dark", "wall": "gruvbox",
                    "bg": "#282828", "low": "#1d2021", "s1": "#32302f", "s2": "#3c3836", "s3": "#504945",
                    "fg": "#ebdbb2", "dim": "#d5c4a1", "muted": "#928374", "border": "#504945",
                    "accent": "#fabd2f", "accent2": "#8ec07c", "accent3": "#fe8019", "red": "#fb4934"},
    "nord":        {"label": "Nord", "wall": "nord",
                    "bg": "#2e3440", "low": "#272c36", "s1": "#3b4252", "s2": "#434c5e", "s3": "#4c566a",
                    "fg": "#eceff4", "dim": "#d8dee9", "muted": "#7b88a1", "border": "#4c566a",
                    "accent": "#88c0d0", "accent2": "#81a1c1", "accent3": "#b48ead", "red": "#bf616a"},
    "rosepine":    {"label": "Rosé Pine", "wall": "rosepine",
                    "bg": "#191724", "low": "#12101a", "s1": "#1f1d2e", "s2": "#26233a", "s3": "#403d52",
                    "fg": "#e0def4", "dim": "#908caa", "muted": "#6e6a86", "border": "#403d52",
                    "accent": "#c4a7e7", "accent2": "#9ccfd8", "accent3": "#ebbcba", "red": "#eb6f92"},
    "everforest":  {"label": "Everforest", "wall": "everforest",
                    "bg": "#2d353b", "low": "#232a2e", "s1": "#343f44", "s2": "#3d484d", "s3": "#475258",
                    "fg": "#d3c6aa", "dim": "#9da9a0", "muted": "#859289", "border": "#475258",
                    "accent": "#a7c080", "accent2": "#83c092", "accent3": "#dbbc7f", "red": "#e67e80"},
    "kanagawa":    {"label": "Kanagawa", "wall": "ink",
                    "bg": "#1f1f28", "low": "#16161d", "s1": "#2a2a37", "s2": "#363646", "s3": "#54546d",
                    "fg": "#dcd7ba", "dim": "#c8c093", "muted": "#727169", "border": "#54546d",
                    "accent": "#7e9cd8", "accent2": "#957fb8", "accent3": "#ffa066", "red": "#ff5d62"},
    "dracula":     {"label": "Dracula", "wall": "dracula",
                    "bg": "#282a36", "low": "#21222c", "s1": "#343746", "s2": "#44475a", "s3": "#565970",
                    "fg": "#f8f8f2", "dim": "#d6d6d0", "muted": "#6272a4", "border": "#44475a",
                    "accent": "#bd93f9", "accent2": "#8be9fd", "accent3": "#ff79c6", "red": "#ff5555"},
    "onedark":     {"label": "One Dark",
                    "bg": "#282c34", "low": "#21252b", "s1": "#2c313a", "s2": "#353b45", "s3": "#3e4451",
                    "fg": "#abb2bf", "dim": "#9da5b4", "muted": "#5c6370", "border": "#3e4451",
                    "accent": "#61afef", "accent2": "#c678dd", "accent3": "#98c379", "red": "#e06c75"},
    "solarized":   {"label": "Solarized Dark",
                    "bg": "#002b36", "low": "#00212b", "s1": "#073642", "s2": "#0a4351", "s3": "#1c5260",
                    "fg": "#eee8d5", "dim": "#93a1a1", "muted": "#657b83", "border": "#164b58",
                    "accent": "#268bd2", "accent2": "#2aa198", "accent3": "#b58900", "red": "#dc322f"},
    "monokai":     {"label": "Monokai Pro",
                    "bg": "#2d2a2e", "low": "#221f22", "s1": "#363337", "s2": "#403e41", "s3": "#5b595c",
                    "fg": "#fcfcfa", "dim": "#c1c0c0", "muted": "#727072", "border": "#5b595c",
                    "accent": "#ffd866", "accent2": "#78dce8", "accent3": "#ab9df2", "red": "#ff6188"},
    "ayu":         {"label": "Ayu Dark",
                    "bg": "#0b0e14", "low": "#07090d", "s1": "#11151c", "s2": "#1a1f29", "s3": "#2d3640",
                    "fg": "#bfbdb6", "dim": "#acb6bf", "muted": "#565b66", "border": "#1e232b",
                    "accent": "#e6b450", "accent2": "#59c2ff", "accent3": "#aad94c", "red": "#f07178"},
    "carbonfox":   {"label": "Carbonfox",
                    "bg": "#161616", "low": "#0c0c0c", "s1": "#1f1f1f", "s2": "#2a2a2a", "s3": "#353535",
                    "fg": "#f2f4f8", "dim": "#b6b8bb", "muted": "#6e6f70", "border": "#2e2e2e",
                    "accent": "#78a9ff", "accent2": "#be95ff", "accent3": "#3ddbd9", "red": "#ee5396"},
    "githubdark":  {"label": "GitHub Dark",
                    "bg": "#0d1117", "low": "#010409", "s1": "#161b22", "s2": "#21262d", "s3": "#30363d",
                    "fg": "#e6edf3", "dim": "#c9d1d9", "muted": "#7d8590", "border": "#30363d",
                    "accent": "#58a6ff", "accent2": "#bc8cff", "accent3": "#3fb950", "red": "#f85149"},
    "materialocean": {"label": "Material Ocean",
                    "bg": "#0f111a", "low": "#090b10", "s1": "#1a1c25", "s2": "#232635", "s3": "#2f3344",
                    "fg": "#eeffff", "dim": "#a6accd", "muted": "#4b526d", "border": "#2f3344",
                    "accent": "#82aaff", "accent2": "#c792ea", "accent3": "#ffcb6b", "red": "#f07178"},
    "flexoki":     {"label": "Flexoki (warm paper-ink)",
                    "bg": "#100f0f", "low": "#0a0909", "s1": "#1c1b1a", "s2": "#282726", "s3": "#343331",
                    "fg": "#cecdc3", "dim": "#b7b5ac", "muted": "#6f6e69", "border": "#403e3c",
                    "accent": "#da702c", "accent2": "#4385be", "accent3": "#879a39", "red": "#d14d41"},
    "vesper":      {"label": "Vesper (black & peach)",
                    "bg": "#101010", "low": "#0a0a0a", "s1": "#161616", "s2": "#1c1c1c", "s3": "#282828",
                    "fg": "#ffffff", "dim": "#a0a0a0", "muted": "#505050", "border": "#232323",
                    "accent": "#ffc799", "accent2": "#99ffe4", "accent3": "#ffcfa8", "red": "#ff8080"},
    "obsidiangold": {"label": "Obsidian Gold",
                    "bg": "#0e0d14", "low": "#08070c", "s1": "#17151f", "s2": "#211e2b", "s3": "#2e2a3b",
                    "fg": "#ece6d6", "dim": "#c4bca8", "muted": "#6e6878", "border": "#2e2a3b",
                    "accent": "#d4af37", "accent2": "#9d8cf0", "accent3": "#e8c37a", "red": "#e5534b"},
    "sakura":      {"label": "Sakura (cherry blossom)",
                    "bg": "#1f1a1f", "low": "#171317", "s1": "#2a2229", "s2": "#352a33", "s3": "#463744",
                    "fg": "#f4e4ec", "dim": "#d4b8c6", "muted": "#8a7280", "border": "#463744",
                    "accent": "#ffa8c8", "accent2": "#f7c6d9", "accent3": "#a8d8b9", "red": "#ff6b8b"},
    "synthwave":   {"label": "Synthwave '84 (neon)",
                    "bg": "#262335", "low": "#1e1a2e", "s1": "#2a2139", "s2": "#34294f", "s3": "#463465",
                    "fg": "#f0eff1", "dim": "#c4c0d4", "muted": "#848bbd", "border": "#495495",
                    "accent": "#ff7edb", "accent2": "#36f9f6", "accent3": "#fede5d", "red": "#fe4450"},
    "cyberpunk":   {"label": "Cyberpunk (yellow neon)",
                    "bg": "#0a0a12", "low": "#050508", "s1": "#12121e", "s2": "#1c1c2c", "s3": "#2a2a40",
                    "fg": "#e0f7ff", "dim": "#9ab8c8", "muted": "#5a6a80", "border": "#2a2a40",
                    "accent": "#fcee0a", "accent2": "#00f0ff", "accent3": "#ff2a6d", "red": "#ff003c"},
    "matrix":      {"label": "Matrix (green code)",
                    "bg": "#000a03", "low": "#000000", "s1": "#03140a", "s2": "#082010", "s3": "#0f2e18",
                    "fg": "#b8ffc8", "dim": "#6fdc8c", "muted": "#3a7a4a", "border": "#0f3a1c",
                    "accent": "#00ff41", "accent2": "#39d353", "accent3": "#a3ff6f", "red": "#ff4f4f"},
}


# --------------------------------------------------------------------------- fonts
# key: (label, Nerd Font family, package, style note). The bar uses the "<family> Propo" variant when present.
NERD_FONTS = {
    "jetbrains":  ("JetBrains Mono", "JetBrainsMono Nerd Font", "ttf-jetbrains-mono-nerd", "clean, the default"),
    "geist":      ("Geist Mono", "GeistMono Nerd Font", "otf-geist-mono-nerd", "sharp, modern (Vercel)"),
    "fantasque":  ("Fantasque Sans", "FantasqueSansM Nerd Font", "ttf-fantasque-nerd", "playful, hand-drawn"),
    "meslo":      ("Meslo", "MesloLGS Nerd Font", "ttf-meslo-nerd", "classic macOS terminal look"),
    "firacode":   ("Fira Code", "FiraCode Nerd Font", "ttf-firacode-nerd", "popular, lots of ligatures"),
    "cascadia":   ("Cascadia Code", "CaskaydiaCove Nerd Font", "ttf-cascadia-code-nerd", "Windows Terminal font"),
    "iosevka":    ("Iosevka", "Iosevka Nerd Font", "ttf-iosevka-nerd", "narrow, fits a lot"),
    "victor":     ("Victor Mono", "VictorMono Nerd Font", "ttf-victor-mono-nerd", "thin, cursive italics"),
    "commit":     ("Commit Mono", "CommitMono Nerd Font", "otf-commit-mono-nerd", "neutral, very readable"),
    "martian":    ("Martian Mono", "MartianMono Nerd Font", "ttf-martian-mono-nerd", "wide, techy"),
    "zeroxproto": ("0xProto", "0xProto Nerd Font", "ttf-0xproto-nerd", "bold, distinctive"),
    "monaspace":  ("Monaspace Neon", "MonaspiceNe Nerd Font", "otf-monaspace-nerd", "GitHub's font"),
    "radon":      ("Monaspace Radon", "MonaspiceRn Nerd Font", "otf-monaspace-nerd", "handwriting style"),
    "spacemono":  ("Space Mono", "SpaceMono Nerd Font", "ttf-space-mono-nerd", "retro-futuristic"),
    "mononoki":   ("Mononoki", "Mononoki Nerd Font", "ttf-mononoki-nerd", "soft and round"),
    "comic":      ("Comic Shanns", "ComicShannsMono Nerd Font", "otf-comicshanns-nerd", "comic, fun"),
    "plexmono":   ("IBM Plex Mono", "BlexMono Nerd Font", "ttf-ibmplex-mono-nerd", "corporate, elegant"),
    "hack":       ("Hack", "Hack Nerd Font", "ttf-hack-nerd", "sturdy, no-nonsense"),
    "ubuntumono": ("Ubuntu", "Ubuntu Nerd Font", "ttf-ubuntu-nerd", "friendly, rounded"),
}
UI_FONTS = {
    "inter":    ("Inter", "Inter", "inter-font", "the default"),
    "adwaita":  ("Adwaita Sans", "Adwaita Sans", "adwaita-fonts", "GNOME's font"),
    "cantarell": ("Cantarell", "Cantarell", "cantarell-fonts", "soft, humanist"),
    "opensans": ("Open Sans", "Open Sans", "ttf-opensans", "neutral, friendly"),
    "noto":     ("Noto Sans", "Noto Sans", "noto-fonts", "Google's universal font"),
    "ubuntu":   ("Ubuntu", "Ubuntu", "ttf-ubuntu-font-family", "rounded, warm"),
    "roboto":   ("Roboto", "Roboto", "ttf-roboto", "Android look"),
    "plex":     ("IBM Plex Sans", "IBM Plex Sans", "ttf-ibm-plex", "crisp, professional"),
    "fira":     ("Fira Sans", "Fira Sans", "ttf-fira-sans", "Firefox OS look"),
    "geistui":  ("Geist Mono", "GeistMono Nerd Font Propo", "otf-geist-mono-nerd", "monospace everywhere"),
}
FONT_DEFAULTS = {"font": "jetbrains", "term_font": "jetbrains", "ui_font": "inter"}
_FAMILIES = None


def installed_families(refresh=False):
    global _FAMILIES
    if _FAMILIES is None or refresh:
        out = run("fc-list", ":", "family").stdout
        _FAMILIES = {f.strip() for line in out.splitlines() for f in line.split(",")}
    return _FAMILIES


def font_installed(family):
    return family in installed_families()


def bar_family(key):
    fam = NERD_FONTS.get(key, NERD_FONTS["jetbrains"])[1]
    if not font_installed(fam):
        fam = NERD_FONTS["jetbrains"][1]
    return fam + " Propo" if font_installed(fam + " Propo") else fam


def term_family(key):
    fam = NERD_FONTS.get(key, NERD_FONTS["jetbrains"])[1]
    return fam if font_installed(fam) else NERD_FONTS["jetbrains"][1]


def ui_family(key):
    fam = UI_FONTS.get(key, UI_FONTS["inter"])[1]
    return fam if font_installed(fam) else "Inter"


def current_fonts():
    """Resolved family names for the current settings (used by panel.py / launcher.py too)."""
    s = load()
    return {"bar": bar_family(s.get("font")), "term": term_family(s.get("term_font")),
            "ui": ui_family(s.get("ui_font"))}


def _sub_file(path, pattern, repl, flags=0):
    import re
    try:
        txt = open(path).read()
    except OSError:
        return
    new = re.sub(pattern, repl, txt, flags=flags)
    if new != txt:
        open(path, "w").write(new)


def apply_fonts():
    """Write the chosen fonts into every app that has its own font setting."""
    f = current_fonts()
    bar, term, ui = f["bar"], f["term"], f["ui"]
    icon = bar[:-6] if bar.endswith(" Propo") else bar   # plain family for apps that want it
    _sub_file(os.path.join(HOME, ".config/swaync/style.css"),
              r'^\* \{ font-family: "[^"]*"', f'* {{ font-family: "{icon}"', 8)
    _sub_file(os.path.join(HOME, ".config/rofi/config.rasi"),
              r'(^\s*font: )"[^"]*?( \d+(\.\d+)?)";', lambda m: f'{m.group(1)}"{icon}{m.group(2)}";', 8)
    _sub_file(os.path.join(HOME, ".config/kitty/kitty.conf"),
              r'^font_family .*$', f"font_family      {term}", 8)
    run("gsettings", "set", "org.gnome.desktop.interface", "font-name", f"{ui} 10")
    run("gsettings", "set", "org.gnome.desktop.interface", "monospace-font-name", f"{term} 10")
    os.makedirs(CACHE, exist_ok=True)
    json.dump({"bar": bar, "icon": icon, "term": term, "ui": ui}, open(os.path.join(CACHE, "fonts.json"), "w"))
    build_lock()             # the lock screen (and boot greeter) use the desktop font
    run("pkill", "-SIGUSR1", "-x", "kitty")        # kitty reloads its config
    run("swaync-client", "-rs")


def build_lock(layout=None):
    """Write hyprlock.conf from Appearance → Lock screen (see lockscreen.py)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lockscreen
    c = lockscreen.load()
    if layout:
        c["layout"] = layout
        lockscreen.save(c)
    lockscreen.build(c)


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(x * 255))):02x}" for x in rgb)


def mix(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def lighten(h, amt):
    r, g, b = _rgb(h)
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return _hex(colorsys.hls_to_rgb(hh, min(1, ll + amt), ss))


def palette_json(t):
    bg, fg = t["bg"], t["fg"]
    cols = {
        "background": bg, "on_background": fg, "surface": bg, "surface_dim": bg,
        "surface_bright": t["s3"], "surface_variant": t["s2"], "surface_tint": t["accent"],
        "surface_container_lowest": t["low"], "surface_container_low": mix(t["low"], t["s1"], .5),
        "surface_container": t["s1"], "surface_container_high": t["s2"], "surface_container_highest": t["s3"],
        "on_surface": fg, "on_surface_variant": t["dim"], "outline": t["muted"], "outline_variant": t["border"],
        "inverse_surface": fg, "inverse_on_surface": bg, "inverse_primary": mix(t["accent"], bg, .4),
        "shadow": "#000000", "scrim": "#000000", "source_color": t["accent"],
        "error": t["red"], "on_error": bg, "error_container": mix(t["red"], bg, .65), "on_error_container": lighten(t["red"], .15),
    }
    for role, key in (("primary", "accent"), ("secondary", "accent2"), ("tertiary", "accent3")):
        col = t[key]
        cols[role] = col
        cols[f"on_{role}"] = bg
        cols[f"{role}_container"] = mix(col, bg, .62)
        cols[f"on_{role}_container"] = lighten(col, .12)
        cols[f"{role}_fixed"] = lighten(col, .12)
        cols[f"{role}_fixed_dim"] = col
        cols[f"on_{role}_fixed"] = bg
        cols[f"on_{role}_fixed_variant"] = mix(col, bg, .6)
    return {"colors": {k: {m: {"color": v} for m in ("dark", "default", "light")} for k, v in cols.items()},
            "is_dark_mode": True, "mode": "dark"}


# --------------------------------------------------------------------------- settings
def load():
    s = dict(DEFAULTS)
    try:
        s.update(json.load(open(CONF)))
    except Exception:  # noqa: BLE001
        pass
    return s


def save(s):
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    json.dump(s, open(CONF, "w"), indent=2)


def wall_conf():
    try:
        return json.load(open(WALL_CONF))
    except Exception:  # noqa: BLE001
        return {}


def current_wallpaper():
    try:
        return open(STATE).read().strip()
    except OSError:
        return ""


def run(*cmd, **kw):
    return subprocess.run(list(cmd), capture_output=True, text=True, **kw)


# --------------------------------------------------------------------------- colors
def generate_colors(image=None):
    s = load()
    if s["theme"] == "dynamic" or s["theme"] not in THEMES:
        img = image or current_wallpaper()
        if not img:
            return
        wc = wall_conf()
        run("matugen", "image", img, "--mode", wc.get("mode", "dark"), "--type",
            wc.get("scheme", "scheme-tonal-spot"), "--source-color-index", "0", "-q")
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(palette_json(THEMES[s["theme"]]), f)
        run("matugen", "json", f.name, "-q")
        os.unlink(f.name)


def read_color(name):
    try:
        for line in open(os.path.join(WAYBAR, "colors.css")):
            if line.startswith(f"@define-color {name} "):
                return line.split()[2].rstrip(";")
    except OSError:
        pass
    return "#cccccc"


def make_logo():
    os.makedirs(CACHE, exist_ok=True)
    col = read_color("primary")
    run("magick", "-background", "none", "-density", "384", LOGO_SRC, "-resize", "64x64",
        "-fill", col, "-colorize", "100", LOGO)


def read_colors():
    cols = {}
    try:
        for line in open(os.path.join(WAYBAR, "colors.css")):
            if line.startswith("@define-color "):
                parts = line.split()
                if len(parts) >= 3:
                    cols[parts[1]] = parts[2].rstrip(";")
    except OSError:
        pass
    return cols


def sync_greeter():
    """Sync the active theme palette, font and lock-screen wallpaper into noctalia-greeter (boot login screen)."""
    if not (os.path.exists("/usr/bin/noctalia-greeter-apply-appearance")
            and os.path.exists("/usr/local/bin/desktop-admin")):
        return False
    cols = read_colors()
    if not cols.get("primary") or not cols.get("surface"):
        return False

    def col(key, fallback):
        v = cols.get(key, fallback)
        return v if v.startswith("#") and len(v) == 7 else fallback

    palette = {
        "primary": col("primary", "#e5383b"),
        "on_primary": col("on_primary", "#120b0e"),
        "secondary": col("secondary", "#c4b4b8"),
        "on_secondary": col("on_secondary", "#120b0e"),
        "tertiary": col("tertiary", "#f5b841"),
        "on_tertiary": col("on_tertiary", "#120b0e"),
        "error": col("error", "#e5534b"),
        "on_error": col("on_error", "#120b0e"),
        "surface": col("surface", "#120b0e"),
        "on_surface": col("on_surface", "#fff1dc"),
        "surface_variant": col("surface_container_high", col("surface_container", "#24161b")),
        "on_surface_variant": col("on_surface_variant", "#b4aea2"),
        "outline": col("outline", "#6a665f"),
        "shadow": col("shadow", "#000000"),
        "hover": col("primary_container", col("surface_container_highest", "#2e2024")),
        "on_hover": col("on_primary_container", col("on_surface", "#fff1dc")),
    }

    light = wall_conf().get("mode") == "light" and load()["theme"] == "dynamic"
    theme_mode = "light" if light else "dark"
    ui_font = current_fonts()["ui"].replace("\\", "\\\\").replace('"', '\\"')

    # Follow Appearance → Lock screen choices for background, blur and dim
    lock_conf = {}
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lockscreen
        lock_conf = lockscreen.load()
    except Exception:  # noqa: BLE001
        pass

    bg_mode = lock_conf.get("background", "wallpaper")
    blur_val = {"off": 0.0, "light": 0.15, "medium": 0.35, "strong": 0.60}.get(lock_conf.get("blur", "medium"), 0.35)
    try:
        dim = float(lock_conf.get("dim", 0.6))
    except (TypeError, ValueError):
        dim = 0.6
    tint_val = max(0.0, min(0.70, round(1.0 - dim, 2)))

    stage = tempfile.mkdtemp(prefix="enishi-greeter-", dir="/tmp")
    try:
        wall_block = ""
        if bg_mode == "color":
            wall_block = (
                "\n[appearance.wallpaper]\n"
                f'path = "color:{palette["surface"]}"\n'
                'fill_mode = "crop"\n'
            )
        else:
            src_img = ""
            if bg_mode == "image" and os.path.isfile(lock_conf.get("image", "")):
                src_img = lock_conf["image"]
            else:
                lockbg = os.path.join(HOME, ".cache/current_wallpaper")
                if os.path.isfile(lockbg) and os.path.getsize(lockbg) > 0:
                    src_img = lockbg
                else:
                    cw = current_wallpaper()
                    if cw and os.path.isfile(cw):
                        src_img = cw
            if src_img:
                staged_wall = os.path.join(stage, "wallpaper.png")
                if src_img.lower().endswith(".png") or src_img.endswith("current_wallpaper"):
                    shutil.copyfile(src_img, staged_wall)
                else:
                    r = run("magick", f"{src_img}[0]", "-resize", "1920x1080^", "-gravity", "center",
                            "-extent", "1920x1080", f"png:{staged_wall}")
                    if r.returncode != 0:
                        shutil.copyfile(src_img, staged_wall)
                if os.path.isfile(staged_wall) and os.path.getsize(staged_wall) > 0:
                    wall_block = (
                        "\n[appearance.wallpaper]\n"
                        'path = "/var/lib/noctalia-greeter/wallpaper.png"\n'
                        'fill_mode = "crop"\n'
                        f"blur = {blur_val:.2f}\n"
                        f"tint = {tint_val:.2f}\n"
                    )

        lines = [
            "[appearance]",
            'scheme = "Synced"',
            f'theme_mode = "{theme_mode}"',
            f'font_family = "{ui_font}"',
            "",
            "[appearance.palette]",
            *[f'{k} = "{v}"' for k, v in palette.items()],
        ]
        toml_text = "\n".join(lines) + "\n" + wall_block
        with open(os.path.join(stage, "sync.toml"), "w") as f:
            f.write(toml_text)

        res = run("sudo", "-n", "/usr/local/bin/desktop-admin", "greeter-sync", stage)
        return res.returncode == 0
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def reload_all(greeter=True):
    make_logo()
    run("hyprctl", "reload")
    run("swaync-client", "-rs")
    run("pkill", "-SIGUSR1", "kitty")
    light = wall_conf().get("mode") == "light" and load()["theme"] == "dynamic"
    run("gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-light" if light else "prefer-dark")
    run("gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", "adw-gtk3" if not light else "adw-gtk3-dark")
    run("gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", "adw-gtk3" if light else "adw-gtk3-dark")
    restart_waybar()
    if greeter:
        sync_greeter()


def restart_waybar():
    """Exactly one waybar: reload it in place if it is running, else start one (locked script)."""
    n = len(run("pgrep", "-x", "waybar").stdout.split())
    if n == 1:
        run("pkill", "-SIGUSR2", "-x", "waybar")  # full reload of config + css
    else:
        run(os.path.join(BIN, "bar-restart"))


# --------------------------------------------------------------------------- workspace styles
WS_STYLES = {
    "dots":    {"label": "Dots", "preview": f"{c(0xF111)} {c(0xF10C)} {c(0xF10C)}"},
    "numbers": {"label": "Numbers", "preview": "1 2 3", "glyphs": [str(i) for i in range(1, 10)] + ["10"]},
    "kanji":   {"label": "Kanji", "preview": "一 二 三", "glyphs": list("一二三四五六七八九十")},
    "greek":   {"label": "Greek", "preview": "α β γ", "glyphs": list("αβγδεζηθικ")},
    "roman":   {"label": "Roman", "preview": "I II III",
                "glyphs": ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]},
    "circled": {"label": "Circled", "preview": "① ② ③", "glyphs": [c(0x2460 + i) for i in range(10)]},
    "dashes":  {"label": "Dashes", "preview": "━━━ ━ ━"},
    "icons":   {"label": "Number + app icons", "preview": f"1 {c(0xF120)}  2 {c(0xF0AC)}",
                "glyphs": [str(i) for i in range(1, 10)] + ["10"]},
}

APP_ICONS = {
    "class<brave-browser>": c(0xF0AC), "class<firefox>": c(0xF269), "class<kitty>": c(0xF120),
    "class<Alacritty>": c(0xF120), "class<org.kde.dolphin>": c(0xF07B), "class<yazi>": c(0xF07B),
    "class<[Ss]potify>": c(0xF1BC), "class<[Aa]ntigravity>": c(0xF121), "class<code.*>": c(0xF121),
    "class<.*[Cc]laude.*>": c(0x2733), "class<io.missioncenter.MissionCenter>": c(0xF080),
    "class<btop>": c(0xF080), "class<org.gnome.TextEditor>": c(0xF15C), "class<mpv>": c(0xF144),
    "class<steam.*>": c(0xF1B6), "class<discord|vesktop>": c(0xF392), "class<org.telegram.*>": c(0xF2C6),
    "class<obsidian>": c(0xF1C9), "class<dev.local.*>": c(0xF013), "class<org.gnome.Calculator>": c(0xF1EC),
}


def workspaces_module(s, vertical=False):
    st = s["workspaces"] if s["workspaces"] in WS_STYLES else "dots"
    n = int(s.get("workspace_count", 5))
    m = {
        "persistent-workspaces": {"*": n},
        "on-scroll-up": "hyprctl dispatch 'hl.dsp.focus({ workspace = \"e-1\" })'",
        "on-scroll-down": "hyprctl dispatch 'hl.dsp.focus({ workspace = \"e+1\" })'",
        "on-click": "activate",
    }
    if st == "dots":
        m["format"] = "{icon}"
        m["format-icons"] = {"active": c(0xF111), "default": c(0xF10C), "empty": c(0xF10C)}
    elif st == "dashes":
        m["format"] = "{icon}"
        m["format-icons"] = {"active": "━━━" if not vertical else "┃", "default": "━", "empty": "─"}
    else:
        g = WS_STYLES[st]["glyphs"]
        m["format-icons"] = {str(i + 1): g[i] for i in range(10)}
        m["format-icons"]["default"] = "·"
        if st == "icons" and not vertical:
            m["format"] = "{icon}{windows}"
            m["format-window-separator"] = " "
            m["window-rewrite-default"] = " " + c(0xF2D0)
            m["window-rewrite"] = {k: " " + v for k, v in APP_ICONS.items()}
        else:
            m["format"] = "{icon}"
    return m


# --------------------------------------------------------------------------- waybar modules
def modules(s, vertical=False):
    P = BIN + "/"
    panel = P + "panel "
    return {
        "image#logo": {"path": LOGO, "size": 18, "tooltip": False,
                       "on-click": P + "launcher",
                       "on-click-right": P + "appearance",
                       "on-click-middle": P + "wallpaper-engine"},
        "hyprland/workspaces": workspaces_module(s, vertical),
        "hyprland/window": {"format": "{title}", "max-length": 30, "separate-outputs": True,
                            "rewrite": {"": "Desktop"}, "icon": True, "icon-size": 14},
        "clock": {"format": (c(0xF017) + "  {:%H:%M}") if not vertical else "{:%H\n%M}",
                  "tooltip-format": "Click: calendar", "on-click": panel + "calendar"},
        "clock#date": {"format": "{:%a %d %b}", "tooltip": False, "on-click": panel + "calendar"},
        "custom/weather": {"exec": P + "weather", "return-type": "json", "interval": 900,
                           "tooltip": True, "on-click": panel + "calendar",
                           "on-click-right": "xdg-open https://wttr.in"},
        "mpris": {"format": "{player_icon}  {title}", "format-paused": "{status_icon}  {title}",
                  "player-icons": {"default": c(0xF04B), "spotify": c(0xF1BC), "brave": c(0xF0AC)},
                  "status-icons": {"paused": c(0xF04C)}, "max-length": 26,
                  "on-click": panel + "media", "on-click-middle": "playerctl play-pause",
                  "on-click-right": "playerctl play-pause", "on-scroll-up": "playerctl next",
                  "on-scroll-down": "playerctl previous",
                  "tooltip-format": "{title}\n{artist} · {album}\n\nClick: player controls · Right-click: play/pause · Scroll: next/previous"},
        "tray": {"icon-size": 15, "spacing": 9},
        "idle_inhibitor": {"format": "{icon}", "format-icons": {"activated": c(0xF0F4), "deactivated": c(0xF06CA)},
                           "tooltip-format-activated": "Caffeine ON: screen stays awake\nClick to turn off",
                           "tooltip-format-deactivated": "Caffeine off\nClick to keep the screen awake"},
        "custom/nightlight": {"exec": P + "nightlight status", "return-type": "json", "interval": "once",
                              "signal": 9, "on-click": P + "nightlight toggle"},
        "custom/recorder": {"exec": P + "recorder status", "return-type": "json", "interval": "once",
                            "signal": 10, "on-click": P + "recorder toggle",
                            "on-click-right": P + "recorder toggle region"},
        "custom/updates": {"exec": P + "updates", "return-type": "json", "interval": 1800,
                           "signal": 11, "on-click": "uwsm app -- kitty --class updates -e " + P + "updates run"},
        "power-profiles-daemon": {"format": "{icon}", "tooltip-format": "Power profile: {profile}",
                                  "format-icons": {"default": c(0xF0E7), "performance": c(0xF0E7),
                                                   "balanced": c(0xF24E), "power-saver": c(0xF06C)}},
        "custom/perfmode": {"exec": P + "gaming-mode bar", "return-type": "json", "interval": 30, "signal": 12,
                            "on-click": P + "settings-app performance", "on-click-right": P + "gaming-mode toggle"},
        "privacy": {"icon-size": 13, "icon-spacing": 6, "transition-duration": 250},
        "group/system": {"orientation": "inherit", "modules": ["cpu", "memory", "temperature"]},
        "cpu": {"format": c(0xF4BC) + " {usage}%", "interval": 3, "on-click": panel + "system",
                "tooltip-format": "CPU {usage}%\n\nClick: system monitor and top apps"},
        "memory": {"format": c(0xF035B) + " {percentage}%", "interval": 5, "on-click": panel + "system",
                   "tooltip-format": "{used:0.1f} / {total:0.1f} GiB\n\nClick: system monitor and top apps"},
        "temperature": {"hwmon-path-abs": "/sys/devices/platform/coretemp.0/hwmon", "input-filename": "temp1_input",
                        "critical-threshold": 85, "format": c(0xF2C9) + " {temperatureC}°",
                        "on-click": panel + "system", "tooltip-format": "CPU {temperatureC}°C\n\nClick: system monitor"},
        "group/time": {"orientation": "inherit", "modules": ["clock", "custom/weather"]},
        "group/status": {"orientation": "inherit", "modules": ["pulseaudio", "backlight", "network", "bluetooth", "battery"]},
        "pulseaudio": {"format": "{icon} {volume}%" if not vertical else "{icon}", "format-muted": c(0xF075F),
                       "format-icons": {"headphone": c(0xF025), "headset": c(0xF025), "default": [c(0xF026), c(0xF027), c(0xF028)]},
                       "scroll-step": 5, "max-volume": max_volume(), "on-click": panel + "audio",
                       "on-click-right": "swayosd-client --output-volume mute-toggle",
                       "tooltip-format": "{desc}: {volume}%\n\nClick: sound panel · Right-click: mute · Scroll: volume"},
        "backlight": {"format": "{icon} {percent}%" if not vertical else "{icon}", "format-icons": [c(0xF00DE), c(0xF00DF), c(0xF00E0)],
                      "on-scroll-up": "swayosd-client --brightness raise", "on-scroll-down": "swayosd-client --brightness lower"},
        "network": {"format-wifi": "{icon}", "format-icons": [c(x) for x in (0xF092F, 0xF091F, 0xF0922, 0xF0925, 0xF0928)],
                    "format-ethernet": c(0xF0200), "format-disconnected": c(0xF092E),
                    "tooltip-format-wifi": "{essid} ({signalStrength}%)\n{ipaddr}\n\nClick: Wi-Fi networks",
                    "tooltip-format-ethernet": "Wired: {ipaddr}\n\nClick: networks",
                    "tooltip-format-disconnected": "Not connected\n\nClick: Wi-Fi networks", "on-click": panel + "network"},
        "bluetooth": {"format": c(0xF293), "format-disabled": c(0xF00B2), "format-off": c(0xF00B2),
                      "format-connected": c(0xF293) + (" {num_connections}" if not vertical else ""),
                      "format-connected-battery": c(0xF293) + (" {device_battery_percentage}%" if not vertical else ""),
                      "tooltip-format": "Bluetooth {status}\n\nClick: devices · Right-click: Blueman",
                      "tooltip-format-connected": "{device_enumerate}\n\nClick: devices · Right-click: Blueman",
                      "tooltip-format-enumerate-connected": "{device_alias}",
                      "tooltip-format-enumerate-connected-battery": "{device_alias} — {device_battery_percentage}%",
                      "on-click": panel + "bluetooth", "on-click-right": "uwsm app -- blueman-manager"},
        "battery": {"states": {"warning": 25, "critical": 12},
                    "format": "{icon} {capacity}%" if not vertical else "{icon}",
                    "format-charging": c(0xF0084) + (" {capacity}%" if not vertical else ""),
                    "format-plugged": c(0xF06A5) + (" {capacity}%" if not vertical else ""),
                    "format-icons": [c(x) for x in (0xF007A, 0xF007C, 0xF007E, 0xF0080, 0xF0079)],
                    "tooltip-format": "{capacity}%, {timeTo}\n{power:.1f} W\n\nClick: system monitor", "on-click": panel + "system"},
        "custom/notification": {"tooltip": False, "format": "{icon}", "return-type": "json", "escape": True,
                                "format-icons": notif_icons(), "exec-if": "which swaync-client",
                                "exec": "swaync-client -swb", "on-click": "swaync-client -t -sw",
                                "on-click-right": "swaync-client -d -sw"},
        "custom/power": {"format": c(0xF011), "tooltip-format": "Power menu", "tooltip": True, "on-click": "pkill -x rofi || " + P + "powermenu"},
    }


def notif_icons():
    bell, bellx, dot = c(0xF0F3), c(0xF1F6), c(0xF444)
    badge = f"<span foreground='#ff6b6b' size='small' rise='4000'>{dot}</span>"
    out = {}
    for k in ["notification", "none", "dnd-notification", "dnd-none", "inhibited-notification",
              "inhibited-none", "dnd-inhibited-notification", "dnd-inhibited-none"]:
        out[k] = (bellx if "dnd" in k else bell) + (badge if k.endswith("notification") else "")
    return out


# Optional bar features: (module, label, description) — toggled in Appearance → Bar features.
FEATURES = [
    ("hyprland/window", "Window title", "Name of the focused app"),
    ("custom/weather", "Weather", "Temperature; click for the calendar"),
    ("clock#date", "Date", "Day and date next to the clock (Fused / Full bars)"),
    ("mpris", "Media player", "Song playing in Spotify / Brave; click to pause"),
    ("tray", "App tray", "Icons of background apps"),
    ("privacy", "Privacy indicator", "Shows when the mic or screen is being used"),
    ("custom/recorder", "Screen recorder", "Click to record, right-click for a region"),
    ("custom/updates", "Updates", "Pending system updates"),
    ("idle_inhibitor", "Caffeine", "Keep the screen awake"),
    ("custom/nightlight", "Night light", "Warm screen colors"),
    ("custom/perfmode", "Laptop mode", "Silent / Balanced / Performance / Gaming; right-click toggles Gaming mode"),
    ("cpu", "CPU usage", "Click for the system monitor"),
    ("memory", "Memory usage", "Click for the system monitor"),
    ("temperature", "CPU temperature", "Click for the system monitor"),
    ("pulseaudio", "Volume", "Scroll to change, click for the sound panel"),
    ("backlight", "Brightness", "Scroll to change"),
    ("network", "Wi-Fi", "Click for networks"),
    ("bluetooth", "Bluetooth", "Click for devices"),
    ("battery", "Battery", "Charge level"),
    ("custom/notification", "Notifications", "Bell; click for the notification center"),
    ("custom/power", "Power button", "Lock, log out, restart, shut down"),
]

QUICK = ["privacy", "custom/recorder", "custom/updates", "idle_inhibitor", "custom/nightlight", "custom/perfmode"]

# --------------------------------------------------------------------------- bar styles
BAR_STYLES = {
    "islands": {"label": "Islands", "desc": "Three floating islands — left, centre, right (Ryoku Orpheus-like)",
                "bar": {"position": "top", "height": 32, "margin-top": 8, "margin-left": 10, "margin-right": 10},
                "left": ["image#logo", "hyprland/workspaces", "hyprland/window"],
                "center": ["clock", "custom/weather", "mpris"],
                "right": ["tray"] + QUICK + ["group/system", "group/status", "custom/notification", "custom/power"]},
    "pills":   {"label": "Pills", "desc": "Every module in its own floating pill",
                "bar": {"position": "top", "height": 32, "margin-top": 8, "margin-left": 10, "margin-right": 10},
                "left": ["image#logo", "hyprland/workspaces", "hyprland/window"],
                "center": ["group/time", "mpris"],
                "right": ["tray", "group/quick", "group/system", "group/status", "custom/notification", "custom/power"]},
    "fused":   {"label": "Fused", "desc": "One floating rounded body",
                "bar": {"position": "top", "height": 36, "margin-top": 8, "margin-left": 14, "margin-right": 14},
                "left": ["image#logo", "hyprland/workspaces", "hyprland/window"],
                "center": ["clock", "clock#date", "custom/weather"],
                "right": ["mpris", "tray"] + QUICK + ["group/system", "group/status", "custom/notification", "custom/power"]},
    "full":    {"label": "Full", "desc": "Classic edge-to-edge solid bar",
                "bar": {"position": "top", "height": 30, "margin-top": 0, "margin-left": 0, "margin-right": 0},
                "left": ["image#logo", "hyprland/workspaces", "hyprland/window"],
                "center": ["clock", "clock#date"],
                "right": ["mpris", "custom/weather", "tray"] + QUICK + ["group/system", "group/status", "custom/notification", "custom/power"]},
    "kairos":  {"label": "Kairos", "desc": "Minimal: a single island in the centre",
                "bar": {"position": "top", "height": 32, "margin-top": 8, "margin-left": 10, "margin-right": 10},
                "left": [], "center": ["image#logo", "hyprland/workspaces", "clock", "custom/weather", "tray",
                                       "custom/recorder", "group/status", "custom/notification"],
                "right": []},
    "rail":    {"label": "Rail", "desc": "Vertical rail on the left edge (Sumi-like)",
                "bar": {"position": "left", "width": 42, "margin-top": 10, "margin-bottom": 10, "margin-left": 8},
                "left": ["image#logo", "hyprland/workspaces"],
                "center": ["clock"],
                "right": ["tray", "custom/recorder", "idle_inhibitor", "pulseaudio", "network", "bluetooth",
                          "battery", "custom/notification", "custom/power"]},
}

BASE_CSS = r"""
@import "colors.css";
* {
    font-family: "JetBrainsMono Nerd Font Propo", "Noto Sans CJK JP", sans-serif;
    font-size: 12px; font-weight: 600;
    border: none; border-radius: 0; min-height: 0;
}
window#waybar { background: transparent; color: @on_surface; }
tooltip { background: alpha(@surface_container, 0.97); border: 1px solid @outline_variant; border-radius: 12px; }
tooltip label { color: @on_surface; padding: 2px; }

#image.logo, #image { padding: 0 10px; margin: 0; }
#workspaces button { color: @on_surface_variant; padding: 0 8px; margin: 4px 1px; border-radius: 10px;
                     background: transparent; transition: all 0.25s cubic-bezier(.55,-0.68,.48,1.68); }
#workspaces button.empty  { color: alpha(@outline, 0.75); }
#workspaces button.active { color: @on_primary; background: @primary; padding: 0 12px; }
#workspaces button.urgent { color: @on_error; background: @error; }
#workspaces button:hover  { color: @on_surface; background: alpha(@primary, 0.18); box-shadow: none; text-shadow: none; }

#window { color: @on_surface_variant; padding: 0 10px; }
#clock { color: @primary; padding: 0 10px; }
#clock.date { color: @on_surface_variant; padding: 0 10px 0 0; }
#custom-weather { color: @tertiary; padding: 0 8px; }
#mpris { color: @secondary; padding: 0 10px; }
#mpris.paused { color: @outline; }
#tray { padding: 0 8px; }
#tray > .needs-attention { background: @error; border-radius: 8px; }

#privacy, #custom-recorder, #custom-updates, #idle_inhibitor, #custom-nightlight, #power-profiles-daemon {
    padding: 0 8px; min-width: 14px; color: @on_surface_variant; }
#idle_inhibitor.activated, #custom-nightlight.on, #power-profiles-daemon.performance { color: @tertiary; }
#custom-perfmode { padding: 0 8px; min-width: 14px; color: @on_surface_variant; }
#custom-perfmode.performance { color: @tertiary; }
#custom-perfmode.silent { color: @secondary; }
#custom-perfmode.gaming { color: @on_error; background: @error; border-radius: 10px; }
#power-profiles-daemon.power-saver { color: @secondary; }
#custom-recorder.recording { color: @error; animation: blink 1s steps(2) infinite; }
#custom-updates { color: @secondary; }
#privacy-item { color: @error; }

#cpu, #memory, #temperature, #pulseaudio, #backlight, #battery { padding: 0 8px; }
#network, #bluetooth { padding: 0 8px; min-width: 14px; }
#tray.empty, #privacy:not(.active) { background: transparent; border-color: transparent; margin: 0; padding: 0; }
#cpu { color: @primary; } #memory { color: @secondary; } #temperature { color: @tertiary; }
#temperature.critical { color: @error; }
#pulseaudio { color: @primary; } #pulseaudio.muted { color: @outline; }
#backlight { color: @tertiary; }
#network { color: @secondary; } #network.disconnected { color: @outline; }
#bluetooth { color: @primary; } #bluetooth.off, #bluetooth.disabled { color: @outline; }
#battery { color: @secondary; } #battery.charging, #battery.plugged { color: @primary; }
#battery.warning:not(.charging) { color: @tertiary; }
#battery.critical:not(.charging) { color: @error; animation: blink 1s steps(2) infinite; }
@keyframes blink { to { color: transparent; } }
#custom-notification { color: @on_surface; padding: 0 10px; }
#custom-power { color: @error; padding: 0 12px 0 10px; }
#custom-power:hover { color: @on_error; background: @error; }

/* everything clickable lights up on hover */
#clock:hover, #custom-weather:hover, #mpris:hover, #cpu:hover, #memory:hover, #temperature:hover,
#pulseaudio:hover, #network:hover, #bluetooth:hover, #battery:hover, #custom-notification:hover,
#custom-recorder:hover, #custom-updates:hover, #idle_inhibitor:hover, #custom-nightlight:hover,
#power-profiles-daemon:hover, #custom-perfmode:hover, #image:hover {
    background: alpha(@primary, 0.16); border-radius: 10px; }
"""

STYLE_CSS = {
    "islands": r"""
.modules-left, .modules-center, .modules-right {
    background: alpha(@surface, 0.86); border: 1px solid alpha(@outline_variant, 0.7);
    border-radius: 16px; padding: 0 4px; }
window#waybar.empty .modules-center { }
#custom-power { border-radius: 0 14px 14px 0; }
""",
    "pills": r"""
#image, #workspaces, #window, #time, #mpris, #tray, #quick, #system, #status,
#custom-notification, #custom-power {
    background: alpha(@surface, 0.86); border: 1px solid alpha(@outline_variant, 0.7);
    border-radius: 16px; margin: 0 3px; padding: 0 4px; }
#image { padding: 0 6px; }
#custom-notification, #custom-power { padding: 0 2px; min-width: 30px; }
#window { padding: 0 12px; } #mpris { padding: 0 12px; }
#tray { padding: 0 8px; }
window#waybar.empty #window { background: transparent; border-color: transparent; }
#custom-power { background: @error; color: @on_error; }
""",
    "fused": r"""
window#waybar { background: alpha(@surface, 0.88); border: 1px solid alpha(@outline_variant, 0.8); border-radius: 18px; }
#workspaces { background: alpha(@surface_container_high, 0.8); border-radius: 14px; margin: 4px 2px; }
#clock { font-size: 13px; }
""",
    "full": r"""
window#waybar { background: alpha(@surface, 0.94); border-bottom: 2px solid alpha(@primary, 0.5); }
#workspaces button { border-radius: 0; margin: 0; padding: 0 10px; }
#workspaces button.active { background: transparent; color: @primary; box-shadow: inset 0 -3px @primary; }
#image { background: @primary_container; }
""",
    "kairos": r"""
.modules-center { background: alpha(@surface_container_lowest, 0.93); border: 1px solid alpha(@outline, 0.35);
                  border-radius: 18px; padding: 0 6px; }
#workspaces button { padding: 0 5px; }
#clock { font-size: 13px; }
""",
    "rail": r"""
window#waybar { background: alpha(@surface, 0.92); border: 1px solid alpha(@outline_variant, 0.7); border-radius: 18px; }
#image { padding: 10px 0; }
#workspaces { margin: 6px 0; }
#workspaces button { padding: 5px 0; margin: 2px 6px; }
#workspaces button.active { padding: 8px 0; }
#clock { padding: 10px 0; font-size: 13px; }
#tray, #privacy, #custom-recorder, #custom-updates, #idle_inhibitor, #custom-nightlight, #power-profiles-daemon,
#cpu, #memory, #temperature, #pulseaudio, #backlight, #network, #bluetooth, #battery, #custom-notification, #custom-power, #mpris, #window {
    padding: 7px 0; margin: 0 4px; font-size: 14px; }
#tray > * { padding: 3px 0; }
#custom-notification:hover, #custom-power:hover, #pulseaudio:hover, #network:hover, #bluetooth:hover, #battery:hover { border-radius: 12px; }
#custom-power { margin: 2px 4px 6px 4px; padding: 8px 0; border-radius: 12px; }
#custom-notification.notification, #custom-notification.dnd-notification { color: @error; }
#custom-recorder, #custom-updates, #custom-nightlight, #custom-notification, #custom-power, #idle_inhibitor, #custom-perfmode,
#power-profiles-daemon, #clock { min-width: 34px; }
""",
}


def max_volume():
    try:
        return int(json.load(open(os.path.expanduser("~/.config/desktop-studio/settings.json")))["sound"]["max_volume"])
    except Exception:  # noqa: BLE001
        return 150


def build_waybar():
    s = load()
    st = BAR_STYLES.get(s["bar"], BAR_STYLES["islands"])
    vertical = st["bar"]["position"] in ("left", "right")
    mods = modules(s, vertical)
    mods["group/quick"] = {"orientation": "inherit", "modules": QUICK}
    hidden = set(s.get("hidden_modules", []))
    for g in [k for k in mods if k.startswith("group/")]:
        mods[g] = {**mods[g], "modules": [m for m in mods[g]["modules"] if m not in hidden]}

    def keep(lst):
        return [m for m in lst if m not in hidden and not (m.startswith("group/") and not mods[m]["modules"])]
    left, center, right = keep(st["left"]), keep(st["center"]), keep(st["right"])
    cfg = {"layer": "top", "spacing": 0 if s["bar"] != "pills" else 4, "reload_style_on_change": True,
           **st["bar"], "modules-left": left, "modules-center": center, "modules-right": right}
    used = set(left + center + right)
    if vertical:  # waybar left-aligns custom labels in vertical bars; centre them, and no side badge
        for k, v in mods.items():
            if k.startswith(("custom/", "idle_inhibitor", "power-profiles", "clock")):
                v["align"] = 0.5
                v["justify"] = "center"
        bell, bellx = c(0xF0F3), c(0xF1F6)
        mods["custom/notification"]["format-icons"] = {k: (bellx if "dnd" in k else bell)
                                                       for k in notif_icons()}
    for name in list(used):
        if name.startswith("group/"):
            used.update(mods[name]["modules"])
    for name in used:
        if name in mods:
            cfg[name] = mods[name]
    os.makedirs(WAYBAR, exist_ok=True)
    with open(os.path.join(WAYBAR, "config.jsonc"), "w") as f:
        f.write(f"// GENERATED by desktopctl (bar style: {s['bar']}). Change it in Appearance (SUPER+SHIFT+T).\n")
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    with open(os.path.join(WAYBAR, "style.css"), "w") as f:
        css = BASE_CSS.replace('"JetBrainsMono Nerd Font Propo"', f'"{bar_family(s.get("font"))}", "Symbols Nerd Font"')
        f.write(f"/* GENERATED by desktopctl (bar style: {s['bar']}) */\n" + css + STYLE_CSS.get(s["bar"], ""))
    with open(os.path.join(CACHE, "bar-position"), "w") as f:
        f.write(st["bar"]["position"])


# --------------------------------------------------------------------------- CLI
def main(argv):
    os.makedirs(CACHE, exist_ok=True)
    if not argv:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    s = load()
    if cmd == "theme":
        if not args or args[0] not in THEMES:
            print("themes:", ", ".join(THEMES))
            return 1
        s["theme"] = args[0]
        save(s)
        prefix = THEMES[args[0]].get("wall")
        if "--wall" in args and prefix:
            import glob
            import random
            files = [f for f in glob.glob(os.path.join(HOME, "Pictures/Wallpapers", prefix + "-*"))
                     if os.path.realpath(f) != os.path.realpath(current_wallpaper())]
            if files:  # the wallpaper backend regenerates colors (static palette) and reloads
                subprocess.run([os.path.join(BIN, "wallpaper"), random.choice(files)])
                return 0
        generate_colors()
        reload_all()
    elif cmd == "bar":
        if not args or args[0] not in BAR_STYLES:
            print("bars:", ", ".join(BAR_STYLES))
            return 1
        s["bar"] = args[0]
        save(s)
        build_waybar()
        run(os.path.join(BIN, "bar-restart"))
    elif cmd == "ws":
        if not args or args[0] not in WS_STYLES:
            print("styles:", ", ".join(WS_STYLES))
            return 1
        s["workspaces"] = args[0]
        save(s)
        build_waybar()
        restart_waybar()
    elif cmd == "feature":  # feature <module> on|off   (no args: list)
        hidden = set(s.get("hidden_modules", []))
        if len(args) < 2:
            for m, label, _ in FEATURES:
                print(f"{'off' if m in hidden else 'on '}  {m}\t{label}")
            return 0
        (hidden.discard if args[1] == "on" else hidden.add)(args[0])
        s["hidden_modules"] = sorted(hidden)
        save(s)
        build_waybar()
        restart_waybar()
    elif cmd == "font":  # font bar|term|ui <key>
        tables = {"bar": ("font", NERD_FONTS), "term": ("term_font", NERD_FONTS), "ui": ("ui_font", UI_FONTS)}
        if len(args) < 2 or args[0] not in tables or args[1] not in tables[args[0]][1]:
            for what, (_, table) in tables.items():
                print(what + ":", ", ".join(k for k, v in table.items() if font_installed(v[1])))
            return 1
        s[tables[args[0]][0]] = args[1]
        save(s)
        apply_fonts()
        if args[0] == "bar":
            build_waybar()
            restart_waybar()
    elif cmd == "fonts":  # used by the Appearance app
        installed_families(refresh=True)
        cur = {**FONT_DEFAULTS, **{k: s[k] for k in FONT_DEFAULTS if k in s}}
        print(json.dumps({"current": cur,
                          "nerd": {k: list(v) + [font_installed(v[1])] for k, v in NERD_FONTS.items()},
                          "ui": {k: list(v) + [font_installed(v[1])] for k, v in UI_FONTS.items()}}))
    elif cmd == "features":  # used by the Appearance app
        print(json.dumps({"features": FEATURES, "hidden": s.get("hidden_modules", [])}))
    elif cmd == "colors":
        generate_colors(args[0] if args else None)
        reload_all(greeter="--no-greeter" not in args)
    elif cmd == "greeter":
        return 0 if sync_greeter() else 1
    elif cmd == "build":
        build_waybar()
        make_logo()
    elif cmd == "lock":
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lockscreen
        if args and args[0] not in lockscreen.LAYOUTS:
            print("layouts:", ", ".join(lockscreen.LAYOUTS))
            return 1
        build_lock(args[0] if args else None)
    elif cmd == "reload":
        reload_all()
    elif cmd == "list":
        what = args[0] if args else "themes"
        table = {"themes": THEMES, "bars": BAR_STYLES, "ws": WS_STYLES}[what]
        for k, v in table.items():
            print(f"{k}\t{v['label']}")
    elif cmd == "get":
        print(json.dumps(s))
    elif cmd == "palette":  # used by the Appearance app for swatches
        out = {}
        for k, t in THEMES.items():
            if "bg" in t:
                out[k] = [t["bg"], t["s2"], t["fg"], t["accent"], t["accent2"], t["accent3"], t["red"]]
        print(json.dumps(out))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
