local _, ns = ...

-- The helper's game boundary: the only helper file that touches game globals. Every wrapper is thin,
-- uncached and guarded, so it never throws; nil means "unknown".
local API = {}
ns.API = API

local HELPER = "!ForevernomicsDev"
local FN = "Forevernomics"

-- Runs a closure under pcall and passes on at most four return values.
local function safe(fn)
  local ok, a, b, c, d = pcall(fn)
  if ok then return a, b, c, d end
end

-- A secret value (12.x client) must never be stored or compared; it becomes a marker string.
local function safeString(v)
  local secret = safe(function() return issecretvalue ~= nil and issecretvalue(v) end)
  if secret then return "<secret>" end
  local ok, text = pcall(tostring, v)
  if ok and type(text) == "string" then return text end
  return "<unprintable>"
end
API.SafeString = safeString

local frame, eventHandler

-- Events and timers ---------------------------------------------------------------------------------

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

function API.After(sec, fn)
  safe(function() C_Timer.After(sec, fn) end)
end

function API.Now()
  return safe(function() return GetServerTime() end)
end

-- Saved variables ---------------------------------------------------------------------------------------

function API.LoadDB()
  return safe(function() return ForevernomicsDevDB end)
end

function API.StoreDB(db)
  safe(function() ForevernomicsDevDB = db end)
end

-- Identity and versions -----------------------------------------------------------------------------------

function API.GetIdentity()
  return {
    char = safe(function() return (UnitName("player")) end),
    realm = safe(function() return GetRealmName() end),
    faction = safe(function() return (UnitFactionGroup("player")) end),
    build = safe(function()
      local version, build = GetBuildInfo()
      return version .. "." .. build
    end),
  }
end

function API.GetHelperVersion()
  return safe(function() return C_AddOns.GetAddOnMetadata(HELPER, "Version") end)
end

function API.GetFnVersion()
  return safe(function() return C_AddOns.GetAddOnMetadata(FN, "Version") end)
end

-- Forevernomics registers SlashCmdList.FOREVERNOMICS at its own ADDON_LOADED (Core/Slash.lua).
function API.IsFnLoaded()
  return safe(function() return SlashCmdList.FOREVERNOMICS ~= nil end) == true
end

-- Errors ------------------------------------------------------------------------------------------------

-- Chains onto the current error handler: onError(msg, stack) runs under pcall (its arguments too), then
-- the previous handler always gets the original arguments.
function API.InstallErrorHandler(onError)
  safe(function()
    local prev = geterrorhandler()
    seterrorhandler(function(msg, ...)
      -- Level 4 starts at the erroring frame: 1 is this closure, 2 is pcall (a C frame counts as a
      -- level), 3 is the handler the client called, 4 is where the error was raised.
      pcall(function() onError(safeString(msg), safeString(debugstack(4))) end)
      return prev(msg, ...)
    end)
  end)
end

-- The current call stack as text, or nil. level counts as for debugstack from API.Stack's caller; the
-- pcall frame may add a line at the top (best effort, the stack is for people).
function API.Stack(level)
  local ok, text = pcall(debugstack, (level or 1) + 1)
  if ok then return safeString(text) end
end

-- Hands an error to the game's current error handler, so it shows in game.
function API.ReportError(msg)
  safe(function() geterrorhandler()(msg) end)
end

-- Slash command and chat ----------------------------------------------------------------------------------

function API.RegisterSlash(fn)
  safe(function()
    SLASH_FNDEV1 = "/fnd"
    SlashCmdList.FNDEV = fn
  end)
end

function API.Print(text)
  safe(function() DEFAULT_CHAT_FRAME:AddMessage((tostring(text):gsub("|", "||"))) end)
end

-- Recorder reads (each fact under its own guard; nil or a missing field means "unknown") -------------------

function API.GetMoney()
  return safe(function() return GetMoney() end)
end

function API.GetCurrency(id)
  return safe(function()
    local info = C_CurrencyInfo.GetCurrencyInfo(id)
    if info then return { name = info.name, quantity = info.quantity } end
  end)
end

function API.GetFaction(id)
  return safe(function()
    local info = C_Reputation.GetFactionDataByID(id)
    if info then return { name = info.name, reaction = info.reaction, standing = info.currentStanding } end
  end)
end

