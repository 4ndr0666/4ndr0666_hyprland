-- File: workspaces.lua
-- Universal workspace rules configuration (Hyprland 0.55+ Lua API).
-- Workspaces remain free to use any connected monitor; no fixed output assignments.

hl.workspace_rule({ workspace = "special:scratchpad", gaps_out = 30, gaps_in = 10 })

return true
