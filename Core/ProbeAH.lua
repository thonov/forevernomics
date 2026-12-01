local _, ns = ...

-- /fn probe ah: the Auction House checks (design §7 items 1, 2, 3 deposit, 4, 14, 18) and one search sent
-- from a timer, to learn whether a search needs a click. Spans Core/Probe.lua through ns.Probe.
local Probe = ns.Probe or {}
ns.Probe = Probe

Probe.AH_TEST_ITEM = 2840 -- Copper Bar, a commodity
Probe.SEARCH_DELAY = 0.5
Probe.SEARCH_TIMEOUT = 5

local RESULT_EVENT = "COMMODITY_SEARCH_RESULTS_UPDATED"
local BLOCK_EVENTS = { "ADDON_ACTION_FORBIDDEN", "ADDON_ACTION_BLOCKED" }
local CLOSED_EVENT = "AUCTION_HOUSE_CLOSED"
local THROTTLE_EVENT = "AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED"

local function p04()
  local API = ns.API
  local zone, npc = API.GetZoneTexts() or {}, API.GetNpc() or {}
  local mapID = API.GetPlayerMapID()
  return {
    { "map", mapID }, { "mapName", mapID and API.GetMapName(mapID) },
    { "zone", zone.zone }, { "real", zone.realZone }, { "sub", zone.subZone },
    { "faction", API.GetPlayerFaction() },
    { "npc", ns.Util.NpcIDFromGUID(npc.guid) }, { "npcName", npc.name },
  }
end

local function p03()
  local API, id = ns.API, Probe.AH_TEST_ITEM
  return {
    { "depositItem", id }, { "qty", 1 },
    { "d1", API.CommodityDeposit(id, 1, 1) }, { "d2", API.CommodityDeposit(id, 2, 1) },
    { "d3", API.CommodityDeposit(id, 3, 1) },
    { "cut", "manual" },
  }
end

local function p18()
  local id = Probe.AH_TEST_ITEM
  local r = ns.API.GetCommodityResults(id) or {}
  return {
    { "item", id }, { "total", r.total }, { "rows", r.rows }, { "sumLoaded", r.sumLoaded }, { "full", r.full },
  }
end

-- Events that arrive before the search is sent (sentAt == nil) are ignored: they cannot answer item 1.
function Probe.SearchTest(run)
  local API, Events, id = ns.API, ns.Events, Probe.AH_TEST_ITEM
  local done, sentAt, throttleDrop = false, nil, false
  local onResult, onBlock, onClosed, onThrottle

  local function finish(fields, withResults)
    if done then return end
    done = true
    Events.Off(RESULT_EVENT, onResult)
    for _, e in ipairs(BLOCK_EVENTS) do Events.Off(e, onBlock) end
    Events.Off(CLOSED_EVENT, onClosed)
    Events.Off(THROTTLE_EVENT, onThrottle)
    fields[#fields + 1] = { "throttleDrop", throttleDrop }
    Probe.Emit(run, Probe.Line("P01", fields))
    if withResults then Probe.EmitCheck(run, "P18", p18) end
    Probe.Emit(run, Probe.Line("END", { { "ah", "done" } }))
  end

  local function abort()
    finish({ { "searchFromTimer", "ABORTED" }, { "reason", "ah-closed" } }, false)
  end

  function onResult(_, itemID)
    if itemID ~= id or done or sentAt == nil then return end
    local dt = API.GetTime() - sentAt
    finish({ { "searchFromTimer", "OK" }, { "item", id }, { "dt", string.format("%.2fs", dt) } }, true)
  end

  function onBlock(_, addonName, fn)
    if addonName ~= ns.ADDON_NAME or sentAt == nil then return end
    finish({ { "searchFromTimer", "BLOCKED" }, { "fn", fn } }, false)
  end

  function onClosed() abort() end

  function onThrottle() throttleDrop = true end

  Events.On(RESULT_EVENT, onResult)
  for _, e in ipairs(BLOCK_EVENTS) do Events.On(e, onBlock) end
  Events.On(CLOSED_EVENT, onClosed)
  Events.On(THROTTLE_EVENT, onThrottle)

  API.After(Probe.SEARCH_DELAY, function()
    if done then return end
    if not (ns.State and ns.State.ahOpen) then return abort() end
    sentAt = API.GetTime() -- before the call: a block event can arrive from inside it
    local ok, err = API.SendCommoditySearch(id)
    if done then return end
    if not ok then
      finish({ { "searchFromTimer", "ERROR" }, { "err", err } }, false)
    end
  end)
  API.After(Probe.SEARCH_DELAY + Probe.SEARCH_TIMEOUT, function()
    finish({ { "searchFromTimer", "NO_RESPONSE" }, { "timeout", Probe.SEARCH_TIMEOUT } }, false)
  end)
end

function Probe.RunAH(run)
  if not (ns.State and ns.State.ahOpen) then
    Probe.Emit(run, Probe.Line("PAH", {
      { "ah", "closed" }, { "hint", "open the Auction House, then run /fn probe ah" },
    }))
    return
  end
  local p02, p14
  for _, check in ipairs(Probe.CHECKS) do
    if check[1] == "P02" then p02 = check[2] elseif check[1] == "P14" then p14 = check[2] end
  end
  Probe.EmitCheck(run, "P04", p04)
  Probe.EmitCheck(run, "P02", p02)
  Probe.EmitCheck(run, "P03", p03)
  Probe.EmitCheck(run, "P14", p14)
  Probe.SearchTest(run)
end
