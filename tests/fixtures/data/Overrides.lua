-- HAND-EDITED. Settled source conflicts for tools/gen_data.py (design §6).
-- Entry: ["<Table>.<key>[.<field>]"] = { value = <chosen>, confidence = "C"|"L"|"U",
--   reason = "<why>", seen = { <source> = "<that source's value as Lua text>", ... } }
-- Each seen value is the Lua string literal of the observation text, as the generator stub writes it:
--   seen = { warlune = "nil", waylay = "15", other = "\"Expert\"" }
-- Record presence: value = true (keep) or false (drop); seen values are "present"/"absent".
local _, ns = ...
ns.Data = ns.Data or {}
ns.Data.Overrides = {
  ["Crates.248690.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate for Expert white; Warlune has none (design \194\1677 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248697.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate for Artisan white; Warlune has none (design \194\1677 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248697.options"] = { value = { { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }, confidence = "L", reason = "Warlune, Waylay and Crate-O-Matic list Dark Iron Ore 11370 only; FWC (no licence) also lists 11099; in-game check design \194\1677 item 9", seen = { warlune = "{ { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }", waylay = "{ { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }" } },
  ["Vendor.3372.price"] = { value = 40, confidence = "C", reason = "Warlune stores BuyPrice per vendor stack; ItemSparse VendorStackCount = 5, so 200 / 5 per unit (Crate-O-Matic agrees)", seen = { wago = "40", warlune = "200" } },
}
