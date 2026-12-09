local _, ns = ...

-- Recorders: turn game events into raw records (Helper record contract). They compare values only with
-- earlier values of the same thing (a delta, "seen this session"), never with data: Python judges.
local Recorders = {}
ns.Recorders = Recorders

Recorders.WINDOW = 2 -- seconds a change window stays open after its last change
Recorders.AH_PROBE_DELAY = 1 -- seconds after AUCTION_HOUSE_SHOW before /fn probe ah
Recorders.BASELINE_DELAY = 3 -- seconds after PLAYER_LOGIN before the first snapshot
Recorders.READ_DELAY = 0.5 -- seconds before reading a merchant or profession window

local started = false
local merchantOpen, merchantGen = false, 0
local currentAH -- the ah record's data while the AH is open
local seenRecipeSets, tradeGen = {}, 0
local baseline, window, windowGen = nil, nil, 0

-- The watch list of Checklist.lua; each part is a list of IDs (read with ipairs).
local function watch()
  local w = type(ns.Checklist) == "table" and ns.Checklist.watch
  if type(w) ~= "table" then return {} end
  return w
end

local function ids(list)
  if type(list) ~= "table" then return {} end
  return list
end

local function num(v)
  if type(v) == "number" then return v end
end

-- Change windows ---------------------------------------------------------------------------------------

-- A read that returns nil keeps prev's value for that ID (the window's last snapshot or the baseline), so
-- an unknown value never enters a comparison or a delta.
local function snapshot(prev)
  local API, w = ns.API, watch()
  prev = prev or { currencies = {}, rep = {}, reaction = {}, items = {} }
  local snap = { currencies = {}, rep = {}, reaction = {}, items = {} }
  local money = num(API.GetMoney())
  if money == nil then money = prev.money end
  snap.money = money
  for _, id in ipairs(ids(w.currencies)) do
    local c = API.GetCurrency(id)
    local q = type(c) == "table" and num(c.quantity) or nil
    if q == nil then q = prev.currencies[id] end
    snap.currencies[id] = q
  end
  for _, id in ipairs(ids(w.factions)) do
    local f = API.GetFaction(id)
    local standing = type(f) == "table" and num(f.standing) or nil
    local reaction = type(f) == "table" and num(f.reaction) or nil
    if standing == nil then standing = prev.rep[id] end
    if reaction == nil then reaction = prev.reaction[id] end
    snap.rep[id], snap.reaction[id] = standing, reaction
  end
  for _, id in ipairs(ids(w.items)) do
    local count = num(API.GetItemCount(id))
    if count == nil then count = prev.items[id] end
    snap.items[id] = count
  end
  return snap
end

local function sameMap(a, b)
  for k, v in pairs(a) do
    if b[k] ~= v then return false end
  end
  for k, v in pairs(b) do
    if a[k] ~= v then return false end
  end
  return true
end

local function same(a, b)
  return a.money == b.money and sameMap(a.currencies, b.currencies) and sameMap(a.rep, b.rep)
    and sameMap(a.reaction, b.reaction) and sameMap(a.items, b.items)
end

-- after - before when both are known and it is not zero, else nil.
local function delta(before, after)
  if before and after and after ~= before then return after - before end
end

-- [id] = delta for each ID of the list with a non-zero delta; nil when there is none.
local function deltas(list, before, after)
  local out, any = {}, false
  for _, id in ipairs(ids(list)) do
    local d = delta(before[id], after[id])
    if d then out[id], any = d, true end
  end
  if any then return out end
end

