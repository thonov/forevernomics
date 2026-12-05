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
local seenInvoices, seenRecipeSets = {}, {}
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

local function snapshot()
  local API, w = ns.API, watch()
  local snap = { money = num(API.GetMoney()), currencies = {}, rep = {}, reaction = {}, items = {} }
  for _, id in ipairs(ids(w.currencies)) do
    local c = API.GetCurrency(id)
    snap.currencies[id] = type(c) == "table" and num(c.quantity) or nil
  end
  for _, id in ipairs(ids(w.factions)) do
    local f = API.GetFaction(id)
    if type(f) == "table" then
      snap.rep[id] = num(f.standing)
      snap.reaction[id] = num(f.reaction)
    end
  end
  for _, id in ipairs(ids(w.items)) do snap.items[id] = num(API.GetItemCount(id)) end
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
  local favor = ids(w.currencies)[1]
  if favor then data.favor = delta(from.currencies[favor], to.currencies[favor]) end
  local standing, anyStanding = {}, false
  for _, id in ipairs(ids(w.factions)) do
    if to.reaction[id] then standing[id], anyStanding = to.reaction[id], true end
  end
  if anyStanding then data.standing = standing end
  if #win.quests > 0 then data.quests = win.quests end
  baseline = to
  ns.Store.Add("change", data)
end

local function onChangeEvent(event, questID)
  if not baseline then return end
  local snap = snapshot()
  local quest = event == "QUEST_TURNED_IN"
  if window then
    -- Only a real change (or a turn-in) keeps the window open longer.
    if not quest and same(window.last, snap) then return end
    window.last = snap
  else
    if not quest and same(baseline, snap) then return end
    window = { start = baseline, last = snap, quests = {}, merchant = merchantOpen }
  end
  if quest and questID ~= nil then window.quests[#window.quests + 1] = questID end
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

local function onAHShow()
  local loc = ns.API.GetAHLocation()
  if type(loc) ~= "table" then loc = {} end
  currentAH = loc
  ns.Store.Add("ah", loc)
  ns.API.After(Recorders.AH_PROBE_DELAY, function()
    if currentAH == loc and ns.Actions then ns.Actions.RunSlash("probe ah") end
  end)
end

local function onAHClosed()
  currentAH = nil
end

local function onPost(post)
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

local function onMailUpdate()
  local invoices = ns.API.GetInvoices()
  if type(invoices) ~= "table" then return end
  for _, inv in ipairs(invoices) do
    if type(inv) == "table" then
      local parts = {}
      for _, field in ipairs(INVOICE_FIELDS) do parts[#parts + 1] = tostring(inv[field]) end
      local key = table.concat(parts, "\031")
      if not seenInvoices[key] then
        seenInvoices[key] = true
        ns.Store.Add("invoice", inv)
      end
    end
  end
end

-- Professions -----------------------------------------------------------------------------------------------------

local function readRecipes()
  local open = ns.API.GetOpenRecipes()
  if type(open) ~= "table" or type(open.recipes) ~= "table" then return end
  local parts = { tostring(open.profession) }
  for _, r in ipairs(open.recipes) do parts[#parts + 1] = tostring(type(r) == "table" and r.spell) end
  local key = table.concat(parts, ",")
  if seenRecipeSets[key] then return end
  seenRecipeSets[key] = true
  ns.Store.Add("recipes", open)
end

local function onTradeSkillUpdate()
  ns.API.After(Recorders.READ_DELAY, readRecipes)
end

-- Quests -------------------------------------------------------------------------------------------------------------

local function onQuestAccepted(_, questID)
  local writs, any = {}, false
  for _, id in ipairs(ids(watch().writs)) do
    local count = num(ns.API.GetItemCount(id))
    if count and count ~= 0 then writs[id], any = count, true end
  end
  ns.Store.Add("quest", { accepted = questID, writs = any and writs or nil })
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
