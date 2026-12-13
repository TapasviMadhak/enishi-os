-- Autostart (session is started through UWSM)
local app = "uwsm app -- "

hl.on("hyprland.start", function ()
    hl.exec_cmd("dbus-update-activation-environment --systemd --all")
    hl.exec_cmd(SCRIPTS .. "enishi-firstrun")   -- one time per user, then a no-op
    hl.exec_cmd(app .. "awww-daemon")
    hl.exec_cmd("sleep 0.5 && " .. SCRIPTS .. "wallpaper --restore")
    hl.exec_cmd(app .. "waybar")
    hl.exec_cmd("systemctl --user start swaync")
    hl.exec_cmd(app .. "hypridle")
    hl.exec_cmd(app .. "swayosd-server")
    hl.exec_cmd("sleep 2 && " .. SCRIPTS .. "pets start")
    hl.exec_cmd("sleep 1.5 && " .. SCRIPTS .. "widgets start")
    hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd(app .. "wl-paste --type text --watch cliphist store")
    hl.exec_cmd(app .. "wl-paste --type image --watch cliphist store")
end)
