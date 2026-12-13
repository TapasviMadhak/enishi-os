-- Keyboard shortcuts live in ~/.config/hypr/keybinds.json and are edited with the
-- Shortcut editor (SUPER+F1 or SUPER+/). It generates config/keybinds.lua, loaded here.
require("config.keybinds")

-- Mouse: SUPER + left drag = move, SUPER + right drag = resize
hl.bind("SUPER + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind("SUPER + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Empty submap used by the shortcut editor while recording keys (so Hyprland doesn't eat them).
-- Emergency exit: SUPER+CTRL+ALT+Escape
hl.define_submap("keyrecord", function()
    hl.bind("SUPER + CONTROL + ALT + Escape", hl.dsp.submap("reset"))
end)
