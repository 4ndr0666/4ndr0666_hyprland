-- File: configs/Startup_Apps.lua
-- /* ----  https://github.com/4ndr0666  ---- */
-- Startup Apps

local scriptsDir = os.getenv("HOME") .. "/.config/hypr/scripts"
local UserScripts = os.getenv("HOME") .. "/.config/hypr/UserScripts"
local lock = os.getenv("HOME") .. "/.config/hypr/scripts/LockScreen.sh"
local wallDIR = os.getenv("HOME") .. "/Wallpapers"

local function appearance_quote(value)
    return "'" .. value:gsub("'", "'\\''") .. "'"
end

hl.on("hyprland.start", function ()
    -- WallpaperAutoChange is an optional initial-install setup and remains disabled by default.
    -- hl.exec_cmd(UserScripts .. "/WallpaperAutoChange.sh " .. wallDIR)
    hl.exec_cmd(UserScripts .. "/4ndr0init.sh")
    hl.exec_cmd(appearance_quote(UserScripts .. "/gtkthemes"))

    -- Warm-spawn the dropdown terminal hidden in special:scratchpad
    hl.exec_cmd(scriptsDir .. "/Dropterminal.sh kitty &")

    -- System Applets
    hl.exec_cmd("nm-applet --indicator")
    hl.exec_cmd("sh -c 'if command -v nm-tray >/dev/null 2>&1; then exec nm-tray; fi'")
    hl.exec_cmd("hypridle")

    -- Clipboard manager
    hl.exec_cmd("wl-paste --type text --watch cliphist store")
    hl.exec_cmd("wl-paste --type image --watch cliphist store")
    hl.exec_cmd("/usr/bin/mem-police")
end)

return true