local function closeWindow()
  local w, win = watch(), window
  window = nil
  local from, to = win.start, win.last
  local data = {
    money = delta(from.money, to.money),
    rep = deltas(w.factions, from.rep, to.rep),
    items = deltas(w.items, from.items, to.items),
    merchant = win.merchant,
    diplomat = ns.API.IsSpellKnown(ids(w.spells)[1]) == true,
  }
  -- The Legacy talent ranks behind a bonus (Diplomat, Performance Bonus), as they are when the window closes.
  local talents = ns.API.LegacyRanks(ids(w.spells))
  if type(talents) == "table" and next(talents) ~= nil then data.talents = talents end
  local favor = ids(w.currencies)[1]
  if favor then data.favor = delta(from.currencies[favor], to.currencies[favor]) end
  local standing, anyStanding = {}, false
  for _, id in ipairs(ids(w.factions)) do
    if to.reaction[id] then standing[id], anyStanding = to.reaction[id], true end
  end
  if anyStanding then data.standing = standing end
  if #win.quests > 0 then
    data.quests = win.quests
    -- [questID] = title for each turned-in quest whose title is known (read at the turn-in, else now).
    local titles, anyTitle = {}, false
    for _, id in ipairs(win.quests) do
      local title = win.titles[id] or ns.API.QuestTitle(id)
      if type(title) == "string" then titles[id], anyTitle = title, true end
    end
    if anyTitle then data.titles = titles end
  end
  baseline = to
  -- A value that went back to its start inside the window, with no turn-in, is no change.
  if data.money or data.favor or data.rep or data.items or data.quests then ns.Store.Add("change", data) end
end

