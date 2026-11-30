local addon = require("helpers.addon")

local NOW, M = 1795996800, 1795910400
local GUID = "Player-0000-00000001"

local function P3()
  return { [1] = { PvP = { Alliance = { [2840] = { min = 10 }, [2841] = { min = 5 } }, Neutral = { [2840] = {} } } } }
end

-- The account file did not load this session (dbWas ~= "table").
local function lostCopy(items, date)
  return "forevernomics: saved price data did not load. This character last saw " .. items .. " items, saved "
    .. date .. [[. Now, before any /reload, logout or exit, alt-tab out and copy forevernomics.lua and ]]
    .. [[forevernomics.lua.bak from WTF\Account\<account>\SavedVariables to a safe folder. Then exit the game ]]
    .. [[(no /reload, no character switch). Before logging in again, copy the saved forevernomics.lua back over ]]
    .. [[forevernomics.lua, or the saved forevernomics.lua.bak if that file is missing or empty.]]
end

-- The account file loaded as a table, but empty while the marker says it held items.
local function emptiedCopy(items, date)
  return "forevernomics: saved price data is empty, but this character last saw " .. items .. " items, saved "
    .. date .. [[. The good data may now be only in WTF\Account\<account>\SavedVariables\forevernomics.lua.bak, ]]
    .. [[and the next /reload, logout or exit overwrites that file. Copy forevernomics.lua.bak to a safe folder ]]
    .. [[now, before any /reload, logout or exit. Then exit the game and copy it from the safe folder over ]]
    .. [[forevernomics.lua before logging in again.]]
end

local function newerCopy(a, b)
  return "forevernomics: saved data comes from a newer version (schema " .. a .. "; this version reads schema "
    .. b .. "). It is kept unchanged, but some values may not show correctly."
end

local function repairedCopy(list)
  return "forevernomics: some saved data had an unexpected format and was set aside (" .. list
    .. "). Prices may need a new scan."
end

