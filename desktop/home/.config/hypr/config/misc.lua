hl.config({
    dwindle = {
        preserve_split = true,
    },
    ecosystem = {
        no_update_news = true,
        no_donation_nag = true,
    },
    misc = {
        col = {
            splash = PRIMARY,
        },
        middle_click_paste = false,
        enable_swallow = true,
        swallow_regex = "(kitty|yazi|Alacritty)",
        vrr = 2,
        allow_session_lock_restore = true,
        -- game launchers (Lutris, Steam, Heroic) block for a while on first start; only flag apps that are really hung
        anr_missed_pings = 20,
    },
    render = {
        direct_scanout = 0,
        -- Use the option below if you find games constantly black screening for a couple seconds whenever direct scanout enables/disables
        -- non_shader_cm = 0,
    },
    xwayland = {
        force_zero_scaling = true
    },
})
