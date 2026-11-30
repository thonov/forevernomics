local _, ns = ...

-- The game boundary (design §7): the only file that touches game globals. Every wrapper is thin,
-- uncached and guarded, so it never throws; nil means "unknown or pending".
local API = {}
ns.API = API

-- Runs a closure under pcall and passes on at most four return values.
local function safe(fn)
  local ok, a, b, c, d = pcall(fn)
  if ok then return a, b, c, d end
end

local frame, eventHandler

-- Events ------------------------------------------------------------------------------------------

function API.SetEventHandler(fn)
  eventHandler = fn
  safe(function()
    if not frame then
      frame = CreateFrame("Frame")
      frame:SetScript("OnEvent", function(_, event, ...)
        if eventHandler then eventHandler(event, ...) end
      end)
    end
  end)
end

function API.RegisterEvent(event)
  safe(function() frame:RegisterEvent(event) end)
end

function API.UnregisterEvent(event)
  safe(function() frame:UnregisterEvent(event) end)
end

function API.After(sec, fn)
  safe(function() C_Timer.After(sec, fn) end)
end

-- Slash commands, saved variables, chat, errors ----------------------------------------------------

function API.RegisterSlash(key, commands, handler)
  for i = 1, #commands do
    _G["SLASH_" .. key .. i] = commands[i]
  end
  SlashCmdList[key] = handler
end

function API.LoadSaved()
  return safe(function() return ForevernomicsDB, ForevernomicsChar end)
end

function API.StoreSaved(db, char)
  ForevernomicsDB = db
  ForevernomicsChar = char
end

function API.Print(text)
  DEFAULT_CHAT_FRAME:AddMessage((tostring(text):gsub("|", "||")))
end

function API.ReportError(err)
  safe(function() geterrorhandler()(err) end)
end

-- Time -----------------------------------------------------------------------------------------------

function API.Now()
  return safe(function() return GetServerTime() end)
end

function API.GetTime()
  return safe(function() return GetTime() end)
end

function API.FormatDate(epoch)
  return safe(function() return date("%Y-%m-%d %H:%M", epoch) end)
end

-- Addons and client --------------------------------------------------------------------------------

function API.GetAddOnField(addon, field)
  return safe(function() return C_AddOns.GetAddOnMetadata(addon, field) end)
end

function API.IsAddOnLoaded(addon)
  return safe(function() return select(2, C_AddOns.IsAddOnLoaded(addon)) == true end) == true
end

function API.GetAddOnTocInterface(addon)
  return safe(function() return C_AddOns.GetAddOnInterfaceVersion(addon) end)
end

