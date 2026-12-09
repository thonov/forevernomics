local data = require("helpers.data")

local DIR = "Data"
local TIERS = { Apprentice = true, Journeyman = true, Expert = true, Artisan = true }

local function isInt(v, min)
  return type(v) == "number" and v == math.floor(v) and v >= (min or 1)
end

local function count(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  return n
end

local function keysEqual(t, want, what)
  local seen = {}
  for k in pairs(t) do seen[k] = true end
  assert.equals(#want, count(seen), what .. ": key count")
  for _, k in ipairs(want) do assert.is_true(seen[k] == true, what .. ": missing " .. tostring(k)) end
end

local function range(lo, hi, into)
  into = into or {}
  for i = lo, hi do into[#into + 1] = i end
  return into
end

if not data.exists(DIR, "Meta") then
  describe("generated data", function()
    pending("no generated data yet")
  end)
  return
end

describe("generated data", function()
  local Data = data.load(DIR)
  local Meta, Crates, Writs, Rewards = Data.Meta, Data.Crates, Data.Writs, Data.Rewards
  local Recipes, Vendor, Tracked = Data.Recipes, Data.Vendor, Data.Tracked

  it("meta stamps are well formed", function()
    assert.truthy(Meta.stamp:match("^%x+$"))
    assert.equals(12, #Meta.stamp)
    assert.truthy(Meta.clientBuild:match("^1%.60%."))
    assert.equals(Meta.clientBuild, Data.clientBuild)
    assert.equals("tools/gen_data.py 1", Meta.generator)
  end)

  it("crates are complete and well formed", function()
    keysEqual(Crates, range(248702, 248713, range(248682, 248699)), "Crates")
    for id, c in pairs(Crates) do
      assert.is_true(TIERS[c.tier], id .. ": tier")
      assert.truthy(c.quality == "common" or c.quality == "uncommon", id .. ": quality")
      assert.is_true(isInt(c.level), id .. ": level")
      assert.is_true(isInt(c.favor), id .. ": favor")
      assert.is_true(#c.options > 0, id .. ": options")
      for _, o in ipairs(c.options) do
        assert.is_true(isInt(o.item), id .. ": option item")
        assert.is_true(isInt(o.qty), id .. ": option qty")
      end
    end
  end)

  it("writs are complete and well formed", function()
    keysEqual(Writs, range(264011, 264160), "Writs")
    for id, w in pairs(Writs) do
      assert.is_not_nil(Rewards[w.tier], id .. ": tier")
      assert.equals(Rewards[w.tier].rep, w.rep, id .. ": rep")
      assert.is_true(isInt(w.quest), id .. ": quest")
      assert.is_true(isInt(w.item), id .. ": item")
      assert.is_true(isInt(w.qty), id .. ": qty")
      assert.truthy(w.faction == nil or w.faction == "Alliance" or w.faction == "Horde", id .. ": faction")
    end
  end)

  it("rewards cover the writ tiers", function()
    local sealed = { Journeyman = 262888, Expert = 262889, Artisan = 262890 }
    for tier, id in pairs(sealed) do
      local r = Rewards[tier]
      assert.is_table(r, tier)
      assert.is_not_nil(r.pouchItem, tier .. ": pouchItem")
      assert.is_not_nil(r.pouchCopper, tier .. ": pouchCopper")
      assert.is_not_nil(r.rep, tier .. ": rep")
      assert.equals(id, r.sealedWrit, tier .. ": sealedWrit")
    end
  end)

  it("carries the 2026-12-08 hotfix values", function()
    assert.equals("1.60.1.71346", Meta.clientBuild)
    assert.same({ "1.60.1.71309" }, Meta.equivalentBuilds)
    assert.is_string(Meta.sources.hotfixes)
    local want = { Journeyman = { 175, 6972 }, Expert = { 225, 18773 }, Artisan = { 300, 45141 } }
    for tier, v in pairs(want) do
      assert.equals(v[1], Rewards[tier].rep, tier .. ": rep")
      assert.equals(v[2], Rewards[tier].pouchCopper, tier .. ": pouchCopper")
      assert.equals("L", Rewards[tier].conf.rep, tier .. ": rep conf")
      assert.equals("U", Rewards[tier].conf.pouchCopper, tier .. ": pouchCopper conf")
    end
    assert.equals(20, Rewards.Expert.minLevel)
    assert.equals(35, Rewards.Artisan.minLevel)
    assert.equals("once", Rewards.writs.rule)
    assert.same({ rep = 3000, favor = 25, crates = 3, item = 262888 },
      { rep = Rewards.youreHired.rep, favor = Rewards.youreHired.favor,
        crates = Rewards.youreHired.crates, item = Rewards.youreHired.item })
    assert.same({ rep = 4000, favor = 30, writs = 3, choice = { 262888, 262889, 262890 } },
      { rep = Rewards.specialDeliveries.rep, favor = Rewards.specialDeliveries.favor,
        writs = Rewards.specialDeliveries.writs, choice = Rewards.specialDeliveries.choice })
  end)

  it("tracked set carries the right levels and quantities", function()
    for id, c in pairs(Crates) do
      assert.same({ level = 0, maxNeededQty = 1 }, Tracked[id], "crate " .. id)
      for _, o in ipairs(c.options) do
        local t = Tracked[o.item]
        assert.is_table(t, "option " .. o.item)
        assert.equals(1, t.level, "option level " .. o.item)
        assert.is_true(t.maxNeededQty >= o.qty, "option qty " .. o.item)
      end
    end
    for id, w in pairs(Writs) do
      assert.same({ level = 0, maxNeededQty = 1 }, Tracked[id], "writ " .. id)
      local t = Tracked[w.item]
      assert.is_table(t, "writ item " .. w.item)
      assert.equals(1, t.level, "writ item level " .. w.item)
      assert.is_true(t.maxNeededQty >= w.qty, "writ item qty " .. w.item)
    end
    for _, tier in ipairs({ "Journeyman", "Expert", "Artisan" }) do
      local id = Rewards[tier].sealedWrit
      assert.same({ level = 0, maxNeededQty = 1 }, Tracked[id], "sealed writ " .. id)
    end
    for id, t in pairs(Tracked) do
      assert.is_true(isInt(t.maxNeededQty), id .. ": maxNeededQty")
      assert.is_true(isInt(t.level, 0) and t.level <= 5, id .. ": level")
    end
  end)

  it("craft-route mode is consistent", function()
    assert.is_boolean(Meta.craftRoute)
    local route = Meta.craftRoute
    assert.equals(route, next(Recipes) ~= nil, "Recipes vs craftRoute")
    assert.equals(route, next(Vendor) ~= nil, "Vendor vs craftRoute")
    local deep = false
    for _, t in pairs(Tracked) do
      if t.level >= 2 then deep = true; break end
    end
    assert.equals(route, deep, "Tracked levels vs craftRoute")
    if not route then
      local items = {}
      for _, c in pairs(Crates) do
        for _, o in ipairs(c.options) do items[o.item] = true end
      end
      for _, w in pairs(Writs) do items[w.item] = true end
      assert.equals(183 + count(items), Meta.counts.tracked)
    end
  end)

  it("Recipes/Vendor records are well formed", function()
    for item, variants in pairs(Recipes) do
      assert.is_true(Tracked[item] ~= nil and Tracked[item].level >= 1 and Tracked[item].level <= 4,
        "recipe " .. item .. ": tracked level")
      assert.is_true(#variants > 0, "recipe " .. item .. ": variants")
      for _, r in ipairs(variants) do
        for _, g in ipairs(r.reagents) do
          assert.is_not_nil(Tracked[g.item], "recipe " .. item .. ": reagent " .. tostring(g.item))
        end
        assert.is_true(r.yield >= 1, "recipe " .. item .. ": yield")
        assert.is_true(r.yieldMax >= r.yield, "recipe " .. item .. ": yieldMax")
      end
    end
    for item, v in pairs(Vendor) do
      assert.is_not_nil(Tracked[item], "vendor " .. item .. ": tracked")
      assert.is_true(v.price > 0, "vendor " .. item .. ": price")
    end
    assert.equals(count(Recipes), Meta.counts.recipes)
    assert.equals(count(Vendor), Meta.counts.vendor)
  end)

  it("AHZones and Fees are well formed", function()
    for id, z in pairs(Data.AHZones) do
      assert.equals("Neutral", z.house, id .. ": house")
      assert.is_string(z.zone, id .. ": zone")
      assert.is_string(z.subzone, id .. ": subzone")
    end
    for _, name in ipairs({ "Alliance", "Horde", "Neutral" }) do
      local f = Data.Fees[name]
      assert.is_table(f, name)
      assert.is_true(f.cut >= 0 and f.cut < 1, name .. ": cut")
    end
  end)

  it("Meta.counts matches the table sizes", function()
    assert.equals(count(Crates), Meta.counts.crates)
    assert.equals(count(Writs), Meta.counts.writs)
    assert.equals(count(Recipes), Meta.counts.recipes)
    assert.equals(count(Vendor), Meta.counts.vendor)
    assert.equals(count(Tracked), Meta.counts.tracked)
  end)
end)
