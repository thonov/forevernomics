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
local installedHandler -- the helper's handler, once handed to seterrorhandler

function API.InstallErrorHandler(onError)
  safe(function()
    local prev = geterrorhandler()
    local handler = function(msg, ...)
      -- Level 4 starts at the erroring frame: 1 is this closure, 2 is pcall (a C frame counts as a
      -- level), 3 is the handler the client called, 4 is where the error was raised.
      pcall(function() onError(safeString(msg), safeString(debugstack(4))) end)
      return prev(msg, ...)
    end
    installedHandler = handler
    seterrorhandler(handler)
  end)
end

-- True when the game's current error handler is the helper's. BugGrabber (loaded before the helper)
-- turns seterrorhandler into a no-op, and an addon loaded later may set its own handler.
function API.ErrorCaptureActive()
  return safe(function() return installedHandler ~= nil and geterrorhandler() == installedHandler end) == true
end

local BUGGRABBER_OWNER = {} -- the callback owner CallbackHandler keys the registration by

-- With BugGrabber loaded, fn(msg, stack) gets each error it grabs (its "BugGrabber_BugGrabbed" callback,
-- whose error object has .message and .stack). Returns true when the callback was registered.
function API.HookBugGrabber(fn)
  return safe(function()
    local bg = BugGrabber
    if type(bg) ~= "table" or type(bg.RegisterCallback) ~= "function" then return false end
    bg.RegisterCallback(BUGGRABBER_OWNER, "BugGrabber_BugGrabbed", function(_, err)
      if type(err) ~= "table" then return end
      pcall(function() fn(safeString(err.message), safeString(err.stack or "")) end)
    end)
    return true
  end) == true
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

-- The item's chat link and name, or nil while the client has not loaded the item; the load is requested
-- then, and GET_ITEM_INFO_RECEIVED follows.
function API.ItemLink(id)
  local name, link = safe(function() return C_Item.GetItemInfo(id) end)
  if type(name) == "string" and type(link) == "string" then return link, name end
  safe(function() C_Item.RequestLoadItemDataByID(id) end)
  return nil
end

function API.IsSpellKnown(id)
  return safe(function() return C_SpellBook.IsSpellKnown(id) end) == true
end

-- A quest's title, or nil while the client does not know it (an empty title counts as unknown).
function API.QuestTitle(id)
  local title = safe(function() return C_QuestLog.GetTitleForQuestID(id) end)
  if type(title) == "string" and title ~= "" then return title end
end

-- The Legacy talent trees: Professions, Adventure, Progression (Constants.LegacyConsts.LEGACY_TREE_*_ID).
local LEGACY_TREES = { 1187, 1188, 1189 }

-- [spellID] = committed rank (activeRank) of each wanted spell's Legacy talent, found by walking the trees'
-- nodes to their definitions' spells, as Blizzard's Legacy UI does. A choice node counts only its chosen entry;
-- a spell found twice keeps its highest rank. nil when no tree could be read (the talent data is not loaded yet);
-- a wanted spell not found is left out: unknown, not rank 0.
function API.LegacyRanks(spellIDs)
  local want = {}
  for _, id in ipairs(type(spellIDs) == "table" and spellIDs or {}) do want[id] = true end
  local out, readable = {}, false
  for _, treeID in ipairs(LEGACY_TREES) do
    local configID = safe(function() return C_Traits.GetConfigIDByTreeID(treeID) end)
    local nodes = configID and safe(function() return C_Traits.GetTreeNodes(treeID) end)
    if type(nodes) == "table" then
      readable = true
      for _, nodeID in ipairs(nodes) do
        local node = safe(function() return C_Traits.GetNodeInfo(configID, nodeID) end)
        local rank = type(node) == "table" and node.activeRank
        local entries = type(node) == "table" and node.entryIDs
        local chosen = type(node) == "table" and type(node.activeEntry) == "table" and node.activeEntry.entryID
        if type(chosen) == "number" then entries = { chosen } end
        if type(rank) == "number" and rank >= 0 and type(entries) == "table" then
          for _, entryID in ipairs(entries) do
            local spell = safe(function()
              local entry = C_Traits.GetEntryInfo(configID, entryID)
              local def = entry and entry.definitionID and C_Traits.GetDefinitionInfo(entry.definitionID)
              return def and def.spellID
            end)
            if spell ~= nil and want[spell] then out[spell] = math.max(out[spell] or 0, rank) end
          end
        end
      end
    end
  end
  if readable then return out end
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

-- Actions ------------------------------------------------------------------------------------------------------

local chatHooked = false

-- Post-hooks the default chat frame's AddMessage once: fn(text) for each message after it is shown. A
-- failed install is retried by the next call. Returns true once the hook is in place.
function API.HookChat(fn)
  if chatHooked then return true end
  local ok = pcall(function()
    hooksecurefunc(DEFAULT_CHAT_FRAME, "AddMessage", function(_, text)
      local fine, err = pcall(fn, text)
      if not fine then API.ReportError(err) end
    end)
  end)
  if ok then chatHooked = true end
  return chatHooked
end

