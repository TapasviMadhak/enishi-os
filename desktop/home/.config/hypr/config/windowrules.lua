-- Window rules wiki https://wiki.hypr.land/Configuring/Basics/Window-Rules/

-- Generic floating position
hl.window_rule({ match = { float = true }, persistent_size = true })

-- Picture-in-Picture
hl.window_rule({
    match             = { title = "^([Pp]icture[-\\s]?[Ii]n[-\\s]?[Pp]icture)(.*)$" },
    float             = true,
    keep_aspect_ratio = true,
    size              = { "max(monitor_w, monitor_h)*0.25", "min(monitor_w, monitor_h)*0.25" },
    pin               = true,
})

-- Gaming
local gamingApps = "^(steam_app.*|gamescope)$"
local gamingWorkspace = "name:gaming"

hl.window_rule({ match = { content = "game" }, workspace = gamingWorkspace })
hl.window_rule({ match = { xdg_tag = "^(.*game.*)$" }, workspace = gamingWorkspace, fullscreen_state = 2, content = "game", sync_fullscreen = true })
hl.window_rule({ match = { class = gamingApps }, workspace = gamingWorkspace })
hl.window_rule({ match = { class = "^(steam)$", title = "^(Friends List)$" }, float = true })
hl.window_rule({ match = { class = "^(steam)$", title = "^(Launching\\.{3})$" }, float = true, center = true, workspace = gamingWorkspace })
hl.window_rule({
    match = {
        class         = gamingApps,
        title         = "^(.+)$",
        initial_title = "negative:^(.*\\\\home\\\\.*)$",
    },
    content          = "game",
    decorate         = false,
    fullscreen_state = 2,
    size             = { "monitor_w", "monitor_h" },
    sync_fullscreen  = true,
})
hl.window_rule({
    match = {
        class         = "^(steam_app.*)$",
        initial_title = "^$",
    },
    center           = true,
    float            = true,
    fullscreen       = false,
    fullscreen_state = 0,
    workspace        = gamingWorkspace,
})

-- Apps
hl.window_rule({ match = { class = "^(.*\\.exe)$", float = true }, monitor = PRIMARY_MONITOR ~= "" and PRIMARY_MONITOR or nil, center = true, fullscreen_state = 0 })
hl.window_rule({ match = { class = "^(.*[Ll]auncher.*)$" }, float = true, monitor = PRIMARY_MONITOR ~= "" and PRIMARY_MONITOR or nil })
hl.window_rule({ match = { class = "^(vesktop|discord)$" }, monitor = PRIMARY_MONITOR ~= "" and PRIMARY_MONITOR or nil })
hl.window_rule({ match = { class = "^(.*[Cc]alc.*)$" }, float = true, size = { "max(monitor_w, monitor_h)*0.17", "min(monitor_w, monitor_h)*0.43" } })
hl.window_rule({ match = { class = "^(org\\.kde\\.keditfiletype)$" }, float = true })
hl.window_rule({ match = { class = "^(org\\.kde\\.ark)$" }, size = { "max(monitor_w, monitor_h)*0.40", "min(monitor_w, monitor_h)*0.40" } })
hl.window_rule({ match = { class = "^(.*swash)$", title = "^(Swash)$" }, min_size = { "max(monitor_w, monitor_h)*0.35", "min(monitor_w, monitor_h)*0.35" }, float = true })
hl.window_rule({ match = { class = "^(nwg-look|qt6ct)$" }, float = true, size = { "monitor_w*0.70", "monitor_h*0.70" } })
hl.window_rule({
    match = {
        class = "^(org\\.kde\\.dolphin)$",
        title = "negative:^(Moving.*|Create New.*|Extract.*|Compress.*|Copying.*|Progress.*|Configure.*|Properties.*|Choose\\sApplication.*)$",
    },
    float = true,
    size = { "max(monitor_w, monitor_h)*0.50", "min(monitor_w, monitor_h)*0.55" },
    move = {
        "max(20, min(cursor_x - (window_w*0.50), monitor_w - window_w + 20))", -- X axis clamping
        "max(20, min(cursor_y - 50, monitor_h - window_h + 20))" -- Y axis clamping
    },
})

-- Opacity Overrides
local terminals = "^(kitty|yazi|btop|Alacritty)$"

hl.window_rule({ match = { class = "^(brave-browser|firefox|zen|[Aa]ntigravity|[Ss]potify)$" }, opacity = "1.0 override" })
hl.window_rule({ match = { class = terminals }, opacity = "1.0 override" }) -- Override opacity in favor of terminal settings for opacity. If your terminal doesn't support transparency, you can remove this rule.
hl.window_rule({ match = { class = "^(mpv|org.kde.haruna|.*plex.*|org\\.kde\\.gwenview|.*vlc.*)$" }, opacity = "1.0 override" })

-- Float Utility Windows
local floatApps = {
    { class = "^(kvantummanager|qt[56]ct|nwg-look)$" },
    { class = "^(org.pulseaudio.pavucontrol|blueman-manager|nm-applet|nm-connection-editor)$" },
    { title = "^(Winetricks.*|Protontricks.*)$" },
}
for _, m in ipairs(floatApps) do hl.window_rule({ match = m, float = true }) end