local function onChangeEvent(event, questID)
  if not baseline then return end
  local snap = snapshot(window and window.last or baseline)
  local quest = event == "QUEST_TURNED_IN"
  if window then
    window.last = snap
    -- The close moves back while the values differ from the window's start, or on a turn-in.
    if not quest and same(window.start, snap) then return end
  else
    if not quest and same(baseline, snap) then return end
    window = { start = baseline, last = snap, quests = {}, titles = {}, merchant = merchantOpen }
  end
  if quest and questID ~= nil then
    window.quests[#window.quests + 1] = questID
    window.titles[questID] = ns.API.QuestTitle(questID)
  end
  if merchantOpen then window.merchant = true end
  windowGen = windowGen + 1
  local gen = windowGen
  ns.API.After(Recorders.WINDOW, function()
    if gen == windowGen and window then closeWindow() end
  end)
end

-- Merchant -------------------------------------------------------------------------------------------------

local function onMerchantShow()
  merchantOpen = true
  if window then window.merchant = true end
  merchantGen = merchantGen + 1
  local gen = merchantGen
  ns.API.After(Recorders.READ_DELAY, function()
    if gen ~= merchantGen or not merchantOpen then return end
    local items = ns.API.GetMerchantItems()
    ns.Store.Add("merchant", { items = type(items) == "table" and items or {} })
  end)
end

local function onMerchantClosed()
  merchantOpen = false
end

-- Auction house and listings ---------------------------------------------------------------------------------

local onPost

local function onAHShow()
  -- Retries a post hook that failed to install at Start.
  ns.API.HookAuctionPosts(onPost)
  local loc = ns.API.GetAHLocation()
  if type(loc) ~= "table" then loc = {} end
  currentAH = loc
  ns.Store.Add("ah", loc)
  ns.API.After(Recorders.AH_PROBE_DELAY, function()
    if currentAH == loc and ns.Actions then ns.Actions.RunSlash("probe ah", { keepLast = true }) end
  end)
end

local function onAHClosed()
  currentAH = nil
end

-- A post-hook runs after the client sent the post, before the server answers, so a post the server
-- rejects still gives a listing (coordinator's ruling: kept; checked in game).
function onPost(post)
  if type(post) ~= "table" then return end
  local ah = currentAH or {}
  ns.Store.Add("listing", {
    item = post.item, name = post.name, qty = post.qty, unitPrice = post.unitPrice, buyout = post.buyout,
    map = ah.map, subZone = ah.subZone,
  })
end

-- Invoices -----------------------------------------------------------------------------------------------------

local INVOICE_FIELDS = { "invoiceType", "itemName", "buyer", "sender", "bid", "buyout", "deposit", "consignment",
                         "count" }

-- Seen keys live in the db (Store.MarkInvoice), so a mail still in the inbox after a /reload is not
-- recorded again. "#n" counts identical mails within one inbox scan, so two equal sales stay two. After a
-- trustworthy scan (all mails shown and every header read, or an empty inbox), the keys of mails no longer
-- there are forgotten, so a later identical sale is new; a half-loaded inbox forgets nothing.
local function onMailUpdate()
  local owner = ns.Store.InvoiceOwner()
  if not owner then return end
  local shown, total = ns.API.GetInboxNumItems()
  local invoices, scanned, readable = ns.API.GetInvoices()
  if type(invoices) ~= "table" then return end
  local present, occurrences = {}, {}
  for _, inv in ipairs(invoices) do
    if type(inv) == "table" then
      local parts = {}
      for _, field in ipairs(INVOICE_FIELDS) do parts[#parts + 1] = tostring(inv[field]) end
      local content = table.concat(parts, "\031")
      occurrences[content] = (occurrences[content] or 0) + 1
      local key = content .. "#" .. occurrences[content]
      present[key] = true
      if not ns.Store.InvoiceSeen(owner, key) then
        ns.Store.MarkInvoice(owner, key)
        ns.Store.Add("invoice", inv)
      end
    end
  end
  local complete = type(shown) == "number" and shown == total and scanned == shown and readable == scanned
    and (readable > 0 or total == 0)
  if complete then ns.Store.ForgetInvoices(owner, present) end
end

-- Professions -----------------------------------------------------------------------------------------------------

local function readRecipes()
  local open = ns.API.GetOpenRecipes()
  if type(open) ~= "table" or type(open.recipes) ~= "table" then return end
  local spells = {}
  for _, r in ipairs(open.recipes) do
    if type(r) == "table" and type(r.spell) == "number" then spells[#spells + 1] = r.spell end
  end
  table.sort(spells)
  local key = tostring(open.profession) .. ":" .. table.concat(spells, ",")
  if seenRecipeSets[key] then return end
  seenRecipeSets[key] = true
  ns.Store.Add("recipes", open)
end

-- The event fires in bursts; only the last one of a burst reads the window.
local function onTradeSkillUpdate()
  tradeGen = tradeGen + 1
  local gen = tradeGen
  ns.API.After(Recorders.READ_DELAY, function()
    if gen == tradeGen then readRecipes() end
  end)
end

-- Quests -------------------------------------------------------------------------------------------------------------

local function onQuestAccepted(_, questID)
  local writs, any = {}, false
  for _, id in ipairs(ids(watch().writs)) do
    local count = num(ns.API.GetItemCount(id))
    if count and count ~= 0 then writs[id], any = count, true end
  end
  ns.Store.Add("quest", { accepted = questID, title = ns.API.QuestTitle(questID), writs = any and writs or nil })
end

-- Start ------------------------------------------------------------------------------------------------------------

function Recorders.Start()
  if started then return end
  started = true
  local API, On = ns.API, ns.Init.On
  for _, event in ipairs({ "PLAYER_MONEY", "CURRENCY_DISPLAY_UPDATE", "UPDATE_FACTION", "BAG_UPDATE_DELAYED",
                           "QUEST_TURNED_IN" }) do
    On(event, onChangeEvent)
  end
  On("MERCHANT_SHOW", onMerchantShow)
  On("MERCHANT_CLOSED", onMerchantClosed)
  On("AUCTION_HOUSE_SHOW", onAHShow)
  On("AUCTION_HOUSE_CLOSED", onAHClosed)
  On("MAIL_INBOX_UPDATE", onMailUpdate)
  On("TRADE_SKILL_LIST_UPDATE", onTradeSkillUpdate)
  On("QUEST_ACCEPTED", onQuestAccepted)
  API.HookAuctionPosts(onPost)
  API.After(Recorders.BASELINE_DELAY, function() baseline = snapshot() end)
end
