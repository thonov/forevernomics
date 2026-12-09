local dev = require("helpers.dev_addon")

local function loadAPI(globals)
  local ns = require("helpers.addon").load({ files = { "API.lua" }, dir = dev.DIR, name = dev.NAME,
                                              sandbox = { globals = globals or {} } })
  return ns.API
end

describe("API.lua recorder reads", function()
  it("returns nothing, and never throws, without the game", function()
    local API = loadAPI()
    assert.is_nil(API.GetMoney())
    assert.is_nil(API.GetCurrency(3402))
    assert.is_nil(API.GetFaction(2587))
    assert.is_nil(API.GetItemCount(1))
    assert.is_false(API.IsSpellKnown(1225485))
    assert.is_nil(API.LegacyRanks({ 1225485 }))
    assert.same({}, API.GetAHLocation())
    assert.same({}, (API.GetInvoices()))
    assert.same({}, API.GetMerchantItems())
    assert.is_nil(API.GetOpenRecipes())
    API.HookAuctionPosts(function() end)
  end)

  it("maps currency and faction data", function()
    local API = loadAPI({
      C_CurrencyInfo = { GetCurrencyInfo = function(id) if id == 3402 then return { name = "Favor", quantity = 7, x = 1 } end end },
      C_Reputation = { GetFactionDataByID = function() return { name = "DSL", reaction = 5, currentStanding = 3000 } end },
    })
    assert.same({ name = "Favor", quantity = 7 }, API.GetCurrency(3402))
    assert.is_nil(API.GetCurrency(1))
    assert.same({ name = "DSL", reaction = 5, standing = 3000 }, API.GetFaction(2587))
  end)

  -- Legacy trees as C_Traits shows them: 1189 holds Diplomat (rank 3 of 5, 4 staged), a node that throws and a
  -- choice node whose chosen entry is not 888; 1187 holds Performance Bonus at rank 0 and a definition that only
  -- overrides Diplomat; 1188 is not loaded yet.
  local function traits()
    local nodes = {
      [1187] = { 1, 6 }, [1189] = { 2, 3, 4, 5 },
    }
    local info = {
      [1] = { activeRank = 0, entryIDs = { 11 } },
      [2] = { activeRank = 3, currentRank = 4, entryIDs = { 21 } },
      [4] = { activeRank = 1, entryIDs = { 41 } },
      [5] = { activeRank = 2, entryIDs = { 51, 52 }, activeEntry = { entryID = 51, rank = 2 } },
      [6] = { activeRank = 5, entryIDs = { 61 } },
    }
    local defs = { [11] = { spellID = 1225456 }, [21] = { spellID = 1225485 }, [41] = { spellID = 777 },
                   [51] = { spellID = 777 }, [52] = { spellID = 888 }, [61] = { spellID = 9, overriddenSpellID = 1225485 } }
    return {
      C_Traits = {
        GetConfigIDByTreeID = function(tree) if nodes[tree] then return tree * 10 end end,
        GetTreeNodes = function(tree) return nodes[tree] end,
        GetNodeInfo = function(config, node)
          if node == 3 then error("no such node") end
          assert(config == ((node == 1 or node == 6) and 11870 or 11890))
          return info[node]
        end,
        GetEntryInfo = function(_, entry) return { definitionID = entry } end,
        GetDefinitionInfo = function(def) return defs[def] end,
      },
    }
  end

  it("reads Legacy talent ranks by spell from the talent trees", function()
    local API = loadAPI(traits())
    assert.same({ [1225485] = 3, [1225456] = 0 }, API.LegacyRanks({ 1225485, 1225456, 555, 888 }))
    assert.same({ [777] = 2 }, API.LegacyRanks({ 777 }))   -- found at ranks 1 and 2: the highest
    assert.same({}, API.LegacyRanks({}))
    local none = loadAPI({ C_Traits = { GetConfigIDByTreeID = function() return nil end } })
    assert.is_nil(none.LegacyRanks({ 1225485 }))   -- not loaded yet: unknown, not rank 0
  end)

  it("reads the AH location like Core/API.lua", function()
    local API = loadAPI({
      C_Map = { GetBestMapForUnit = function() return 1434 end, GetMapInfo = function() return { name = "STV" } end },
      GetZoneText = function() return "Z" end, GetRealZoneText = function() return "RZ" end,
      GetSubZoneText = function() return "Booty Bay" end,
    })
    assert.same({ map = 1434, mapName = "STV", zone = "Z", realZone = "RZ", subZone = "Booty Bay" }, API.GetAHLocation())
  end)

  it("hooks both auction posts once and reads the item", function()
    local hooks, reported = {}, {}
    local API = loadAPI({
      hooksecurefunc = function(t, name, fn) hooks[#hooks + 1] = { t = t, name = name, fn = fn } end,
      C_AuctionHouse = {},
      C_Item = { DoesItemExist = function(loc) return loc.ok end, GetItemID = function() return 2840 end,
                 GetItemName = function() return "Copper Bar" end },
      geterrorhandler = function() return function(msg) reported[#reported + 1] = msg end end,
    })
    local got = {}
    API.HookAuctionPosts(function(p) got[#got + 1] = p end)
    API.HookAuctionPosts(function() error("listener broke", 0) end)
    assert.equals(2, #hooks)
    assert.equals("PostCommodity", hooks[1].name)
    assert.equals("PostItem", hooks[2].name)
    hooks[1].fn({ ok = true }, 1, 5, 100)
    hooks[2].fn({ ok = false }, 1, 1, 50, 900)
    assert.same({ { item = 2840, name = "Copper Bar", qty = 5, unitPrice = 100 },
                  { name = "Copper Bar", qty = 1, buyout = 900 } }, got)
    assert.same({ "listener broke", "listener broke" }, reported)
  end)

  it("retries a post hook that failed and adds a listener once", function()
    local hooks, fail = {}, true
    local API = loadAPI({
      hooksecurefunc = function(_, name, fn)
        if fail then error("not yet") end
        hooks[#hooks + 1] = { name = name, fn = fn }
      end,
      C_AuctionHouse = {},
    })
    local got = 0
    local listener = function() got = got + 1 end
    API.HookAuctionPosts(listener)
    assert.equals(0, #hooks)
    fail = false
    API.HookAuctionPosts(listener)
    API.HookAuctionPosts(listener)
    assert.equals(2, #hooks)
    hooks[1].fn({}, 1, 1, 5)
    assert.equals(1, got)
  end)

  it("reads the inbox counts", function()
    assert.same({ 2, 5 }, { loadAPI({ GetInboxNumItems = function() return 2, 5 end }).GetInboxNumItems() })
    assert.same({}, { loadAPI().GetInboxNumItems() })
  end)

  it("counts the mails scanned and those with a readable header", function()
    local API = loadAPI({
      GetInboxNumItems = function() return 3, 3 end,
      GetInboxInvoiceInfo = function() return nil end,
      GetInboxHeaderInfo = function(i) if i ~= 2 then return nil, nil, "Someone" end end,
    })
    local list, scanned, readable = API.GetInvoices()
    assert.same({}, list)
    assert.equals(3, scanned)
    assert.equals(2, readable)
  end)

  it("lists only invoice mails, with the sender", function()
    local API = loadAPI({
      GetInboxNumItems = function() return 3, 3 end,
      GetInboxInvoiceInfo = function(i)
        if i == 2 then return nil end
        if i == 3 then error("broken mail") end
        return "seller", "Copper Bar", "Grok", 10, 20, 3, 1, 0, 0, 0, 4
      end,
      GetInboxHeaderInfo = function() return nil, nil, "Booty Bay Auction House" end,
    })
    assert.same({ { invoiceType = "seller", itemName = "Copper Bar", buyer = "Grok", sender = "Booty Bay Auction House",
                    bid = 10, buyout = 20, deposit = 3, consignment = 1, count = 4 } }, (API.GetInvoices()))
  end)

  it("lists merchant items, skipping a nil ID and marking extended costs", function()
    local infos = {
      { price = 40, stackCount = 1, hasExtendedCost = false },
      nil,
      { price = 0, stackCount = 1, hasExtendedCost = true, currencyID = 3402 },
      { price = 0, stackCount = 1, hasExtendedCost = true },
    }
    local API = loadAPI({
      GetMerchantNumItems = function() return 4 end,
      GetMerchantItemID = function(i) if i ~= 2 then return 100 + i end end,
      C_MerchantFrame = { GetItemInfo = function(i) return infos[i] end },
    })
    assert.same({ { item = 101, price = 40, stack = 1 }, { item = 103, price = 0, stack = 1, currency = 3402 },
                  { item = 104, price = 0, stack = 1, currency = 0 } }, API.GetMerchantItems())
  end)

  local function tradeSkill(over)
    local t = {
      IsDataSourceChanging = function() return false end,
      IsTradeSkillLinked = function() return false end,
      IsTradeSkillGuild = function() return false end,
      IsNPCCrafting = function() return false end,
      GetChildProfessionInfo = function() return { professionID = 0 } end,
      GetBaseProfessionInfo = function() return { professionID = 186, professionName = "Mining" } end,
      GetFilteredRecipeIDs = function() return { 2659, 2660, 2661, 2662 } end,
      GetRecipeInfo = function(id) return { learned = id ~= 2660 } end,
      GetRecipeSchematic = function(id)
        if id == 2661 then return { quantityMin = 1, quantityMax = 1, reagentSlotSchematics = {} } end
        if id == 2662 then error("bad recipe") end
        return { outputItemID = 2841, quantityMin = 2, quantityMax = 2, reagentSlotSchematics = {
          { reagentType = 1, dataSlotType = 1, quantityRequired = 1, reagents = { { itemID = 2840 } } },
          { reagentType = 0, dataSlotType = 1, quantityRequired = 1, reagents = { { itemID = 9999 } } },
          { reagentType = 1, dataSlotType = 1, quantityRequired = 1, reagents = { { itemID = 3576 } } },
        } }
      end,
    }
    for k, v in pairs(over or {}) do t[k] = v end
    return { C_TradeSkillUI = t,
             Enum = { CraftingReagentType = { Basic = 1 }, TradeskillSlotDataType = { Reagent = 1 } } }
  end

  it("reads the open profession's learned recipes with Basic reagents", function()
    local API = loadAPI(tradeSkill())
    assert.same({ profession = "Mining", recipes = {
      { spell = 2659, item = 2841, yieldMin = 2, yieldMax = 2, reagents = { { item = 2840, qty = 1 }, { item = 3576, qty = 1 } } },
    } }, API.GetOpenRecipes())
  end)

  it("reads no recipes from a linked window or while the data source changes", function()
    assert.is_nil(loadAPI(tradeSkill({ IsTradeSkillLinked = function() return true end })).GetOpenRecipes())
    assert.is_nil(loadAPI(tradeSkill({ IsDataSourceChanging = function() return true end })).GetOpenRecipes())
    assert.is_nil(loadAPI(tradeSkill({ IsNPCCrafting = function() return true end })).GetOpenRecipes())
  end)
end)

describe("API.lua actions and panel", function()
  it("returns nothing, and never throws, without the game", function()
    local API = loadAPI()
    assert.same({ false, "Forevernomics is not loaded" }, { API.RunFnSlash("version") })
    assert.is_nil(API.GetCurrencyName(3402))
    assert.is_nil(API.GetFactionName(2587))
    assert.is_false(API.HookChat(function() end))
    assert.is_nil(API.CreatePanel({}))
  end)

  it("runs /fn under pcall", function()
    local got
    local API = loadAPI({ SlashCmdList = { FOREVERNOMICS = function(args) got = args end } })
    assert.same({ true }, { API.RunFnSlash("probe ah") })
    assert.equals("probe ah", got)
    local broken = loadAPI({ SlashCmdList = { FOREVERNOMICS = function() error("slash broke", 0) end },
                             debugstack = function() return "game stack" end })
    assert.same({ false, "slash broke", "game stack" }, { broken.RunFnSlash("x") })
  end)

  it("reads currency and faction names", function()
    local API = loadAPI({
      C_CurrencyInfo = { GetCurrencyInfo = function(id) if id == 3402 then return { name = "Favor" } end end },
      C_Reputation = { GetFactionDataByID = function(id) if id == 2587 then return { name = "DSL" } end end },
    })
    assert.equals("Favor", API.GetCurrencyName(3402))
    assert.is_nil(API.GetCurrencyName(1))
    assert.equals("DSL", API.GetFactionName(2587))
    assert.is_nil(API.GetFactionName(2586))
  end)

  it("reads a quest title, nil while unknown, and never throws", function()
    assert.is_nil(loadAPI().QuestTitle(94004))
    local API = loadAPI({
      C_QuestLog = { GetTitleForQuestID = function(id)
        if id == 1 then return "You're Hired!" end
        if id == 2 then return "" end
        if id == 3 then error("no quest", 0) end
        if id == 4 then return 7 end
      end },
    })
    assert.equals("You're Hired!", API.QuestTitle(1))
    assert.is_nil(API.QuestTitle(2))
    assert.is_nil(API.QuestTitle(3))
    assert.is_nil(API.QuestTitle(4))
    assert.is_nil(API.QuestTitle(5))
  end)

  it("hooks the chat frame once and passes each message on", function()
    local hooks, reported = {}, {}
    local chat = {}
    local API = loadAPI({
      DEFAULT_CHAT_FRAME = chat,
      hooksecurefunc = function(t, name, fn) hooks[#hooks + 1] = { t = t, name = name, fn = fn } end,
      geterrorhandler = function() return function(msg) reported[#reported + 1] = msg end end,
    })
    local got = {}
    assert.is_true(API.HookChat(function(text) got[#got + 1] = text end))
    assert.is_true(API.HookChat(function() error("second listener is not added", 0) end))
    assert.equals(1, #hooks)
    assert.equals(chat, hooks[1].t)
    assert.equals("AddMessage", hooks[1].name)
    hooks[1].fn(chat, "hello", 1, 1, 1)
    assert.same({ "hello" }, got)
    assert.same({}, reported)
  end)

  it("does not try again to make a panel that failed", function()
    local calls = 0
    local API = loadAPI({ CreateFrame = function() calls = calls + 1; error("no frames") end, UIParent = {} })
    assert.is_nil(API.CreatePanel({}))
    assert.is_nil(API.CreatePanel({}))
    assert.equals(1, calls)
  end)

  it("reports an error of the chat listener", function()
    local hook, reported = nil, {}
    local API = loadAPI({
      DEFAULT_CHAT_FRAME = {},
      hooksecurefunc = function(_, _, fn) hook = fn end,
      geterrorhandler = function() return function(msg) reported[#reported + 1] = msg end end,
    })
    assert.is_true(API.HookChat(function() error("listener broke", 0) end))
    hook({}, "hello")
    assert.same({ "listener broke" }, reported)
  end)
end)
