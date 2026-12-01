-- HAND-EDITED. Settled source conflicts for tools/gen_data.py (design §6).
-- Entry: ["<Table>.<key>[.<field>]"] = { value = <chosen>, confidence = "C"|"L"|"U",
--   reason = "<why>", seen = { <source> = "<that source's value as Lua text>", ... } }
-- Each seen value is the Lua string literal of the observation text, as the generator stub writes it:
--   seen = { warlune = "nil", waylay = "15", other = "\"Expert\"" }
-- Record presence: value = true (keep) or false (drop); seen values are "present"/"absent".
local _, ns = ...
ns.Data = ns.Data or {}
ns.Data.Overrides = {
}