describe("DB", function()
  local ns, fake, DB
  local function load(saved)
    ns, fake = addon.boot({ saved = saved })
    ns.VERSION = "0.1.0"
    DB = ns.DB
    return DB.Load()
  end
  local function saved() return fake.ctl.state.saved end

  it("CountItems counts entries across regions, rulesets and houses", function()
    ns = addon.boot()
    assert.equals(3, ns.DB.CountItems({ prices = P3() }))
    assert.equals(0, ns.DB.CountItems({ prices = { [1] = "junk" } }))
    assert.equals(0, ns.DB.CountItems(nil))
  end)

  it("first run", function()
    local st = load({})
    assert.equals("first-run", st.verdict)
    assert.equals(1, saved().db.schema)
    assert.equals("table", type(saved().db.prices))
    assert.same({ savedAt = NOW, items = 0 }, saved().char.dbMarker)
    assert.equals(0, #fake.ctl.printed)
  end)

  it("ok", function()
    local st = load({ db = { schema = 1, prices = P3(), savedAt = M }, char = { dbMarker = { savedAt = M, items = 3 } } })
    assert.equals("ok", st.verdict)
    assert.equals(0, #fake.ctl.printed)
    assert.same({ savedAt = NOW, items = 3 }, saved().char.dbMarker)
    assert.equals("0.1.0", saved().db.addonVersion)
  end)

  describe("LOST", function()
    local function lost()
      return load({ char = { dbMarker = { savedAt = M, items = 512 } } })
    end

    it("when the account DB is nil", function()
      local st = lost()
      assert.equals("LOST", st.verdict)
      assert.is_true(DB.lost)
      assert.equals(lostCopy(512, "2026-11-29 00:00"), fake.ctl.printed[1])
      assert.same({ savedAt = M, items = 512 }, saved().char.dbMarker)
    end)

    it("still warns when the marker date cannot be formatted", function()
      local st
      assert.has_no.errors(function()
        st = load({ char = { dbMarker = { savedAt = 1e300, items = 5 } } })
      end)
      assert.equals("LOST", st.verdict)
      assert.equals("forevernomics: saved price data did not load", fake.ctl.printed[1]:sub(1, 44))
    end)

    it("when the account DB is an empty table", function()
      local st = load({ db = { prices = {} }, char = { dbMarker = { savedAt = M, items = 512 } } })
      assert.equals("LOST", st.verdict)
      assert.equals("table", st.dbWas)
      assert.equals(emptiedCopy(512, "2026-11-29 00:00"), fake.ctl.printed[1])
    end)

    it("when the account DB is invalid", function()
      local st = load({ db = "corrupt", char = { dbMarker = { savedAt = M, items = 512 } } })
      assert.equals("LOST", st.verdict)
      assert.equals(lostCopy(512, "2026-11-29 00:00"), fake.ctl.printed[1])
    end)

    it("keeps the marker while the account DB is still empty after a loss", function()
      lost()
      fake.ctl.advance(60)
      DB.Touch()
      assert.same({ savedAt = M, items = 512 }, saved().char.dbMarker)
      assert.is_true(DB.lost)
    end)

    it("Touch after data returns clears the loss", function()
      lost()
      DB.db.prices[1] = { PvP = { Alliance = { [2840] = { min = 1 } } } }
      DB.Touch()
      assert.same({ savedAt = NOW, items = 1 }, saved().char.dbMarker)
      assert.is_false(DB.lost)
    end)
  end)

  it("reset", function()
    local st = load({ char = { dbMarker = { savedAt = M, items = 0 } } })
    assert.equals("reset", st.verdict)
    assert.equals(0, #fake.ctl.printed)
  end)

  it("invalid account DB", function()
    local st = load({ db = "corrupt" })
    assert.equals("invalid", st.dbWas)
    assert.equals("first-run", st.verdict)
    assert.equals(1, saved().db.schema)
  end)

  it("partial account DB", function()
    load({ db = { schema = 1, prices = P3() } })
    assert.equals("table", type(saved().db.settings))
    assert.equals("table", type(saved().db.chars))
    assert.equals(3, DB.CountItems(saved().db))
    assert.equals(10, saved().db.prices[1].PvP.Alliance[2840].min)
  end)

  it("missing prices container", function()
    local st = load({ db = { schema = 1 } })
    assert.equals("table", type(saved().db.prices))
    assert.same({}, st.repaired)
    assert.equals(0, #fake.ctl.printed)
  end)

  it("wrong-typed containers are set aside", function()
    local st = load({ db = { schema = 1, prices = "junk", chars = 5 }, char = { probeLog = "x" } })
    assert.equals("table", type(saved().db.prices))
    assert.equals("junk", saved().db.corrupt.prices)
    assert.equals(5, saved().db.corrupt.chars)
    assert.equals("x", saved().char.corrupt.probeLog)
    assert.same({ "db.prices", "db.chars", "char.probeLog" }, st.repaired)
    assert.equals(repairedCopy("db.prices, db.chars, char.probeLog"), fake.ctl.printed[1])
    assert.has_no.errors(function() DB.CheckCharacter(GUID) end)
  end)

  it("non-number schema", function()
    local st
    assert.has_no.errors(function() st = load({ db = { schema = "x", prices = {} } }) end)
    assert.equals(1, saved().db.schema)
    assert.equals("x", saved().db.corrupt.schema)
    assert.is_false(st.newerSchema)
  end)

  it("schema -1e12 is set aside, not migrated from", function()
    local st
    assert.has_no.errors(function() st = load({ db = { schema = -1e12, prices = {} } }) end)
    assert.equals(1, saved().db.schema)
    assert.equals(-1e12, saved().db.corrupt.schema)
    assert.is_false(st.newerSchema)
    assert.same({ "db.schema" }, st.repaired)
  end)

  it("schema that is not an integer >= 1 is set aside", function()
    for _, bad in ipairs({ 0, 0.5, 1.5 }) do
      local st
      assert.has_no.errors(function() st = load({ db = { schema = bad, prices = {} } }) end)
      assert.equals(1, saved().db.schema)
      assert.equals(bad, saved().db.corrupt.schema)
      assert.is_false(st.newerSchema)
      assert.same({ "db.schema" }, st.repaired)
    end
  end)

  it("malformed marker", function()
    local st = load({ char = { dbMarker = { savedAt = "x", items = 3 } } })
    assert.equals("first-run", st.verdict)
    assert.is_nil(st.markerItems)
  end)

  it("invalid character file", function()
    local st = load({ char = 42 })
    assert.equals("invalid", st.charWas)
    assert.equals("table", type(saved().char))
  end)

  it("newer schema is kept and warned", function()
    local st = load({ db = { schema = 2, prices = {} } })
    assert.is_true(st.newerSchema)
    assert.equals(2, saved().db.schema)
    assert.equals(newerCopy(2, 1), fake.ctl.printed[1])
  end)

  it("CheckCharacter detects a lost character file", function()
    local st = load({ db = { schema = 1, prices = {}, chars = { [GUID] = M } } })
    DB.CheckCharacter(GUID)
    assert.is_true(st.charLost)
  end)

  it("CheckCharacter records a new character", function()
    local st = load({})
    DB.CheckCharacter(GUID)
    assert.equals(NOW, saved().db.chars[GUID])
    assert.is_false(st.charLost)
    assert.has_no.errors(function() DB.CheckCharacter(nil) end)
  end)
end)
