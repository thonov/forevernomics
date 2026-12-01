local addon = require("helpers.addon")

-- At the next login the account file loads as the empty table the last save wrote (DB "emptied" text).
local function emptiedCopy(items, date)
  return "Forevernomics: saved price data is empty, but this character last saw " .. items .. " items, saved "
    .. date .. [[. The good data may now be only in WTF\Account\<account>\SavedVariables\Forevernomics.lua.bak, ]]
    .. [[and the next /reload, logout or exit overwrites that file. Copy Forevernomics.lua.bak to a safe folder ]]
    .. [[now, before any /reload, logout or exit. Then exit the game and copy it from the safe folder over ]]
    .. [[Forevernomics.lua before logging in again.]]
end

local LOSS = { char = { dbMarker = { savedAt = 1795910400, items = 512 } } }

describe("Init", function()
  it("subscribes the lifecycle events at load", function()
    local _, fake = addon.boot()
    local ctl = fake.ctl
    for _, e in ipairs({ "ADDON_LOADED", "PLAYER_LOGIN", "PLAYER_LOGOUT", "AUCTION_HOUSE_SHOW",
                         "AUCTION_HOUSE_CLOSED" }) do
      assert.is_true(ctl.registered[e], e)
    end
    assert.is_nil(ctl.slash.FOREVERNOMICS)
  end)

  it("ignores other addons' ADDON_LOADED", function()
    local ns, fake = addon.boot()
    fake.ctl.fire("ADDON_LOADED", "Blizzard_AuctionHouseUI")
    assert.is_nil(ns.DB.db)
    assert.is_nil(fake.ctl.slash.FOREVERNOMICS)
  end)

  it("own ADDON_LOADED loads the DB, stamps the version and registers /fn", function()
    local ns, fake = addon.boot()
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    assert.equals("0.1.0", ns.VERSION)
    assert.same({ "/fn", "/forevernomics" }, fake.ctl.slash.FOREVERNOMICS.commands)
    assert.is_nil(fake.ctl.registered.ADDON_LOADED)
  end)

  it("reads ns.API when an event fires, not when Init loaded", function()
    local ns, fake = addon.boot()
    ns.API = setmetatable({ GetAddOnField = function() return "9.9.9" end }, { __index = fake })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    assert.equals("9.9.9", ns.VERSION)
    ns.API = setmetatable({ GetPlayerGUID = function() return "Player-0000-00000002" end }, { __index = fake })
    fake.ctl.fire("PLAYER_LOGIN")
    assert.is_not_nil(fake.ctl.state.saved.db.chars["Player-0000-00000002"])
  end)

  it("version falls back to dev", function()
    local ns, fake = addon.boot({ addonFields = { Forevernomics = {} } })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    assert.equals("dev", ns.VERSION)
  end)

  it("cold-start loss warns at login", function()
    local _, fake = addon.boot({ saved = LOSS })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    fake.ctl.fire("PLAYER_LOGIN")
    assert.equals(1, fake.ctl.printed[1]:find("Forevernomics: saved price data did not load.", 1, true))
  end)

  it("logout after a loss keeps the marker", function()
    local _, fake = addon.boot({ saved = LOSS })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    fake.ctl.advance(60)
    fake.ctl.fire("PLAYER_LOGOUT")
    assert.equals(512, fake.ctl.state.saved.char.dbMarker.items)
  end)

  it("the warning repeats at the next login", function()
    local _, fake = addon.boot({ saved = { char = { dbMarker = { savedAt = 1795910400, items = 512 } } } })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    fake.ctl.advance(60)
    fake.ctl.fire("PLAYER_LOGOUT")
    local _, fake2 = addon.boot({ saved = fake.ctl.state.saved })
    fake2.ctl.fire("ADDON_LOADED", "Forevernomics")
    assert.equals(emptiedCopy(512, "2026-11-29 00:00"), fake2.ctl.printed[1])
  end)

  it("logout refreshes the marker", function()
    local prices = { [1] = { PvP = { Alliance = { [1] = {}, [2] = {}, [3] = {} } } } }
    local _, fake = addon.boot({ saved = { db = { prices = prices },
      char = { dbMarker = { savedAt = 1795910400, items = 3 } } } })
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    fake.ctl.advance(60)
    fake.ctl.fire("PLAYER_LOGOUT")
    assert.equals(1795996860, fake.ctl.state.saved.char.dbMarker.savedAt)
  end)

  it("PLAYER_LOGIN records the character", function()
    local _, fake = addon.boot()
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    fake.ctl.fire("PLAYER_LOGIN")
    assert.is_not_nil(fake.ctl.state.saved.db.chars["Player-0000-00000001"])
  end)

  it("tracks the Auction House open state", function()
    local ns, fake = addon.boot()
    fake.ctl.fire("AUCTION_HOUSE_SHOW")
    assert.is_true(ns.State.ahOpen)
    fake.ctl.fire("AUCTION_HOUSE_CLOSED")
    assert.is_false(ns.State.ahOpen)
  end)
end)
