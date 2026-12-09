local dev = require("helpers.dev_addon")

local function kind(ns, k)
  local out = {}
  for _, r in ipairs(ns.Store.db.records) do
    if r.kind == k then out[#out + 1] = r end
  end
  return out
end

local function changes(ns) return kind(ns, "change") end

local WATCH = { items = { 248767 }, currencies = { 3402 }, factions = { 2587 }, spells = { 1225485 } }

local function state(extra)
  local s = {
    checklist = { watch = WATCH },
    money = 1000, currencies = { [3402] = { name = "Merchant's Favor", quantity = 10 } },
    factions = { [2587] = { name = "Durotar Supply and Logistics", reaction = 5, standing = 3000 } },
    items = { [248767] = 1 },
  }
  for k, v in pairs(extra or {}) do s[k] = v end
  return s
end

local function boot(extra)
  local ns, fake = dev.boot(state(extra))
  fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev"); fake.ctl.fire("PLAYER_LOGIN"); fake.ctl.advance(3)
  return ns, fake
end

describe("change recorder", function()
  local function booted() return boot() end

  it("records one change per window with every delta", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.items[248767] = 0; fake.ctl.fire("BAG_UPDATE_DELAYED")
    s.money = 1750; fake.ctl.fire("PLAYER_MONEY")
    s.currencies[3402].quantity = 25; fake.ctl.fire("CURRENCY_DISPLAY_UPDATE")
    fake.ctl.fire("QUEST_TURNED_IN", 91901, 0, 750)
    fake.ctl.advance(2)
    local recs = changes(ns)
    assert.equal(1, #recs)
    assert.same({ money = 750, favor = 15, items = { [248767] = -1 }, quests = { 91901 }, merchant = false,
                  diplomat = false, standing = { [2587] = 5 } }, recs[1].data)
  end)

  it("records rep deltas, the reaction after and the diplomat spell", function()
    local ns, fake = boot({ spells = { [1225485] = true } })
    local f = fake.ctl.state.factions[2587]
    f.standing = 3050; f.reaction = 6; fake.ctl.fire("UPDATE_FACTION")
    fake.ctl.advance(2)
    local recs = changes(ns)
    assert.equal(1, #recs)
    assert.same({ rep = { [2587] = 50 }, standing = { [2587] = 6 }, merchant = false, diplomat = true }, recs[1].data)
  end)

  it("records the Legacy talent ranks read when the window closes", function()
    local watch = { items = { 248767 }, currencies = { 3402 }, factions = { 2587 }, spells = { 1225485, 1225456 } }
    local ns, fake = boot({ checklist = { watch = watch }, spells = { [1225485] = true },
                            legacy = { [1225485] = 5 } })
    fake.ctl.state.legacy[1225456] = 2   -- changed after login: the close reads it
    local f = fake.ctl.state.factions[2587]
    f.standing = 3055; fake.ctl.fire("UPDATE_FACTION")
    fake.ctl.advance(2)
    assert.same({ [1225485] = 5, [1225456] = 2 }, changes(ns)[1].data.talents)
    fake.ctl.state.legacy = {}           -- readable, nothing found: no talents field
    f.standing = 3105; fake.ctl.fire("UPDATE_FACTION")
    fake.ctl.advance(2)
    assert.is_nil(changes(ns)[2].data.talents)
  end)

  it("pushes the window close back on each change", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.money = 1100; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(1.5)
    s.money = 1300; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(1.5)
    assert.equal(0, #changes(ns))
    fake.ctl.advance(0.5)
    local recs = changes(ns)
    assert.equal(1, #recs)
    assert.equal(300, recs[1].data.money)
  end)

  it("starts a new record after the window closes", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.money = 1100; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    s.money = 1050; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    local recs = changes(ns)
    assert.equal(2, #recs)
    assert.equal(100, recs[1].data.money)
    assert.equal(-50, recs[2].data.money)
  end)

  it("records nothing when nothing watched changed", function()
    local ns, fake = booted()
    fake.ctl.fire("PLAYER_MONEY"); fake.ctl.fire("BAG_UPDATE_DELAYED"); fake.ctl.fire("UPDATE_FACTION")
    fake.ctl.state.items[999] = 4; fake.ctl.fire("BAG_UPDATE_DELAYED")
    fake.ctl.advance(5)
    assert.equal(0, #changes(ns))
  end)

  it("ignores changes before the baseline is taken", function()
    local ns, fake = dev.boot(state())
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev"); fake.ctl.fire("PLAYER_LOGIN")
    fake.ctl.state.money = 5000; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(10)
    assert.equal(0, #changes(ns))
  end)

  it("records a quest turn-in with no value change", function()
    local ns, fake = booted()
    fake.ctl.fire("QUEST_TURNED_IN", 94004, 0, 0)
    fake.ctl.advance(2)
    local d = changes(ns)[1].data
    assert.same({ 94004 }, d.quests)
    assert.is_nil(d.money); assert.is_nil(d.favor); assert.is_nil(d.items); assert.is_nil(d.rep)
  end)

  it("records the titles of turned-in quests whose title is known", function()
    local ns, fake = boot({ questTitles = { [95001] = "You're Hired!" } })
    fake.ctl.fire("QUEST_TURNED_IN", 95001, 0, 0)
    fake.ctl.fire("QUEST_TURNED_IN", 95002, 0, 0)
    fake.ctl.advance(2)
    local d = changes(ns)[1].data
    assert.same({ 95001, 95002 }, d.quests)
    assert.same({ [95001] = "You're Hired!" }, d.titles)
  end)

  it("reads a title at the window close when it was unknown at the turn-in", function()
    local ns, fake = booted()
    fake.ctl.fire("QUEST_TURNED_IN", 95003, 0, 0)
    fake.ctl.state.questTitles[95003] = "Special Deliveries"
    fake.ctl.advance(2)
    assert.same({ [95003] = "Special Deliveries" }, changes(ns)[1].data.titles)
  end)

  it("records no titles when none is known", function()
    local ns, fake = booted()
    fake.ctl.fire("QUEST_TURNED_IN", 94004, 0, 0)
    fake.ctl.advance(2)
    assert.is_nil(changes(ns)[1].data.titles)
  end)

  it("flags a merchant that was open during the window", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.money = 900; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.fire("MERCHANT_SHOW"); fake.ctl.fire("MERCHANT_CLOSED")
    fake.ctl.advance(5)
    s.money = 800; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    local recs = changes(ns)
    assert.equal(2, #recs)
    assert.is_true(recs[1].data.merchant)
    assert.is_false(recs[2].data.merchant)
  end)

  it("survives an API that returns nothing", function()
    local ns, fake = booted()
    fake.GetMoney = function() return nil end
    fake.GetCurrency = function() return nil end
    fake.GetFaction = function() return nil end
    fake.GetItemCount = function() return nil end
    fake.ctl.fire("PLAYER_MONEY"); fake.ctl.fire("QUEST_TURNED_IN", 1)
    fake.ctl.advance(5)
    assert.equal(0, #ns.Store.db.errors)
    assert.same({ quests = { 1 }, merchant = false, diplomat = false, standing = { [2587] = 5 } }, changes(ns)[1].data)
  end)

  it("carries the last known value over a nil read", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.currencies[3402].quantity = 25; fake.ctl.fire("CURRENCY_DISPLAY_UPDATE")
    local real = fake.GetMoney
    fake.GetMoney = function() fake.GetMoney = real; return nil end
    fake.ctl.fire("BAG_UPDATE_DELAYED")
    s.money = 1750; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    local recs = changes(ns)
    assert.equal(1, #recs)
    assert.equal(750, recs[1].data.money)
    assert.equal(15, recs[1].data.favor)
  end)

  it("writes nothing when a value goes back to its start inside the window", function()
    local ns, fake = booted()
    local s = fake.ctl.state
    s.money = 1100; fake.ctl.fire("PLAYER_MONEY")
    s.money = 1000; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    assert.equal(0, #changes(ns))
    s.money = 1200; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    assert.equal(200, changes(ns)[1].data.money)
  end)

  it("keeps the window open on any event while values differ from its start", function()
    local ns, fake = booted()
    fake.ctl.state.money = 1100; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(1)
    fake.ctl.fire("BAG_UPDATE_DELAYED")
    fake.ctl.advance(1.5)
    assert.equal(0, #changes(ns))
    fake.ctl.advance(0.5)
    assert.equal(1, #changes(ns))
  end)

  it("watches nothing without a checklist", function()
    local ns, fake = boot({ checklist = false })
    fake.ctl.state.money = 5; fake.ctl.fire("PLAYER_MONEY")
    fake.ctl.advance(5)
    assert.same({ money = -995, merchant = false, diplomat = false }, changes(ns)[1].data)
    assert.equal(0, #ns.Store.db.errors)
  end)
end)

describe("merchant recorder", function()
  it("records merchant items", function()
    local items = { { item = 3372, price = 40, stack = 1 }, { item = 2320, price = 10, stack = 1 } }
    local ns, fake = boot({ merchantItems = items })
    fake.ctl.fire("MERCHANT_SHOW")
    assert.equal(0, #kind(ns, "merchant"))
    fake.ctl.advance(0.5)
    local recs = kind(ns, "merchant")
    assert.equal(1, #recs)
    assert.same({ items = items }, recs[1].data)
  end)

  it("records nothing when the merchant closed first", function()
    local ns, fake = boot({ merchantItems = { { item = 3372, price = 40, stack = 1 } } })
    fake.ctl.fire("MERCHANT_SHOW"); fake.ctl.fire("MERCHANT_CLOSED")
    fake.ctl.advance(1)
    assert.equal(0, #kind(ns, "merchant"))
  end)
end)

describe("AH recorder", function()
  local LOC = { map = 1434, mapName = "Stranglethorn Vale", zone = "Stranglethorn Vale",
                realZone = "Stranglethorn Vale", subZone = "Booty Bay" }

  it("records the AH and runs the AH probe a second later", function()
    local ns, fake = boot({ location = LOC })
    local calls = {}
    ns.Actions = { RunSlash = function(args, opts)
      calls[#calls + 1] = args
      assert.same({ keepLast = true }, opts) -- the user's last Run stays in "Last output"
    end }
    fake.ctl.fire("AUCTION_HOUSE_SHOW")
    local recs = kind(ns, "ah")
    assert.equal(1, #recs)
    assert.same(LOC, recs[1].data)
    fake.ctl.advance(0.5)
    assert.same({}, calls)
    fake.ctl.advance(0.5)
    assert.same({ "probe ah" }, calls)
  end)

  it("skips the probe without Actions or once the AH closed", function()
    local ns, fake = boot({ location = LOC })
    fake.ctl.fire("AUCTION_HOUSE_SHOW")
    fake.ctl.advance(2)
    local calls = {}
    ns.Actions = { RunSlash = function(args) calls[#calls + 1] = args end }
    fake.ctl.fire("AUCTION_HOUSE_SHOW"); fake.ctl.fire("AUCTION_HOUSE_CLOSED")
    fake.ctl.advance(2)
    assert.same({}, calls)
    assert.equal(2, #kind(ns, "ah"))
  end)

  it("records a listing with the AH's map", function()
    local ns, fake = boot({ location = LOC })
    fake.ctl.fire("AUCTION_HOUSE_SHOW")
    fake.ctl.post({ item = 2840, name = "Copper Bar", qty = 1, unitPrice = 10000 })
    fake.ctl.post({ item = 2589, name = "Linen Cloth", qty = 2, buyout = 500 })
    local recs = kind(ns, "listing")
    assert.equal(2, #recs)
    assert.same({ item = 2840, name = "Copper Bar", qty = 1, unitPrice = 10000, map = 1434, subZone = "Booty Bay" },
                recs[1].data)
    assert.same({ item = 2589, name = "Linen Cloth", qty = 2, buyout = 500, map = 1434, subZone = "Booty Bay" },
                recs[2].data)
  end)

  it("records a listing without a location once the AH closed", function()
    local ns, fake = boot({ location = LOC })
    fake.ctl.fire("AUCTION_HOUSE_SHOW"); fake.ctl.fire("AUCTION_HOUSE_CLOSED")
    fake.ctl.post({ item = 2840, name = "Copper Bar", qty = 1, unitPrice = 10000 })
    assert.same({ item = 2840, name = "Copper Bar", qty = 1, unitPrice = 10000 }, kind(ns, "listing")[1].data)
  end)
end)

describe("invoice recorder", function()
  local SALE = { invoiceType = "seller", itemName = "Copper Bar", buyer = "Grok", sender = "Booty Bay Auction House",
                 bid = 10000, buyout = 10000, deposit = 60, consignment = 500, count = 1 }

  it("records each invoice once per session", function()
    local other = {}
    for k, v in pairs(SALE) do other[k] = v end
    other.sender = "Orgrimmar Auction House"
    local ns, fake = boot({ invoices = { SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE"); fake.ctl.fire("MAIL_INBOX_UPDATE")
    fake.ctl.state.invoices = { SALE, other }
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    local recs = kind(ns, "invoice")
    assert.equal(2, #recs)
    assert.same(SALE, recs[1].data)
    assert.equal("Booty Bay Auction House", recs[1].data.sender)
    assert.same(other, recs[2].data)
  end)

  it("records nothing new for the same inbox after a reload", function()
    local _, fake = boot({ invoices = { SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    local ns2, fake2 = dev.boot(state({ db = fake.ctl.state.db, invoices = { SALE }, now = fake.ctl.state.now + 60 }))
    fake2.ctl.fire("ADDON_LOADED", "!ForevernomicsDev"); fake2.ctl.fire("PLAYER_LOGIN"); fake2.ctl.advance(3)
    fake2.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(1, #kind(ns2, "invoice"))
    local records = ns2.Store.Since(ns2.Store.Session())
    for _, r in ipairs(records) do assert.not_equal("invoice", r.kind) end
  end)

  it("records two identical invoices in one inbox scan twice", function()
    local ns, fake = boot({ invoices = { SALE, SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE"); fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(2, #kind(ns, "invoice"))
    fake.ctl.state.invoices = { SALE }
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(2, #kind(ns, "invoice"))
  end)

  it("prunes seen invoice keys older than 31 days at load", function()
    local now = 1795996800
    local db = { schema = 1, records = {}, errors = {}, seenInvoices = {
      ["Thon-Realm"] = { ["old#1"] = now - 32 * 86400, ["new#1"] = now - 86400 },
      ["Gone-Realm"] = { ["old#1"] = now - 40 * 86400 },
    } }
    local ns, fake = dev.boot(state({ db = db, now = now }))
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    assert.same({ ["Thon-Realm"] = { ["new#1"] = now - 86400 } }, ns.Store.db.seenInvoices)
  end)

  it("frees the key of a taken mail after a complete scan", function()
    local ns, fake = boot({ invoices = { SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    fake.ctl.state.invoices = {}
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    fake.ctl.state.invoices = { SALE }
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(2, #kind(ns, "invoice"))
  end)

  it("keeps the keys after an incomplete scan", function()
    -- shown < total
    local ns, fake = boot({ invoices = { SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    fake.ctl.state.invoices, fake.ctl.state.inboxTotal = {}, 1
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    fake.ctl.state.invoices, fake.ctl.state.inboxTotal = { SALE }, nil
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(1, #kind(ns, "invoice"))
    -- a mail whose header could not be read
    local ns2, fake2 = boot({ invoices = { SALE } })
    fake2.ctl.fire("MAIL_INBOX_UPDATE")
    fake2.ctl.state.invoices, fake2.ctl.state.inboxCount, fake2.ctl.state.inboxReadable = {}, 1, 0
    fake2.ctl.fire("MAIL_INBOX_UPDATE")
    fake2.ctl.state.invoices, fake2.ctl.state.inboxCount, fake2.ctl.state.inboxReadable = { SALE }, nil, nil
    fake2.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(1, #kind(ns2, "invoice"))
  end)

  it("frees only the taken one of two identical mails", function()
    local ns, fake = boot({ invoices = { SALE, SALE } })
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(2, #kind(ns, "invoice"))
    fake.ctl.state.invoices = { SALE }
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(2, #kind(ns, "invoice"))
    fake.ctl.state.invoices = { SALE, SALE }
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(3, #kind(ns, "invoice"))
  end)

  it("records no invoice while the character or realm is unknown", function()
    local ns, fake = boot({ invoices = { SALE }, identity = { faction = "Horde", build = "1.60.1.71139" } })
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(0, #kind(ns, "invoice"))
    assert.is_nil(ns.Store.db.seenInvoices)
  end)

  it("survives no invoice list", function()
    local ns, fake = boot()
    fake.GetInvoices = function() return nil end
    fake.ctl.fire("MAIL_INBOX_UPDATE")
    assert.equal(0, #kind(ns, "invoice"))
    assert.equal(0, #ns.Store.db.errors)
  end)
end)

describe("profession recorder", function()
  local BS = { profession = "Mining", recipes = {
    { spell = 2659, item = 2841, yieldMin = 2, yieldMax = 2, reagents = { { item = 2840, qty = 1 }, { item = 3576, qty = 1 } } },
  } }

  it("records an open profession once per recipe set", function()
    local ns, fake = boot({ openRecipes = BS })
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.fire("TRADE_SKILL_LIST_UPDATE")
    assert.equal(0, #kind(ns, "recipes"))
    fake.ctl.advance(0.5)
    local recs = kind(ns, "recipes")
    assert.equal(1, #recs)
    assert.same(BS, recs[1].data)
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(1)
    assert.equal(1, #kind(ns, "recipes"))
    local more = { profession = "Mining", recipes = { BS.recipes[1],
      { spell = 3304, item = 3577, yieldMin = 1, yieldMax = 1, reagents = { { item = 2776, qty = 1 } } } } }
    fake.ctl.state.openRecipes = more
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(1)
    assert.equal(2, #kind(ns, "recipes"))
    -- The same set in another order is not new.
    fake.ctl.state.openRecipes = { profession = "Mining", recipes = { more.recipes[2], more.recipes[1] } }
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(1)
    assert.equal(2, #kind(ns, "recipes"))
  end)

  it("reads the window once per burst of updates", function()
    local _, fake = boot({ openRecipes = BS })
    local reads, real = 0, fake.GetOpenRecipes
    fake.GetOpenRecipes = function() reads = reads + 1; return real() end
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(0.3)
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(0.3)
    assert.equal(0, reads)
    fake.ctl.advance(0.2)
    assert.equal(1, reads)
  end)

  it("records nothing while no recipe list is readable", function()
    local ns, fake = boot()
    fake.ctl.fire("TRADE_SKILL_LIST_UPDATE"); fake.ctl.advance(1)
    assert.equal(0, #kind(ns, "recipes"))
  end)
end)

describe("quest recorder", function()
  it("records accepted quests with the writs in bags", function()
    local watch = { items = {}, currencies = {}, factions = {}, spells = {}, writs = { 264136, 264139 } }
    local ns, fake = boot({ checklist = { watch = watch }, items = { [264136] = 1 } })
    fake.ctl.fire("QUEST_ACCEPTED", 94336)
    local recs = kind(ns, "quest")
    assert.equal(1, #recs)
    assert.same({ accepted = 94336, writs = { [264136] = 1 } }, recs[1].data)
  end)

  it("leaves out an empty writ map", function()
    local ns, fake = boot()
    fake.ctl.fire("QUEST_ACCEPTED", 94004)
    assert.same({ accepted = 94004 }, kind(ns, "quest")[1].data)
  end)

  it("records the title of an accepted quest when it is known", function()
    local ns, fake = boot({ questTitles = { [95001] = "You're Hired!" } })
    fake.ctl.fire("QUEST_ACCEPTED", 95001)
    assert.same({ accepted = 95001, title = "You're Hired!" }, kind(ns, "quest")[1].data)
  end)
end)
