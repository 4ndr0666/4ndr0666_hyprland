-- Shared touchpad request controller, scoped to the current Lua configuration.
-- Tracks this controller's requests; other input tools may change hardware state.
local M = {}
local function copy_library(source, omitted)
    local result = {}
    for key, value in pairs(source) do
        if not omitted or not omitted[key] then result[key] = value end
    end
    return result
end

function M.configured(profile)
    assert(type(profile) == "string", "Touchpad profile could not be read")
    local declared = {}
    local inert = {}
    setmetatable(inert, { __index = function() return inert end, __call = function() return inert end })
    local projected_hl = {
        dsp = inert, notification = { create = function() end },
        bind = function() end, unbind = function() end, on = function() end,
        env = function() end, config = function() end, dispatch = function() end,
        exec_cmd = function() end,
        get_devices = hl.get_devices, get_config = hl.get_config,
        device = function(row)
            if type(row) == "table" and type(row.name) == "string" and type(row.enabled) == "boolean" then
                declared[row.name:gsub(" ", "-")] = row.enabled
            end
        end,
    }
    -- Execute declarations with inert effects, not the real profile environment.
    -- No file I/O, module imports, process execution or native dispatch is exposed.
    local environment = {
        hl = projected_hl, os = { getenv = os.getenv },
        assert = assert, error = error, ipairs = ipairs, pairs = pairs, next = next,
        pcall = pcall, select = select, tonumber = tonumber, tostring = tostring, type = type,
        math = copy_library(math, { random = true, randomseed = true }),
        string = copy_library(string, { dump = true }), table = copy_library(table),
    }
    environment._G = environment
    local chunk, message = load(profile, "@touchpad-profile-projection", "t", environment)
    assert(chunk, message)
    chunk()
    local selected, initial
    for name, enabled in pairs(declared) do
        assert(selected == nil, "Multiple enabled-device declarations; select TOUCHPAD_DEVICE explicitly")
        selected, initial = name, enabled
    end
    return selected, initial
end

function M.register()
    local requests = {}
    local control = function(action, override_name, profile)
        assert(action == "toggle" or action == "enable" or action == "disable", "Unsupported touchpad action")
        local configured_name, initial
        if override_name then
            local ok, name, value = pcall(M.configured, profile)
            if ok then configured_name, initial = name, value end
        else
            configured_name, initial = M.configured(profile)
        end
        local name = override_name or configured_name
        assert(type(name) == "string" and name ~= "", "Touchpad device is not configured in UserConfigs/Laptops.lua")
        name = name:gsub(" ", "-")
        assert(type(hl.get_devices) == "function", "This Hyprland build lacks the required device API")
        local matches = 0
        for _, device in ipairs(hl.get_devices()) do
            if device.type == "pointer" and device.name == name then matches = matches + 1 end
        end
        assert(matches == 1, "Expected one connected pointer matching the configured touchpad")
        local previous = requests[name]
        if previous == nil then
            if name == configured_name and initial ~= nil then previous = initial else previous = true end
        end
        local requested
        if action == "toggle" then requested = not previous else requested = action == "enable" end
        hl.device({ name = name, enabled = requested })
        requests[name] = requested
        return requested
    end
    _G.__4ndr0666_touchpad_control_v1 = control
    return control
end
return M
