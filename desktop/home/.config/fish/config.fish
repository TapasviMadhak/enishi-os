source /usr/share/cachyos-fish-config/cachyos-config.fish

set -gx EDITOR micro
set -gx VISUAL micro
set -gx BROWSER brave
fish_add_path ~/.local/bin

if status is-interactive
    starship init fish | source
    zoxide init fish --cmd cd | source
    fzf --fish | source

    # Listing
    alias ls 'eza --icons --group-directories-first'
    alias ll 'eza -lh --icons --git --group-directories-first'
    alias la 'eza -lah --icons --git --group-directories-first'
    alias lt 'eza --tree --level=2 --icons'
    alias cat 'bat --paging=never --style=plain'

    # Git
    abbr -a g git
    abbr -a gs 'git status -sb'
    abbr -a ga 'git add'
    abbr -a gc 'git commit -m'
    abbr -a gp 'git push'
    abbr -a gl 'git log --oneline --graph --decorate -20'
    abbr -a gd 'git diff'

    # System
    abbr -a up 'sudo pacman -Syu'
    abbr -a in 'sudo pacman -S'
    abbr -a rm-orphans 'sudo pacman -Rns (pacman -Qdtq)'
    abbr -a wall 'wallpaper'

    # yazi: cd into the directory you quit in
    function y
        set tmp (mktemp -t "yazi-cwd.XXXXXX")
        yazi $argv --cwd-file="$tmp"
        if set cwd (command cat -- $tmp); and [ -n "$cwd" ]; and [ "$cwd" != "$PWD" ]
            builtin cd -- "$cwd"
        end
        rm -f -- "$tmp"
    end

    # Launch GUI apps in their own app.slice scope so task manager (Mission Center) shows them under Apps
    function app --description 'Launch command in its own app.slice scope'
        uwsm app -s app.slice -- $argv >/dev/null 2>&1 &
        disown 2>/dev/null
    end
    if test -x ~/.local/bin/fish-gui-apps
        ~/.local/bin/fish-gui-apps
        test -f ~/.cache/fish/gui-apps.fish; and source ~/.cache/fish/gui-apps.fish
    end
end

function fish_greeting
    fastfetch
end
