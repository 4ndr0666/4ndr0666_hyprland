-- File: UserConfigs/UserKeybinds.lua
-- /* ----  https://github.com/4ndr0666  ---- */
-- User Custom Keybinds

local mainMod = "SUPER"
local UserScripts = os.getenv("HOME") .. "/.config/hypr/UserScripts"
local term = _G.user_defaults and _G.user_defaults.term or "kitty"
-- start-hyprland may inherit a PATH without ~/.local/bin. Use the installed
-- user-local launch names explicitly, including homes containing spaces.
local user_bin = os.getenv("HOME") .. "/.local/bin/"

-- Fkeyhints
hl.bind(mainMod .. " + SHIFT + H", hl.dsp.exec_cmd(UserScripts .. "/Fkeyhints.sh"), { description = "Brave Keybinds" })

-- Colorpicker
hl.bind(mainMod .. " + P", hl.dsp.exec_cmd(UserScripts .. "/colorpicker"), { description = "Colorpicker" })

-- F2
hl.bind(mainMod .. " + F2", hl.dsp.exec_cmd(term .. " -e lf"), { description = "LF" })

-- F3
hl.bind(mainMod .. " + F3", hl.dsp.exec_cmd(term .. " -e micro"), { description = "Micro" })
hl.bind(mainMod .. " + SHIFT + F3", hl.dsp.exec_cmd(term .. " -e nvim"), { description = "Neovim" })

-- F5
hl.bind(mainMod .. " + F5", hl.dsp.exec_cmd("bash -c 'exec \"$HOME/.config/hypr/scripts/PlayWithMPV.sh\"'"), { description = "Play-with-mpv" })

-- F6
hl.bind(mainMod .. " + F6", hl.dsp.exec_cmd("/sbin/vidcut"), { description = "Vidcut" })

-- F7
hl.bind(mainMod .. " + F7", hl.dsp.exec_cmd("jdownloader"), { description = "Jdownloader" })
hl.bind(mainMod .. " + SHIFT + F7", hl.dsp.exec_cmd("bash " .. os.getenv("HOME") .. "/.local/bin/dmenuhandler"), { description = "Dmenuhandler" })

-- F8
hl.bind(mainMod .. " + F8", hl.dsp.exec_cmd("bash 4ndr0service"), { description = "4ndr0service" })
hl.bind(mainMod .. " + SHIFT + F8", hl.dsp.exec_cmd(term .. " -e " .. string.format("%q", user_bin .. "4ndr0pac")), { description = "4ndr0pac" })

-- F9
hl.bind(mainMod .. " + F9", hl.dsp.exec_cmd(term .. " -e " .. string.format("%q", os.getenv("HOME") .. "/.local/bin/torwrap")), { description = "Torwrap" })

-- F10
hl.bind(mainMod .. " + F10", hl.dsp.exec_cmd("mpv --player-operation-mode=pseudo-gui"), { description = "MPV" })
hl.bind(mainMod .. " + SHIFT + F10", hl.dsp.exec_cmd(string.format("%q", user_bin .. "wofi_media.sh")), { description = "Wofi Media" })

-- F12
hl.bind(mainMod .. " + F12", hl.dsp.exec_cmd("bash " .. os.getenv("HOME") .. "/.local/bin/wl-record >/dev/null 2>&1"), { description = "Wl-record" })

-- ============================================================================
-- Hyprland 0.56 layout controls
-- User-specific controls belong here; defaults remain in configs/Keybinds.lua.
--
-- NOTE: the numbered-workspace focus binds (SUPER+1..0) and the arrow-key
-- window-move binds (SUPER+left/right/up/down) that used to live in this
-- file were removed. They duplicated, and directly collided with,
-- bindings already owned by configs/Keybinds.lua:
--   - SUPER+1..0 (keysym) duplicated the SUPER+code:10..19 loop
--   - SUPER+arrow -> window.move collided with SUPER+arrow -> focus
-- Workspace switching and directional focus/move now live exclusively in
-- Keybinds.lua; window move stays on SUPER+CTRL+arrow there.
-- ============================================================================

