local Util = require("helpers.addon").load({ files = { "Core/Constants.lua", "Core/Util.lua" } }).Util

describe("Util", function()
  it("SplitFirst lowercases the first word and keeps the rest", function()
    assert.same({ "probe", "ah" }, { Util.SplitFirst("  PROBE  ah ") })
    assert.same({ "pin", "|cff|Hitem:2840::|h[Copper Bar]|h|r" },
      { Util.SplitFirst("Pin |cff|Hitem:2840::|h[Copper Bar]|h|r ") })
    assert.same({ "", "" }, { Util.SplitFirst(nil) })
  end)

  it("Words splits on whitespace", function()
    assert.same({ "94237", "94004" }, Util.Words(" 94237  94004 "))
  end)

  it("Trim strips both ends", function()
    assert.equals("a b", Util.Trim("  a b \t"))
  end)

  it("CopyDefaults fills missing keys and keeps existing values", function()
    local d = { a = 1, t = { x = 1 } }
    local dst = { a = 5, t = "keep" }
    assert.same({ a = 5, t = "keep" }, Util.CopyDefaults(dst, d))
    assert.same({ a = 1, t = { x = 1 } }, Util.CopyDefaults({}, d))
  end)

  it("CopyDefaults does not share default sub-tables between calls", function()
    local d = { t = { x = 1 } }
    local r1, r2 = Util.CopyDefaults({}, d), Util.CopyDefaults({}, d)
    assert.is_true(r1.t ~= r2.t)
    assert.is_true(r1.t ~= d.t)
  end)

  it("NpcIDFromGUID reads creature and vehicle GUIDs only", function()
    assert.equals(8719, Util.NpcIDFromGUID("Creature-0-3020-0-12-8719-00001A2B3C"))
    assert.equals(8719, Util.NpcIDFromGUID("Vehicle-0-3020-0-12-8719-00001A2B3C"))
    assert.is_nil(Util.NpcIDFromGUID("Player-1234-ABC"))
    assert.is_nil(Util.NpcIDFromGUID(nil))
  end)
end)
