local _, ns = ...

-- /fn probe: prints game facts for the developer checklist (design §7 "To check in game") and saves
-- each run to the character's probe log. ns.Probe also spans Core/ProbeAH.lua.
local Probe = ns.Probe or {}
ns.Probe = Probe

local MAX_RUNS = 20
local USAGE = "forevernomics: usage: /fn probe [ah | quest <questID> ... | item <itemID>]"

-- Formatting -----------------------------------------------------------------------------------------

local function fmt(v)
  if v == nil then return "nil" end
  if type(v) == "string" then
    if v == "" or v:find('[%s"=]') then return '"' .. v:gsub('"', "'") .. '"' end
    return v
  end
  return tostring(v)
end

function Probe.Line(tag, fields)
  local parts = { "FN " .. tag }
  for _, f in ipairs(fields) do
    parts[#parts + 1] = f[1] .. "=" .. fmt(f[2])
  end
  return table.concat(parts, " ")
end

-- Runs and the log -----------------------------------------------------------------------------------

function Probe.Emit(run, line)
  ns.API.Print(line)
  run.lines[#run.lines + 1] = line
end

function Probe.NewRun(args)
  local run = { t = ns.API.Now(), args = args, lines = {} }
  local char = ns.DB.char
  if char then
    if type(char.probeLog) ~= "table" then char.probeLog = {} end
    local log = char.probeLog
    log[#log + 1] = run
    while #log > MAX_RUNS do table.remove(log, 1) end
  end
  Probe.Emit(run, Probe.Line("BEGIN", { { "t", run.t }, { "v", ns.VERSION }, { "args", args } }))
  return run
end

-- Small helpers --------------------------------------------------------------------------------------

-- Present value or "pending" (nil means the client has not loaded it yet).
local function pending(v)
  if v == nil then return "pending" end
  return v
end

-- Joins explicit entries 1..n so a nil entry prints "nil" instead of breaking the join.
local function joinN(list, n, sep)
  local out = {}
  for i = 1, n do out[i] = tostring(list[i]) end
  return table.concat(out, sep)
end

local function joinLines(lines)
  if type(lines) ~= "table" or #lines == 0 then return "pending" end
  return joinN(lines, #lines, " / ")
end

local function knownWord(v)
  if v == true then return "known" end
  if v == false then return "not-known" end
  return "unknown"
end

local function itemName(id)
  local item = ns.API.GetItem(id)
  return pending(item and item.name)
end

-- Checks ---------------------------------------------------------------------------------------------

local function p00()
  local API = ns.API
  local b, project = API.GetBuildInfo() or {}, API.GetProject() or {}
  local build
  if b.version ~= nil and b.build ~= nil then build = b.version .. "." .. b.build end
  return {
    { "build", build }, { "iface", b.interface }, { "tocIface", API.GetAddOnTocInterface(ns.ADDON_NAME) },
    { "project", project.id }, { "camelot", project.camelot },
    { "forever", project.camelot ~= nil and project.id == project.camelot },
    { "secretAPI", API.HasSecretValues() },
  }
end

local function p02()
  local fields = {}
  for _, id in ipairs({ 264011, 262888, 262889, 262890, 248682 }) do
    fields[#fields + 1] = { tostring(id), pending(ns.API.IsCommodity(id)) }
  end
  return fields
end

local function p05()
  local API = ns.API
  local realm, rules = API.GetRealm() or {}, API.GetGameRules() or {}
  return {
    { "region", API.GetRegion() }, { "regionName", API.GetRegionName() },
    { "realm", realm.name }, { "norm", realm.normalized }, { "realmID", realm.id },
    { "hardcore", rules.hardcore }, { "selfFound", rules.selfFound }, { "warMode", rules.warMode },
  }
end

local function p06()
  local name = "AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED"
  return { { "dropEvent", name }, { "exists", ns.API.EventExists(name) } }
end

local function p09()
  local API = ns.API
  return {
    { "11370", itemName(11370) }, { "11099", itemName(11099) },
    { "tip248697", joinLines(API.GetItemTooltipLines(248697)) },
  }
end

local function p10()
  local API = ns.API
  return {
    { "tip248549", joinLines(API.GetItemTooltipLines(248549)) },
    { "tip275642", joinLines(API.GetItemTooltipLines(275642)) },
  }
end

local function p12()
  local API = ns.API
  local favor, rep1, rep2 = API.GetCurrency(3402) or {}, API.GetFaction(2586) or {}, API.GetFaction(2587) or {}
  return {
    { "favor.qty", favor.quantity }, { "favor.accountWide", favor.isAccountWide },
    { "favor.transferable", favor.isAccountTransferable },
    { "rep2586.accountWide", rep1.isAccountWide }, { "rep2586.standing", rep1.standing },
    { "rep2587.accountWide", rep2.isAccountWide }, { "rep2587.standing", rep2.standing },
  }
end

local function p13()
  return {
    { "faction", ns.API.GetPlayerFaction() },
    { "check", "try writs 264136 264139 264156 264159 on the other faction" },
  }
end

local function p14()
  local API = ns.API
  return {
    { "copper", API.SupportsCopperValues() },
    { "durations", joinN(API.GetDurationLabels() or {}, 3, " / ") },
  }
end

local function p15()
  local s = ns.DB.status or {}
  local repaired = "none"
  if type(s.repaired) == "table" and #s.repaired > 0 then repaired = table.concat(s.repaired, ",") end
  return {
    { "db", s.dbWas }, { "dbItems", s.dbItems }, { "dbSavedAt", s.dbSavedAt }, { "char", s.charWas },
    { "markerItems", s.markerItems }, { "markerSavedAt", s.markerSavedAt },
    { "charLost", s.charLost }, { "newerSchema", s.newerSchema }, { "repaired", repaired },
    { "verdict", s.verdict },
  }
end

local function p16()
  local API = ns.API
  local like = {}
  for _, a in ipairs(API.GetAddOnNames() or {}) do
    local hay = (tostring(a.name) .. " " .. tostring(a.title or "")):lower()
    if hay:find("auctionator", 1, true) then like[#like + 1] = tostring(a.name) end
  end
  return {
    { "auctionator", API.IsAddOnLoaded("Auctionator") },
    { "auctionatorTitle", API.GetAddOnField("Auctionator", "Title") },
    { "auctionatorAuthor", API.GetAddOnField("Auctionator", "Author") },
    { "auctionatorVersion", API.GetAddOnField("Auctionator", "Version") },
    { "auctionatorAPIv1", (API.GetPriceAddons() or {}).auctionatorAPIv1 },
    { "auctionatorLike", #like > 0 and table.concat(like, ",") or "none" },
    { "tsm", API.IsAddOnLoaded("TradeSkillMaster") },
    { "tsmVersion", API.GetAddOnField("TradeSkillMaster", "Version") },
  }
end

local function p17()
  return {
    { "diplomat1225485", knownWord(ns.API.IsSpellKnown(1225485)) },
    { "check", "compare reputation from the first crate turn-in with and without Diplomat" },
  }
end

Probe.CHECKS = {
  { "P00", p00 }, { "P02", p02 }, { "P05", p05 }, { "P06", p06 }, { "P09", p09 }, { "P10", p10 },
  { "P12", p12 }, { "P13", p13 }, { "P14", p14 }, { "P15", p15 }, { "P16", p16 }, { "P17", p17 },
}

-- Runs one check and formats its line under pcall; a failure in either becomes an error line.
function Probe.EmitCheck(run, tag, fn)
  local ok, line = pcall(function() return Probe.Line(tag, fn()) end)
  if not ok then line = Probe.Line(tag, { { "error", tostring(line) } }) end
  Probe.Emit(run, line)
end

-- Subcommands ----------------------------------------------------------------------------------------

local function toID(word)
  local n = tonumber(word)
  if n and n > 0 and n == math.floor(n) then return n end
  return nil
end

local function runAnywhere()
  local run = Probe.NewRun("")
  for _, check in ipairs(Probe.CHECKS) do Probe.EmitCheck(run, check[1], check[2]) end
  local fields = { { "n", #Probe.CHECKS } }
  if ns.State and ns.State.ahOpen then
    fields[#fields + 1] = { "ah", "open" }
  else
    fields[#fields + 1] = { "ah", "closed" }
    fields[#fields + 1] = { "hint", "at an Auction House run /fn probe ah" }
  end
  Probe.Emit(run, Probe.Line("END", fields))
end

local function runQuest(rest)
  local words, ids = ns.Util.Words(rest), {}
  for _, w in ipairs(words) do ids[#ids + 1] = toID(w) end
  if #words == 0 or #ids ~= #words then return false end
  Probe.EmitCheck(Probe.NewRun("quest " .. rest), "P08", function()
    local API = ns.API
    local fields = { { "dailyReset", API.GetSecondsUntilDailyReset() } }
    for _, id in ipairs(ids) do
      fields[#fields + 1] = { "q" .. id, API.IsQuestCompleted(id) and "done" or "not-done" }
    end
    return fields
  end)
  return true
end

local function runItem(rest)
  local words = ns.Util.Words(rest)
  local id = #words == 1 and toID(words[1]) or nil
  if not id then return false end
  Probe.EmitCheck(Probe.NewRun("item " .. rest), "PI", function()
    local API = ns.API
    local item = API.GetItem(id) or {}
    return {
      { "item", id }, { "name", pending(item.name) }, { "quality", item.quality }, { "bind", item.bindType },
      { "stack", item.stackCount }, { "sell", item.sellPrice },
      { "isCommodity", pending(API.IsCommodity(id)) }, { "tip", joinLines(API.GetItemTooltipLines(id)) },
    }
  end)
  return true
end

function Probe.Run(args)
  local sub, rest = ns.Util.SplitFirst(args or "")
  local handled = false
  if sub == "" then
    runAnywhere()
    handled = true
  elseif sub == "ah" and Probe.RunAH then
    Probe.RunAH(Probe.NewRun("ah"))
    handled = true
  elseif sub == "quest" then
    handled = runQuest(rest)
  elseif sub == "item" then
    handled = runItem(rest)
  end
  if not handled then ns.API.Print(USAGE) end
end

function Probe.RegisterCommand()
  ns.Slash.AddCommand("probe", Probe.Run,
    "  /fn probe [ah | quest <questID> ... | item <itemID>]"
    .. " - print game facts for the developer checklist")
end
