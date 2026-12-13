-- Input configuration
hl.config({
    input = {
        kb_layout = "us",
        follow_mouse = 1,
        accel_profile = "flat",
        sensitivity = 0,
        touchpad = {
            natural_scroll = true,
            tap_to_click = true,
            disable_while_typing = true,
        },
    },
})

hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })
-- 4 fingers down = minimize the window, 4 fingers up = bring back the last minimized one
hl.gesture({ fingers = 4, direction = "down", action = function() hl.exec_cmd("~/.local/bin/minimize push") end })
hl.gesture({ fingers = 4, direction = "up",   action = function() hl.exec_cmd("~/.local/bin/minimize pop") end })