-- Float Common Modals
local modalMatches = {
    { title = "^(Open|Authentication Required|Add Folder to Workspace|Choose Files|Save As|Confirm to replace files|File Operation Progress)$" },
    { initial_title = "^(Open File)$" },
    { class = "^([Xx]dg-desktop-portal-gtk)$" },
    { title = "^(File Upload|Choose wallpaper|Library)(.*)$" },
    { class = "^(.*dialog.*)$" },
    { title = "^(.*dialog.*)$" },
    { class = "^(hyprland-share-picker)$"},
}
for _, m in ipairs(modalMatches) do hl.window_rule({ match = m, float = true }) end

-- Ignore maximize requests from all apps. You'll probably like this.
hl.window_rule({
    name  = "suppress-maximize-events",
    match = { class = ".*" },
    suppress_event = "maximize",
})

-- Fix some dragging issues with XWayland
hl.window_rule({
    name  = "fix-xwayland-drags",
    match = {
        class      = "^$",
        title      = "^$",
        xwayland   = true,
        float      = true,
        fullscreen = false,
        pin        = false,
    },
    no_focus = true,
})

-- Layer rules: blur behind bar, launcher, notifications, OSD
hl.layer_rule({ name = "waybar",  match = { namespace = "^waybar$" },  blur = true, ignore_alpha = 0.3 })
hl.layer_rule({ name = "rofi",    match = { namespace = "^rofi$" },    blur = true, ignore_alpha = 0.3, dim_around = true })
hl.layer_rule({ name = "swaync",  match = { namespace = "^swaync-(control-center|notification-window)$" }, blur = true, ignore_alpha = 0.3 })
hl.layer_rule({ name = "swayosd", match = { namespace = "^swayosd$" }, blur = true, ignore_alpha = 0.3 })

-- Floating utilities
hl.window_rule({ match = { class = "^(btop)$" }, float = true, center = true, size = { "monitor_w*0.65", "monitor_h*0.7" } })
hl.window_rule({ match = { class = "^(swappy)$" }, float = true, center = true })
hl.window_rule({ match = { class = "^(blueman-manager|org.pulseaudio.pavucontrol|nm-connection-editor)$" }, center = true, size = { "monitor_w*0.45", "monitor_h*0.55" } })

-- Own tools: float centered
hl.window_rule({ match = { class = "^(dev\\.local\\.Keybinds)$" },  float = true, center = true, size = { "monitor_w*0.55", "monitor_h*0.75" } })
hl.window_rule({ match = { class = "^(dev\\.local\\.Wallpapers)$" }, float = true, center = true, size = { "monitor_w*0.70", "monitor_h*0.78" } })
hl.window_rule({ match = { class = "^(io\\.missioncenter\\.MissionCenter)$" }, float = true, center = true, size = { "monitor_w*0.70", "monitor_h*0.75" } })
hl.layer_rule({ name = "desktop-panel", match = { namespace = "^desktop-panel$" }, blur = true, ignore_alpha = 0.3 })
hl.window_rule({ match = { class = "^(dev\\.local\\.Welcome)$" }, float = true, center = true, size = { 680, 720 } })
hl.window_rule({ match = { class = "^(dev\\.local\\.GameSetup)$" }, float = true, center = true, size = { 760, 720 } })
hl.window_rule({ match = { class = "^(enishi-modules)$" }, float = true, center = true, size = { 900, 560 } })
hl.window_rule({ match = { class = "^(dev\\.local\\.Appearance)$" }, float = true, center = true, size = { "monitor_w*0.62", "monitor_h*0.78" } })
hl.window_rule({ match = { class = "^(updates)$" }, float = true, center = true, size = { "monitor_w*0.5", "monitor_h*0.55" } })
hl.layer_rule({ name = "desktop-launcher", match = { namespace = "^desktop-launcher$" }, blur = true, ignore_alpha = 0.2 })
hl.window_rule({ match = { class = "^(dev\\.local\\.Settings)$" }, float = true, center = true, size = { "monitor_w*0.68", "monitor_h*0.84" } })
hl.window_rule({ match = { class = "^(font-install)$" }, float = true, center = true, size = { "monitor_w*0.5", "monitor_h*0.5" } })
hl.layer_rule({ name = "desktop-pets", match = { namespace = "^desktop-pets$" }, no_anim = true })
hl.layer_rule({ name = "desktop-widgets", match = { namespace = "^desktop-widgets$" }, blur = true, ignore_alpha = 0.35 })

-- Installer (live ISO): float it at a comfortable size instead of tiling it into a narrow column
hl.window_rule({ match = { class = "^(.*[Cc]alamares.*)$" }, float = true, center = true, size = { "monitor_w*0.72", "monitor_h*0.84" } })
hl.window_rule({ match = { class = "^(enishi-install)$" }, float = true, center = true, size = { "monitor_w*0.5", "monitor_h*0.5" } })
