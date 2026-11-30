local addon = require("helpers.addon")

local function load(globals)
  local ns, env = addon.load({ files = { "Core/Constants.lua", "Core/API.lua" }, sandbox = { globals = globals } })
  return ns.API, env
end

describe("Core/API.lua", function()
  it("GetItem maps GetItemInfo positions", function()
    local API = load({ C_Item = { GetItemInfo = function()
      return "Copper Bar", "link", 1, 5, 0, "Trade Goods", "Metal", 200, "", 133217, 10, 7, 7, 0
    end } })
    assert.same({ name = "Copper Bar", quality = 1, bindType = 0, stackCount = 200, sellPrice = 10 },
      API.GetItem(2840))
  end)

  it("GetItem requests uncached items", function()
    local requested
    local API = load({ C_Item = {
      GetItemInfo = function() return nil end,
      RequestLoadItemDataByID = function(id) requested = id end,
    } })
    assert.is_nil(API.GetItem(2840))
    assert.are.equal(2840, requested)
  end)

  it("RegisterSlash sets SLASH globals and SlashCmdList", function()
    local API, env = load({ SlashCmdList = {} })
    local handler = function() end
    API.RegisterSlash("FOREVERNOMICS", { "/fn", "/forevernomics" }, handler)
    assert.are.equal("/fn", env.SLASH_FOREVERNOMICS1)
    assert.are.equal("/forevernomics", env.SLASH_FOREVERNOMICS2)
    assert.are.equal(handler, env.SlashCmdList.FOREVERNOMICS)
  end)

  it("wrappers return nil instead of throwing", function()
    local API = load({})
    assert.same({}, API.GetGameRules())
    assert.is_nil(API.IsCommodity(264011))
    assert.is_nil(API.GetRegionName())
    assert.is_nil(API.CommodityDeposit(2840, 1, 1))
  end)

  it("missing namespaces and nil results never throw", function()
    local API = load({})
    assert.is_nil(API.GetMapName(1453))
    assert.is_nil(API.GetFaction(2586))
    assert.is_nil(API.GetItemTooltipLines(2840))
    assert.is_nil(API.EventExists("X"))
    assert.same({}, API.GetNpc())
    API = load({ C_Map = { GetMapInfo = function() return nil end } })
    assert.is_nil(API.GetMapName(1453))
    API = load({ Auctionator = {} })
    assert.same({ auctionatorAPIv1 = false, tsmAPI = false }, API.GetPriceAddons())
  end)

  it("Print escapes pipes", function()
    local sent
    local API = load({ DEFAULT_CHAT_FRAME = { AddMessage = function(_, text) sent = text end } })
    API.Print("a | b |4x;")
    assert.are.equal("a || b ||4x;", sent)
  end)

  it("GetAddOnNames lists name and title", function()
    local API = load({ C_AddOns = {
      GetNumAddOns = function() return 2 end,
      GetAddOnInfo = function(i) return "A" .. i, "Title " .. i end,
    } })
    assert.same({ { name = "A1", title = "Title 1" }, { name = "A2", title = "Title 2" } }, API.GetAddOnNames())
  end)

  it("IsCommodity is nil while item key info is pending", function()
    local info
    local API = load({ C_AuctionHouse = {
      MakeItemKey = function(id) return { itemID = id } end,
      GetItemKeyInfo = function() return info end,
    } })
    assert.is_nil(API.IsCommodity(2840))
    info = { isCommodity = false }
    assert.is_false(API.IsCommodity(2840))
  end)

  it("SendCommoditySearch sorts by price", function()
    local sorts, third
    local API = load({
      Enum = { AuctionHouseSortOrder = { Price = 0 } },
      C_AuctionHouse = {
        MakeItemKey = function(id) return { itemID = id } end,
        SendSearchQuery = function(_, s, t) sorts, third = s, t end,
      },
    })
    local ok = API.SendCommoditySearch(2840)
    assert.is_true(ok)
    assert.are.equal(0, sorts[1].sortOrder)
    assert.is_false(sorts[1].reverseSort)
    assert.is_false(third)
  end)

  it("tooltip lines skip secret values", function()
    local API = load({
      C_TooltipInfo = { GetItemByID = function()
        return { lines = { { leftText = "Copper Bar" }, { leftText = "hidden" } } }
      end },
      issecretvalue = function(v) return v == "hidden" end,
    })
    assert.same({ "Copper Bar" }, API.GetItemTooltipLines(2840))
  end)

  it("tooltip lines are pending (nil) when empty or only the loading placeholder", function()
    local lines
    local globals = { C_TooltipInfo = { GetItemByID = function() return { lines = lines } end } }
    local API = load(globals)
    lines = {}
    assert.is_nil(API.GetItemTooltipLines(2840))
    lines = { { leftText = "Retrieving item information" } }
    assert.is_nil(API.GetItemTooltipLines(2840))
    lines = { { leftText = "Copper Bar" } }
    assert.same({ "Copper Bar" }, API.GetItemTooltipLines(2840))
    globals.RETRIEVING_ITEM_INFO = "Lade Gegenstandsinformationen"
    API = load(globals)
    lines = { { leftText = "Lade Gegenstandsinformationen" } }
    assert.is_nil(API.GetItemTooltipLines(2840))
  end)

  it("GetCommodityResults sums loaded quantities", function()
    local API = load({ C_AuctionHouse = {
      GetCommoditySearchResultsQuantity = function() return 500 end,
      GetNumCommoditySearchResults = function() return 2 end,
      GetCommoditySearchResultInfo = function(_, i) return { quantity = i == 1 and 20 or 30 } end,
      HasFullCommoditySearchResults = function() return false end,
    } })
    assert.same({ total = 500, rows = 2, sumLoaded = 50, full = false }, API.GetCommodityResults(2840))
  end)
end)