function API.GetAddOnNames()
  return safe(function()
    local list = {}
    for i = 1, C_AddOns.GetNumAddOns() do
      local name, title = C_AddOns.GetAddOnInfo(i)
      list[#list + 1] = { name = name, title = title }
    end
    return list
  end) or {}
end

function API.EventExists(name)
  return safe(function() return C_EventUtils.IsEventValid(name) end)
end

function API.GetBuildInfo()
  return safe(function()
    local version, build, buildDate, interface = GetBuildInfo()
    return { version = version, build = build, date = buildDate, interface = interface }
  end) or {}
end

function API.GetProject()
  return {
    id = safe(function() return WOW_PROJECT_ID end),
    camelot = safe(function() return WOW_PROJECT_CAMELOT end),
  }
end

function API.HasSecretValues()
  return safe(function() return issecretvalue ~= nil end) == true
end

function API.GetPriceAddons()
  return {
    auctionatorAPIv1 = safe(function() return Auctionator.API.v1 ~= nil end) == true,
    tsmAPI = safe(function() return TSM_API ~= nil end) == true,
  }
end

-- Realm, player and zone -----------------------------------------------------------------------------

function API.GetRegion()
  return safe(function() return GetCurrentRegion() end)
end

function API.GetRegionName()
  return safe(function() return GetCurrentRegionName() end)
end

function API.GetRealm()
  return {
    name = safe(function() return GetRealmName() end),
    normalized = safe(function() return GetNormalizedRealmName() end),
    id = safe(function() return GetRealmID() end),
  }
end

function API.GetGameRules()
  return {
    hardcore = safe(function() return C_GameRules.IsHardcoreActive() end),
    selfFound = safe(function() return C_PlayerInfo.IsSelfFoundActive() end),
    warMode = safe(function() return C_PvP.IsWarModeActive() end),
  }
end

function API.GetPlayerFaction()
  return safe(function() return (UnitFactionGroup("player")) end)
end

function API.GetPlayerGUID()
  return safe(function() return UnitGUID("player") end)
end

function API.GetPlayerMapID()
  return safe(function() return C_Map.GetBestMapForUnit("player") end)
end

function API.GetMapName(id)
  return safe(function() return C_Map.GetMapInfo(id).name end)
end

function API.GetZoneTexts()
  return {
    zone = safe(function() return GetZoneText() end),
    realZone = safe(function() return GetRealZoneText() end),
    subZone = safe(function() return GetSubZoneText() end),
  }
end

function API.GetNpc()
  return {
    guid = safe(function() return UnitGUID("npc") end),
    name = safe(function() return (UnitName("npc")) end),
  }
end

-- Quests, spells, currencies, reputations ----------------------------------------------------------

function API.IsQuestCompleted(id)
  return safe(function() return C_QuestLog.IsQuestFlaggedCompleted(id) end) == true
end

function API.GetSecondsUntilDailyReset()
  return safe(function() return C_DateAndTime.GetSecondsUntilDailyReset() end)
end

function API.IsSpellKnown(id)
  return safe(function() return C_SpellBook.IsSpellKnown(id) end)
end

function API.GetCurrency(id)
  return safe(function()
    local info = C_CurrencyInfo.GetCurrencyInfo(id)
    return {
      quantity = info.quantity,
      isAccountWide = info.isAccountWide,
      isAccountTransferable = info.isAccountTransferable,
    }
  end)
end

function API.GetFaction(id)
  return safe(function()
    return {
      isAccountWide = C_Reputation.IsAccountWideReputation(id),
      standing = C_Reputation.GetFactionDataByID(id).currentStanding,
    }
  end)
end

-- Items and Auction House ----------------------------------------------------------------------------

function API.GetItem(id)
  local item = safe(function()
    local info = { C_Item.GetItemInfo(id) }
    if info[1] == nil then return nil end
    return { name = info[1], quality = info[3], bindType = info[14], stackCount = info[8], sellPrice = info[11] }
  end)
  if item == nil then
    safe(function() C_Item.RequestLoadItemDataByID(id) end)
  end
  return item
end

function API.GetItemTooltipLines(id)
  return safe(function()
    local isSecret = rawget(_G, "issecretvalue")
    local lines = {}
    for _, line in ipairs(C_TooltipInfo.GetItemByID(id).lines) do
      local text = line.leftText
      if type(text) == "string" and not (isSecret and isSecret(text)) then
        lines[#lines + 1] = text
      end
    end
    -- No lines, or only the client's loading placeholder, means the item data is still pending.
    local placeholder = rawget(_G, "RETRIEVING_ITEM_INFO")
    if type(placeholder) ~= "string" then placeholder = "Retrieving item information" end
    if #lines == 0 or (#lines == 1 and lines[1] == placeholder) then return nil end
    return lines
  end)
end

function API.IsCommodity(id)
  return safe(function()
    local info = C_AuctionHouse.GetItemKeyInfo(C_AuctionHouse.MakeItemKey(id))
    if info == nil then return nil end
    return info.isCommodity
  end)
end

function API.SupportsCopperValues()
  return safe(function() return C_AuctionHouse.SupportsCopperValues() end)
end

function API.GetDurationLabels()
  return {
    [1] = safe(function() return AUCTION_DURATION_ONE end),
    [2] = safe(function() return AUCTION_DURATION_TWO end),
    [3] = safe(function() return AUCTION_DURATION_THREE end),
  }
end

function API.CommodityDeposit(id, duration, qty)
  return safe(function() return C_AuctionHouse.CalculateCommodityDeposit(id, duration, qty) end)
end

function API.SendCommoditySearch(id)
  local ok, err = pcall(function()
    local sorts = { { sortOrder = Enum.AuctionHouseSortOrder.Price, reverseSort = false } }
    C_AuctionHouse.SendSearchQuery(C_AuctionHouse.MakeItemKey(id), sorts, false)
  end)
  if ok then return true end
  return false, err
end

function API.GetCommodityResults(id)
  local rows = safe(function() return C_AuctionHouse.GetNumCommoditySearchResults(id) end)
  return {
    total = safe(function() return C_AuctionHouse.GetCommoditySearchResultsQuantity(id) end),
    rows = rows,
    sumLoaded = safe(function()
      local sum = 0
      for i = 1, rows do
        sum = sum + C_AuctionHouse.GetCommoditySearchResultInfo(id, i).quantity
      end
      return sum
    end),
    full = safe(function() return C_AuctionHouse.HasFullCommoditySearchResults(id) end),
  }
end
