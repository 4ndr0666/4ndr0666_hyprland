-- File: UserConfigs/Laptops.lua
-- /* ----  https://github.com/4ndr0666  ---- */  #
-- Laptop-specific configuration, touchpad device identifier, and hardware hotkeys.
-- Use `hyprctl devices` to find your system touchpad device name for TouchPad.sh.

local scriptsDir = os.getenv("HOME") .. "/.config/hypr/scripts"
local Touchpad_Device = ""

-- Laptop display and keyboard backlight controls
hl.bind("XF86KbdBrightnessUp", hl.dsp.exec_cmd(scriptsDir .. "/BrightnessKbd.sh --inc"), { repeating = true, locked = true, description = "keyboard brightness up" })
hl.bind("XF86KbdBrightnessDown", hl.dsp.exec_cmd(scriptsDir .. "/BrightnessKbd.sh --dec"), { repeating = true, locked = true, description = "keyboard brightness down" })
hl.bind("XF86MonBrightnessUp", hl.dsp.exec_cmd(scriptsDir .. "/Brightness.sh --inc"), { repeating = true, locked = true, description = "screen brightness up" })
hl.bind("XF86MonBrightnessDown", hl.dsp.exec_cmd(scriptsDir .. "/Brightness.sh --dec"), { repeating = true, locked = true, description = "screen brightness down" })
hl.bind("XF86TouchpadToggle", hl.dsp.exec_cmd(scriptsDir .. "/TouchPad.sh"), { locked = true, description = "toggle touchpad" })

-- ASUS ROG / laptop hardware utility hotkeys (from historical configs/Laptops.conf)
hl.bind("XF86Launch1", hl.dsp.exec_cmd("rog-control-center"), { description = "ASUS ROG Control Center" })
hl.bind("XF86Launch3", hl.dsp.exec_cmd("asusctl led-mode -n"), { description = "switch keyboard RGB profile" })
hl.bind("XF86Launch4", hl.dsp.exec_cmd("asusctl profile -n"), { description = "cycle ASUS fan profile" })
hl.bind("ALT + F6", hl.dsp.exec_cmd(scriptsDir .. "/ScreenShot.sh --active"), { description = "screenshot active window (laptop F6)" })

if Touchpad_Device ~= "" then
    hl.device({
        name = Touchpad_Device,
        enabled = true,
    })
end


-- Share requested state between the hardware hotkey and the manual helper.
-- Reloading this profile resets the tracker alongside its enabled=true default.
-- This tracks our requests; it is not a physical-state getter for other tools.
local touchpad_requests = {}
_G.__4ndr0666_touchpad_control_v1 = function(action, override_name)
    if action ~= "toggle" and action ~= "enable" and action ~= "disable" then
        error("Unsupported touchpad action")
    end
    local name = override_name or Touchpad_Device
    if type(name) ~= "string" or name == "" then
        error("Touchpad device is not configured in UserConfigs/Laptops.lua")
    end
    name = name:gsub(" ", "-")
    if type(hl.get_devices) ~= "function" then
        error("This Hyprland build does not expose the required device API")
    end
    local matches = 0
    for _, device in ipairs(hl.get_devices()) do
        if device.type == "pointer" and device.name == name then
            matches = matches + 1
        end
    end
    if matches ~= 1 then
        error("Expected one connected pointer matching the configured touchpad")
    end
    local previous = touchpad_requests[name]
    if previous == nil then previous = true end
    local requested
    if action == "toggle" then requested = not previous
    else requested = action == "enable" end
    hl.device({ name = name, enabled = requested })
    touchpad_requests[name] = requested
    return requested
end

return true