-- Bag count (bags only, the call's default).
function API.GetItemCount(id)
  return safe(function() return C_Item.GetItemCount(id) end)
end

function API.IsSpellKnown(id)
  return safe(function() return C_SpellBook.IsSpellKnown(id) end) == true
end

-- The player's location, as Core/API.lua and probe P04 read it.
function API.GetAHLocation()
  local map = safe(function() return C_Map.GetBestMapForUnit("player") end)
  return {
    map = map,
    mapName = safe(function() return C_Map.GetMapInfo(map).name end),
    zone = safe(function() return GetZoneText() end),
    realZone = safe(function() return GetRealZoneText() end),
    subZone = safe(function() return GetSubZoneText() end),
  }
end

local function itemOf(loc)
  local id = safe(function()
    if C_Item.DoesItemExist(loc) then return C_Item.GetItemID(loc) end
  end)
  local name = safe(function() return C_Item.GetItemName(loc) end)
  return id, name
end

local hooked = {} -- C_AuctionHouse method name -> true once its post-hook is installed
local postListeners = {}

local function notifyPost(post)
  for _, fn in ipairs(postListeners) do
    local ok, err = pcall(fn, post)
    if not ok then API.ReportError(err) end
  end
end

local function hookPost(method, toPost)
  if hooked[method] then return end
  local ok = pcall(function()
    hooksecurefunc(C_AuctionHouse, method, function(...) notifyPost(toPost(...)) end)
  end)
  if ok then hooked[method] = true end
end

-- fn({ item, name, qty, unitPrice|buyout }) after each auction post. Blizzard calls both through the
-- C_AuctionHouse table, so a post-hook sees every post. Each hook is installed once, after it succeeds;
-- a later call retries a hook that failed. A listener is added once.
function API.HookAuctionPosts(fn)
  local known = false
  for _, listener in ipairs(postListeners) do
    if listener == fn then known = true end
  end
  if not known then postListeners[#postListeners + 1] = fn end
  hookPost("PostCommodity", function(item, _, quantity, unitPrice)
    local id, name = itemOf(item)
    return { item = id, name = name, qty = quantity, unitPrice = unitPrice }
  end)
  hookPost("PostItem", function(item, _, quantity, _, buyout)
    local id, name = itemOf(item)
    return { item = id, name = name, qty = quantity, buyout = buyout }
  end)
end

-- shown, total: the mails the client has loaded and the mails on the server.
function API.GetInboxNumItems()
  return safe(function() return GetInboxNumItems() end)
end

-- invoices, scanned, readable: every invoice mail in the inbox (one unreadable mail is skipped, not the
-- whole list), the number of mails scanned and how many of them had a readable header (a sender).
-- Deviation from the plan's Verified API line: a mail is an invoice when GetInboxInvoiceInfo(i) gives an
-- invoiceType, and GetInboxText is not called, because it can mark the mail as read.
function API.GetInvoices()
  local out, readable = {}, 0
  local n = safe(function() return (GetInboxNumItems()) end) or 0
  for i = 1, n do
    local sender = safe(function() return (select(3, GetInboxHeaderInfo(i))) end)
    if sender ~= nil then readable = readable + 1 end
    local inv = safe(function()
      local invoiceType, itemName, buyer, bid, buyout, deposit, consignment, _, _, _, count = GetInboxInvoiceInfo(i)
      if invoiceType == nil then return nil end
      return {
        invoiceType = invoiceType, itemName = itemName, buyer = buyer, sender = sender,
        bid = bid, buyout = buyout, deposit = deposit, consignment = consignment, count = count,
      }
    end)
    if inv then out[#out + 1] = inv end
  end
  return out, n, readable
end

-- The open merchant's items. price is per stack lot; currency is the currency ID of an extended cost, or 0
-- for an extended cost that is not a currency (items), so a reader never takes such a price as gold only.
function API.GetMerchantItems()
  local out = {}
  local n = safe(function() return GetMerchantNumItems() end) or 0
  for i = 1, n do
    local id = safe(function() return GetMerchantItemID(i) end)
    if id then
      local entry = { item = id }
      safe(function()
        local info = C_MerchantFrame.GetItemInfo(i)
        if not info then return end
        entry.price, entry.stack = info.price, info.stackCount
        if info.currencyID and info.currencyID ~= 0 then
          entry.currency = info.currencyID
        elseif info.hasExtendedCost then
          entry.currency = 0
        end
      end)
      out[#out + 1] = entry
    end
  end
  return out
end

local function flag(fn)
  return safe(fn) == true
end

local function recipeOf(id)
  local info = C_TradeSkillUI.GetRecipeInfo(id)
  if not (info and info.learned) then return nil end
  local schematic = C_TradeSkillUI.GetRecipeSchematic(id, false)
  if not (schematic and schematic.outputItemID) then return nil end
  local reagents = {}
  for _, slot in ipairs(schematic.reagentSlotSchematics or {}) do
    if slot.reagentType == Enum.CraftingReagentType.Basic and slot.dataSlotType == Enum.TradeskillSlotDataType.Reagent
      and slot.reagents and slot.reagents[1] then
      reagents[#reagents + 1] = { item = slot.reagents[1].itemID, qty = slot.quantityRequired }
    end
  end
  return { spell = id, item = schematic.outputItemID, yieldMin = schematic.quantityMin,
           yieldMax = schematic.quantityMax, reagents = reagents }
end

-- The player's own open profession window: { profession, recipes } with the learned recipes that make an
-- item, or nil while the data source changes, for a linked, guild or NPC window, or when unreadable.
function API.GetOpenRecipes()
  if flag(function() return C_TradeSkillUI.IsDataSourceChanging() end)
    or flag(function() return C_TradeSkillUI.IsTradeSkillLinked() end)
    or flag(function() return C_TradeSkillUI.IsTradeSkillGuild() end)
    or flag(function() return C_TradeSkillUI.IsNPCCrafting() end) then
    return nil
  end
  local profession = safe(function()
    local info = C_TradeSkillUI.GetChildProfessionInfo()
    if not info or info.professionID == 0 then info = C_TradeSkillUI.GetBaseProfessionInfo() end
    return info.parentProfessionName or info.professionName
  end)
  local recipeIDs = safe(function() return C_TradeSkillUI.GetFilteredRecipeIDs() end)
  if not profession or type(recipeIDs) ~= "table" then return nil end
  local recipes = {}
  for _, id in ipairs(recipeIDs) do
    local recipe = safe(function() return recipeOf(id) end)
    if recipe then recipes[#recipes + 1] = recipe end
  end
  return { profession = profession, recipes = recipes }
end