-- WORKSPACES
-- Focus uses the native Lua workspace dispatcher. The key name is the XKB
-- key, not the legacy KEY_1 form. Keep all numbered workspaces explicit so
-- SUPER+1 through SUPER+0 retain the standard direct workspace behavior.
hl.bind(mainMod .. " + 1", hl.dsp.focus({ workspace = 1 }), { description = "focus workspace 1" })
hl.bind(mainMod .. " + 2", hl.dsp.focus({ workspace = 2 }), { description = "focus workspace 2" })
hl.bind(mainMod .. " + 3", hl.dsp.focus({ workspace = 3 }), { description = "focus workspace 3" })
hl.bind(mainMod .. " + 4", hl.dsp.focus({ workspace = 4 }), { description = "focus workspace 4" })
hl.bind(mainMod .. " + 5", hl.dsp.focus({ workspace = 5 }), { description = "focus workspace 5" })
hl.bind(mainMod .. " + 6", hl.dsp.focus({ workspace = 6 }), { description = "focus workspace 6" })
hl.bind(mainMod .. " + 7", hl.dsp.focus({ workspace = 7 }), { description = "focus workspace 7" })
hl.bind(mainMod .. " + 8", hl.dsp.focus({ workspace = 8 }), { description = "focus workspace 8" })
hl.bind(mainMod .. " + 9", hl.dsp.focus({ workspace = 9 }), { description = "focus workspace 9" })
hl.bind(mainMod .. " + 0", hl.dsp.focus({ workspace = 10 }), { description = "focus workspace 10" })

-- J/K Global Window Cycling
-- Dispatch directly through the native Lua API for the active layout.
local function cycle_window(direction)
    local layout = hl.get_config("general.layout")
    if layout == "master" then
        hl.dispatch(hl.dsp.layout(direction == "next" and "cyclenext" or "cycleprev"))
    else
        hl.dispatch(hl.dsp.window.cycle_next({ next = (direction == "next") }))
    end
end

-- User bindings replace the defaults so one keypress runs one action.
hl.unbind(mainMod .. " + J")
hl.unbind(mainMod .. " + K")
hl.bind(mainMod .. " + J", function() cycle_window("next") end, { description = "cycle next window" })
hl.bind("ALT + Tab", function() cycle_window("next") end, { description = "cycle next window" })
hl.bind(mainMod .. " + K", function() cycle_window("prev") end, { description = "cycle previous window" })

-- Toggle the global compositor layout. This preserves the legacy
-- ChangeLayout.sh contract while using the native Lua configuration API.
local function toggle_layout()
    local current = hl.get_config("general.layout")
    local next_layout

    if current == "dwindle" then
        next_layout = "master"
    elseif current == "master" then
        next_layout = "dwindle"
    else
        return
    end

    hl.config({
        general = {
            layout = next_layout,
        },
    })

    hl.notification.create({
        text = next_layout == "master" and "Master Layout" or "Dwindle Layout",
        timeout = 2000,
        icon = "ok",
    })
end

hl.bind(mainMod .. " + ALT + L", toggle_layout, { description = "toggle master/dwindle layout" })
hl.bind(mainMod .. " + SHIFT + I", hl.dsp.layout("removemaster"), { description = "remove master" })

hl.bind(mainMod .. " + I", function()
    local layout = hl.get_config("general.layout")
    if layout == "master" then
        hl.dispatch(hl.dsp.layout("addmaster"))
    elseif layout == "dwindle" then
        hl.dispatch(hl.dsp.window.pseudo({ action = "toggle" }))
    end
end, { description = "add master / toggle pseudo" })

-- Preserve the established layout-ratio step through native layout messages.
hl.bind(mainMod .. " + M", function()
    local layout = hl.get_config("general.layout")
    if layout == "master" then
        hl.dispatch(hl.dsp.layout("mfact +0.3"))
    elseif layout == "dwindle" then
        hl.dispatch(hl.dsp.layout("splitratio +0.3"))
    end
end, { description = "adjust current layout ratio" })

return true
