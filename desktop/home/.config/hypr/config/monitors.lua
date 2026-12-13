-- Monitor config. Scale is managed by ~/.local/bin/display-scale (SUPER+CTRL+= / SUPER+CTRL+-)
-- Kitsune sets SCALE on first login from the screen size; change it any time in Settings → Display.
SCALE = 1.0

-- Every screen: its best resolution and refresh rate, placed automatically
hl.monitor({
    output    = MONITOR1,
    mode      = "highrr",
    position  = "auto",
    scale     = SCALE,
})
