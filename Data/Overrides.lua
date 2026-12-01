-- HAND-EDITED. Settled source conflicts for tools/gen_data.py (design §6).
-- Entry: ["<Table>.<key>[.<field>]"] = { value = <chosen>, confidence = "C"|"L"|"U",
--   reason = "<why>", seen = { <source> = "<that source's value as Lua text>", ... } }
-- Each seen value is the Lua string literal of the observation text, as the generator stub writes it:
--   seen = { warlune = "nil", waylay = "15", other = "\"Expert\"" }
-- Record presence: value = true (keep) or false (drop); seen values are "present"/"absent".
local _, ns = ...
ns.Data = ns.Data or {}
ns.Data.Overrides = {
  ["Crates.248697.options"] = { value = { { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }, confidence = "L", reason = "Warlune, Waylay and Crate-O-Matic (MIT) list Dark Iron Ore 11370 only; FWC (no licence) also accepts 11099; both IDs exist in the Forever client; in-game check design §7 item 9", seen = { warlune = "{ { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }", waylay = "{ { item = 7911, qty = 10 }, { item = 10620, qty = 20 }, { item = 11370, qty = 20 } }" } },
  ["Rewards.Artisan.pouchCopper"] = { value = 15047, confidence = "U", reason = "Waylay (Wowhead 'Worth', 2026-11-26); MerchantMaster says 7480 and Crate-O-Matic 15200; corrected by turn-ins (design §7 item 11)", seen = { waylay = "15047" } },
  ["Vendor.3371.price"] = { value = 4, confidence = "C", reason = "Warlune stores BuyPrice per vendor stack; ItemSparse VendorStackCount = 5; per-unit = BuyPrice / 5 (Crate-O-Matic agrees)", seen = { wago = "4", warlune = "20" } },
  ["Vendor.3372.price"] = { value = 40, confidence = "C", reason = "Warlune stores BuyPrice per vendor stack; ItemSparse VendorStackCount = 5; per-unit = BuyPrice / 5 (Crate-O-Matic agrees)", seen = { wago = "40", warlune = "200" } },
  ["Vendor.8925.price"] = { value = 500, confidence = "C", reason = "Warlune stores BuyPrice per vendor stack; ItemSparse VendorStackCount = 5; per-unit = BuyPrice / 5 (Crate-O-Matic agrees)", seen = { wago = "500", warlune = "2500" } },
  ["Vendor.18256.price"] = { value = 6000, confidence = "C", reason = "Warlune stores BuyPrice per vendor stack; ItemSparse VendorStackCount = 5; per-unit = BuyPrice / 5 (Crate-O-Matic agrees)", seen = { wago = "6000", warlune = "30000" } },
  ["Crates.248690.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248691.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248692.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248693.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248694.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "15" } },
  ["Crates.248695.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248696.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248697.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248698.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248699.favor"] = { value = 20, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "20" } },
  ["Crates.248708.favor"] = { value = 30, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "30" } },
  ["Crates.248709.favor"] = { value = 30, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "30" } },
  ["Crates.248710.favor"] = { value = 30, confidence = "L", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "30" } },
  ["Crates.248711.favor"] = { value = 40, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "40" } },
  ["Crates.248712.favor"] = { value = 40, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "40" } },
  ["Crates.248713.favor"] = { value = 40, confidence = "U", reason = "Waylay estimate (Method.gg/Wowhead); Warlune datamine has none; corrected by turn-ins (design §7 item 7)", seen = { warlune = "nil", waylay = "40" } },
}
