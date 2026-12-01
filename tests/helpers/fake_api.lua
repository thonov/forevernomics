-- FakeAPI: the test double for Core/API.lua. Same function names, state held in fake.ctl.state.
local FakeAPI = {}

local function copy(t)
  if type(t) ~= "table" then return t end
  local c = {}
  for k, v in pairs(t) do c[k] = v end
  return c
end

-- A constructor, never a module-level table, so no two fakes share any nested table.
local function defaults()
  return {
    now = 1795996800, time = 0, saved = {},
    addonFields = { forevernomics = { Version = "0.1.0" } }, addonsLoaded = {}, addonList = {},
    tocInterface = 16001, validEvents = { AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED = true },
    build = { version = "1.60.1", build = "71139", date = "Nov 25 2026", interface = 16001 },
    project = { id = 18, camelot = 18 }, secretValues = true,
    priceAddons = { auctionatorAPIv1 = false, tsmAPI = false },
    region = 1, regionName = "US", realm = { name = "", normalized = "", id = 0 },
    rules = { hardcore = false, selfFound = false, warMode = false },
    faction = "Alliance", playerGUID = "Player-0000-00000001",
    mapID = 1453, mapNames = { [1453] = "Stormwind City" },
    zone = { zone = "Stormwind City", realZone = "Stormwind City", subZone = "Trade District" },
    npc = {}, questsDone = {}, dailyReset = 3600, spellsKnown = {},
    currencies = { [3402] = { quantity = 120, isAccountWide = true, isAccountTransferable = false } },
    factions = { [2586] = { isAccountWide = true, standing = 3000 } },
    items = { [2840] = { name = "Copper Bar", quality = 1, bindType = 0, stackCount = 200, sellPrice = 10,
                         tooltip = { "Copper Bar", "Max Stack: 200" } } },
    commodity = { [248682] = true, [2840] = true }, copper = true,
    durations = { "12 Hours", "24 Hours", "48 Hours" }, deposits = { [2840] = { 15, 30, 60 } },
    searchOk = true, results = { [2840] = { total = 1234, rows = 3, sumLoaded = 200, full = false } },
  }
end

function FakeAPI.new(state)
  local s = defaults()
  for k, v in pairs(state or {}) do s[k] = v end

  local handler
  local timers, seq = {}, 0
  local ctl = { state = s, printed = {}, errors = {}, calls = {}, registered = {}, slash = {} }
  local fake = { ctl = ctl }

  function ctl.fire(event, ...)
    if ctl.registered[event] and handler then handler(event, ...) end
  end

  local function setTime(t)
    local delta = t - s.time
    s.time = t
    s.now = s.now + delta
  end

  function ctl.advance(seconds)
    local target = s.time + seconds
    while true do
      local best, bestIndex
      for i, t in ipairs(timers) do
        if t.at <= target and (not best or t.at < best.at or (t.at == best.at and t.seq < best.seq)) then
          best, bestIndex = t, i
        end
      end
      if not best then break end
      table.remove(timers, bestIndex)
      if best.at > s.time then setTime(best.at) end
      best.fn()
    end
    setTime(target)
  end

  function fake.SetEventHandler(fn) handler = fn end
  function fake.RegisterEvent(e) ctl.registered[e] = true end
  function fake.UnregisterEvent(e) ctl.registered[e] = nil end
  function fake.After(sec, fn)
    seq = seq + 1
    timers[#timers + 1] = { at = s.time + sec, seq = seq, fn = fn }
  end
  function fake.RegisterSlash(key, commands, fn) ctl.slash[key] = { commands = commands, handler = fn } end
  function fake.LoadSaved() return s.saved.db, s.saved.char end
  function fake.StoreSaved(db, char) s.saved.db, s.saved.char = db, char end
  function fake.Print(text) ctl.printed[#ctl.printed + 1] = text end
  function fake.ReportError(err) ctl.errors[#ctl.errors + 1] = err end
  function fake.Now() return s.now end
  function fake.GetTime() return s.time end
  function fake.FormatDate(epoch) return os.date("!%Y-%m-%d %H:%M", epoch) end
  function fake.GetAddOnField(addon, field) return (s.addonFields[addon] or {})[field] end
  function fake.IsAddOnLoaded(addon) return s.addonsLoaded[addon] == true end
  function fake.GetAddOnTocInterface() return s.tocInterface end
  function fake.GetAddOnNames()
    local list = {}
    for i, a in ipairs(s.addonList) do list[i] = copy(a) end
    return list
  end
  function fake.EventExists(name) return s.validEvents[name] == true end
  function fake.GetBuildInfo() return copy(s.build) end
  function fake.GetProject() return copy(s.project) end
  function fake.HasSecretValues() return s.secretValues == true end
  function fake.GetPriceAddons() return copy(s.priceAddons) end
  function fake.GetRegion() return s.region end
  function fake.GetRegionName() return s.regionName end
  function fake.GetRealm() return copy(s.realm) end
  function fake.GetGameRules() return copy(s.rules) end
  function fake.GetPlayerFaction() return s.faction end
  function fake.GetPlayerGUID() return s.playerGUID end
  function fake.GetPlayerMapID() return s.mapID end
  function fake.GetMapName(id) return s.mapNames[id] end
  function fake.GetZoneTexts() return copy(s.zone) end
  function fake.GetNpc() return copy(s.npc) end
  function fake.IsQuestCompleted(id) return s.questsDone[id] == true end
  function fake.GetSecondsUntilDailyReset() return s.dailyReset end
  function fake.IsSpellKnown(id) return s.spellsKnown[id] or false end
  function fake.GetCurrency(id) return copy(s.currencies[id]) end
  function fake.GetFaction(id) return copy(s.factions[id]) end
  function fake.GetItem(id)
    local i = s.items[id]
    if not i then return nil end
    return { name = i.name, quality = i.quality, bindType = i.bindType, stackCount = i.stackCount,
             sellPrice = i.sellPrice }
  end
  function fake.GetItemTooltipLines(id)
    local i = s.items[id]
    return i and i.tooltip and copy(i.tooltip) or nil
  end
  function fake.IsCommodity(id) return s.commodity[id] end
  function fake.SupportsCopperValues() return s.copper end
  function fake.GetDurationLabels() return { [1] = s.durations[1], [2] = s.durations[2], [3] = s.durations[3] } end
  function fake.CommodityDeposit(id, duration) return (s.deposits[id] or {})[duration] end
  function fake.SendCommoditySearch(id)
    ctl.calls[#ctl.calls + 1] = { "SendCommoditySearch", id }
    if s.searchFires then ctl.fire(unpack(s.searchFires)) end
    return s.searchOk, s.searchErr
  end
  function fake.GetCommodityResults(id) return copy(s.results[id]) or {} end

  return fake
end

return FakeAPI