-- Runs /fn <args> through Forevernomics' own slash handler: true; or false, err when it is not loaded; or
-- false, message, stack when it threw.
function API.RunFnSlash(args)
  local handler = safe(function() return SlashCmdList.FOREVERNOMICS end)
  if type(handler) ~= "function" then return false, "Forevernomics is not loaded" end
  local stack
  local ok, err = xpcall(function() handler(args) end, function(msg)
    stack = API.Stack(2)
    return msg
  end)
  if ok then return true end
  return false, safeString(err), stack or ""
end

function API.GetCurrencyName(id)
  return safe(function() return C_CurrencyInfo.GetCurrencyInfo(id).name end)
end

function API.CurrencyLink(id)
  local link = safe(function() return C_CurrencyInfo.GetCurrencyLink(id, 0) end)
  if type(link) == "string" and link ~= "" then return link end
end

function API.GetFactionName(id)
  return safe(function() return C_Reputation.GetFactionDataByID(id).name end)
end

-- Panel and copy box (in-game only: no spec drives these frames) -------------------------------------------------

local PANEL_W, PANEL_H, CONTENT_W, LINE, GAP = 800, 560, 740, 22, 4
local BUTTON_PAD, BUTTON_MIN = 24, 60
local TOGGLE_W = 22
local PANEL_NAME, COPY_NAME = "ForevernomicsDevPanel", "ForevernomicsDevCopy"

