-- Keep one log per player and one owner for automatic window pinning.
local mp = require("mp")
local msg = require("mp.msg")
local utils = require("mp.utils")

local function configure_log()
    if mp.get_property_native("option-info/log-file/set-from-commandline", false)
        or mp.get_property("options/log-file", "") ~= "" then
        return
    end
    local runtime = os.getenv("XDG_RUNTIME_DIR")
    if not runtime or runtime:sub(1, 1) ~= "/" then
        return
    end
    local name = ("mpv-%d-%d.log"):format(utils.getpid(), os.time())
    local ok, err = mp.set_property("options/log-file", utils.join_path(runtime, name))
    if not ok then
        msg.warn("Could not open the per-player MPV log: " .. tostring(err))
    end
end

local baseline
local applied
local previous_policy

local function reconcile()
    local policy
    if mp.get_property_bool("pause", false) then
        policy = false
    elseif mp.get_property_bool("fullscreen", false) or mp.get_property_bool("window-maximized", false) then
        policy = true
    end

    if policy == previous_policy then
        return
    end
    previous_policy = policy
    local current = mp.get_property_bool("ontop", false)
    if policy == nil then
        if applied ~= nil and current == applied and current ~= baseline then
            mp.set_property_bool("ontop", baseline)
        end
        baseline, applied = nil, nil
        return
    end
    if applied == nil or current ~= applied then
        baseline = current
    end
    local ok, err = mp.set_property_bool("ontop", policy)
    if ok then
        applied = policy
    else
        msg.warn("Could not apply the MPV on-top policy: " .. tostring(err))
    end
end

configure_log()
for _, name in ipairs({"pause", "fullscreen", "window-maximized"}) do
    mp.observe_property(name, "bool", reconcile)
end
