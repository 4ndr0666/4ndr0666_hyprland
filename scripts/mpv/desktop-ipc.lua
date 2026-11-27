-- Give desktop players independent IPC endpoints without a polling service.
local mp = require("mp")
local utils = require("mp.utils")
local msg = require("mp.msg")

local option = "input-ipc-server"
if mp.get_property_native("option-info/" .. option .. "/set-from-commandline", false)
    or mp.get_property("options/" .. option, "") ~= "" then
    return
end

local runtime = os.getenv("XDG_RUNTIME_DIR")
if not runtime or runtime:sub(1, 1) ~= "/" then
    msg.warn("No absolute XDG_RUNTIME_DIR; automatic MPV IPC is unavailable")
    return
end

local endpoint = utils.join_path(runtime, "mpv-" .. utils.getpid() .. ".sock")
if #endpoint >= 108 then
    msg.warn("MPV IPC socket path exceeds the Linux Unix socket limit")
    return
end
local ok, err = mp.set_property("options/" .. option, endpoint)
if not ok then
    msg.warn("Could not configure the per-player MPV IPC socket: " .. tostring(err))
end
