-- Workspace rules
hl.workspace_rule({ workspace = "name:gaming", monitor = PRIMARY_MONITOR ~= "" and PRIMARY_MONITOR or nil, default = true })
for i = 1, 5 do
    hl.workspace_rule({ workspace = tostring(i), monitor = MONITOR1 ~= "" and MONITOR1 or nil, default = (i == 1), persistent = true })
end
