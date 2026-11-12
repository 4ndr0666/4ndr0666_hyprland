-- File: UserConfigs/WorkSpaceRules.lua
-- === 4ndr0666 === --
-- Custom workspace rules and monitor assignments

local mon_toshiba = "desc:Toshiba America Info Systems Inc TOSHIBA-TV 0x01010101"
local mon_hp = "desc:Hewlett Packard HP 23er 3CM944167G"

-- Primary Monitor (Toshiba) - Odd Workspaces
hl.workspace_rule({ workspace = 1, monitor = mon_toshiba, default = true })
hl.workspace_rule({ workspace = 3, monitor = mon_toshiba })
hl.workspace_rule({ workspace = 5, monitor = mon_toshiba })
hl.workspace_rule({ workspace = 7, monitor = mon_toshiba })
hl.workspace_rule({ workspace = 9, monitor = mon_toshiba })

-- Secondary Monitor (HP) - Even Workspaces
hl.workspace_rule({ workspace = 2, monitor = mon_hp, default = false })
hl.workspace_rule({ workspace = 4, monitor = mon_hp })
hl.workspace_rule({ workspace = 6, monitor = mon_hp })
hl.workspace_rule({ workspace = 8, monitor = mon_hp })
hl.workspace_rule({ workspace = 10, monitor = mon_hp })

-- Special Workspace Scale Mitigation (Hyprland 0.56 Deprecation Fix)
hl.workspace_rule({ workspace = "special:scratchpad", gaps_out = 90 })

return true
