-- Default apps
TERMINAL     = "kitty"
FILE_MANAGER = "dolphin"
TUI_FILES    = "kitty --class yazi -e yazi"
BROWSER      = "brave"
EDITOR       = "gnome-text-editor --new-window"
IDE          = "steam"
MUSIC        = "mpv --player-operation-mode=pseudo-gui"
CALCULATOR   = "gnome-calculator"

-- Scripts
SCRIPTS = os.getenv("HOME") .. "/.local/bin/"

-- Monitors (laptop panel)
MONITOR1 = ""   -- "" = every screen (Kitsune picks the best mode)
MONITOR2 = ""
MONITOR3 = ""
PRIMARY_MONITOR = MONITOR1

-- Workspaces
NUM_WORKSPACES = 10