-- Escape closes a frame listed in UISpecialFrames.
local function closeOnEscape(name)
  safe(function() UISpecialFrames[#UISpecialFrames + 1] = name end)
end

local function movable(f)
  f:SetMovable(true)
  f:EnableMouse(true)
  f:RegisterForDrag("LeftButton")
  f:SetScript("OnDragStart", f.StartMoving)
  f:SetScript("OnDragStop", f.StopMovingOrSizing)
end

local function newCopyFrame()
  local copy = CreateFrame("Frame", COPY_NAME, UIParent, "BasicFrameTemplateWithInset")
  copy:SetSize(620, 420)
  copy:SetPoint("CENTER", 40, -40)
  copy:SetFrameStrata("DIALOG")
  movable(copy)
  copy.TitleText:SetText("Forevernomics Dev: Ctrl+C to copy")
  local scroll = CreateFrame("ScrollFrame", nil, copy, "InputScrollFrameTemplate")
  scroll:SetPoint("TOPLEFT", 14, -32)
  scroll:SetPoint("BOTTOMRIGHT", -32, 14)
  local box = scroll.EditBox
  box:SetMaxLetters(0)
  box:SetAutoFocus(false)
  box:SetWidth(560)
  box:SetScript("OnEscapePressed", function() copy:Hide() end)
  if scroll.CharCount then scroll.CharCount:Hide() end
  copy.box = box
  copy:Hide()
  closeOnEscape(COPY_NAME)
  return copy
end

local function newPanelFrame()
  local panel = CreateFrame("Frame", PANEL_NAME, UIParent, "BasicFrameTemplateWithInset")
  panel:SetSize(PANEL_W, PANEL_H)
  panel:SetPoint("CENTER")
  panel:SetFrameStrata("HIGH")
  movable(panel)
  local scroll = CreateFrame("ScrollFrame", nil, panel, "UIPanelScrollFrameTemplate")
  scroll:SetPoint("TOPLEFT", 12, -30)
  scroll:SetPoint("BOTTOMRIGHT", -32, 40)
  local content = CreateFrame("Frame", nil, scroll)
  content:SetSize(CONTENT_W, 1)
  -- Item links in the row texts: hover shows the tooltip; a click opens it, Shift+click puts the link
  -- into the chat or search box, as anywhere else in the game.
  content:EnableMouse(true)
  content:SetHyperlinksEnabled(true)
  content:SetScript("OnHyperlinkEnter", function(self, link)
    safe(function()
      GameTooltip:SetOwner(self, "ANCHOR_CURSOR")
      GameTooltip:SetHyperlink(link)
      GameTooltip:Show()
    end)
  end)
  content:SetScript("OnHyperlinkLeave", function() safe(function() GameTooltip:Hide() end) end)
  content:SetScript("OnHyperlinkClick", function(_, link, text, button)
    safe(function() SetItemRef(link, text, button) end)
  end)
  scroll:SetScrollChild(content)
  panel.content = content
  -- Pools, reused on each render: wrapped row texts, one-line labels, row buttons, footer buttons.
  panel.wrapped, panel.labels, panel.buttons, panel.footer = {}, {}, {}, {}
  panel:Hide()
  closeOnEscape(PANEL_NAME)
  return panel
end

local function fontAt(pool, parent, i, wrap)
  local fs = pool[i]
  if not fs then
    fs = parent:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
    fs:SetJustifyH("LEFT")
    fs:SetWordWrap(wrap)
    if wrap then fs:SetWidth(CONTENT_W) end
    pool[i] = fs
  end
  return fs
end

local function buttonAt(pool, parent, i, onClick)
  local b = pool[i]
  if not b then
    b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetScript("OnClick", function(self) onClick(self.action) end)
    pool[i] = b
  end
  return b
end

-- Places a button sized to its text at point, x, y; returns its width.
local function placeButton(b, action, text, point, x, y)
  b:SetText(safeString(text))
  local width = math.max(BUTTON_MIN, b:GetFontString():GetStringWidth() + BUTTON_PAD)
  if action.kind == "toggle" then width = TOGGLE_W end
  b:SetSize(width, LINE - 2)
  b:ClearAllPoints()
  b:SetPoint(point, x, y)
  b.action = action
  b:Show()
  return width
end

local function hideRest(pool, from)
  for i = from, #pool do
    pool[i].action = nil
    pool[i]:Hide()
  end
end

-- Row layout: a +/- button that shows or hides the row, then the wrapped "<id> <label>: <text> [status]"
-- (collapsed: "<id> <label> [status]" and nothing more), a wrapped note line, then the buttons: an
-- answer row gets one line per question (its label, then a button per choice), other rows one line.
local function renderPanel(panel, model, onClick)
  panel.TitleText:SetText(safeString(model.title))
  local content = panel.content
  local y, nWrapped, nLabel, nButton = -4, 0, 0, 0
  local function wrapped(text, x, minHeight)
    x = x or 0
    nWrapped = nWrapped + 1
    local fs = fontAt(panel.wrapped, content, nWrapped, true)
    fs:SetWidth(CONTENT_W - x)
    fs:ClearAllPoints()
    fs:SetPoint("TOPLEFT", x, y)
    fs:SetText(text)
    fs:Show()
    y = y - math.max(fs:GetStringHeight(), minHeight or 0) - GAP
  end
  for _, row in ipairs(model.rows or {}) do
    local tag = (row.statusTag ~= nil and row.statusTag ~= "") and (" " .. safeString(row.statusTag)) or ""
    local x0 = 0
    if row.toggle then
      nButton = nButton + 1
      local b = buttonAt(panel.buttons, content, nButton, onClick)
      x0 = placeButton(b, row.toggle, row.toggle.label, "TOPLEFT", 0, y + 4) + GAP
    end
    local head
    if row.collapsed then
      head = ("%s %s%s"):format(safeString(row.id), safeString(row.label), tag)
    else
      head = ("%s %s: %s%s"):format(safeString(row.id), safeString(row.label), safeString(row.text), tag)
    end
    wrapped(head, x0, row.toggle and (LINE - 6) or 0)
    if not row.collapsed and row.note ~= nil and row.note ~= "" then wrapped("    " .. safeString(row.note)) end
    local x, lineQuestion, onLine = 16, nil, false
    for _, action in ipairs(row.collapsed and {} or row.buttons or {}) do
      local text = action.label
      if action.question ~= nil then
        text = action.choiceLabel
        if action.question ~= lineQuestion then
          if onLine then y = y - LINE end
          lineQuestion, x = action.question, 16
          nLabel = nLabel + 1
          local fs = fontAt(panel.labels, content, nLabel, false)
          fs:ClearAllPoints()
          fs:SetPoint("TOPLEFT", x, y - 4)
          fs:SetText(safeString(action.question))
          fs:Show()
          x = x + fs:GetStringWidth() + 8
        end
      end
      nButton = nButton + 1
      x = x + placeButton(buttonAt(panel.buttons, content, nButton, onClick), action, text, "TOPLEFT", x, y) + GAP
      onLine = true
    end
    if onLine then y = y - LINE end
    y = y - 2 * GAP
  end
  for i = nWrapped + 1, #panel.wrapped do panel.wrapped[i]:Hide() end
  for i = nLabel + 1, #panel.labels do panel.labels[i]:Hide() end
  hideRest(panel.buttons, nButton + 1)
  content:SetHeight(math.max(1, -y))
  local x = 14
  for i, action in ipairs(model.footer or {}) do
    local b = buttonAt(panel.footer, panel, i, onClick)
    x = x + placeButton(b, action, action.label, "BOTTOMLEFT", x, 12) + GAP
  end
  hideRest(panel.footer, #(model.footer or {}) + 1)
end

local view, copy -- made once; a failed creation is remembered and not retried
local panelFailed, copyFailed = false, false

-- handlers.onClick(button) for a panel button (a model button table). Returns the view (the same one on a
-- later call), or nil when the frame could not be made. Each view method is guarded.
function API.CreatePanel(handlers)
  if view or panelFailed then return view end
  local panel = safe(newPanelFrame)
  if not panel then
    panelFailed = true
    return nil
  end
  local function onClick(action)
    local ok, err = pcall(handlers.onClick, action)
    if not ok then API.ReportError(err) end
  end
  view = {}
  function view:Render(model) safe(function() renderPanel(panel, model, onClick) end) end
  function view:Toggle() safe(function() panel:SetShown(not panel:IsShown()) end) end
  function view:ShowCopy(text)
    if not copy and not copyFailed then
      copy = safe(newCopyFrame)
      copyFailed = copy == nil
    end
    if not copy then return end
    safe(function()
      copy:Show()
      copy.box:SetText(text)
      copy.box:SetFocus()
      copy.box:HighlightText()
    end)
  end
  return view
end
