local _, ns = ...

local DB = {}
ns.DB = DB

DB.DEFAULTS = { schema = ns.SCHEMA_VERSION, prices = {}, settings = {}, chars = {} }
DB.CHAR_DEFAULTS = { schema = ns.CHAR_SCHEMA_VERSION, probeLog = {} }
DB.KEYS = { "schema", "prices", "settings", "chars" }
DB.CHAR_KEYS = { "schema", "probeLog" }

-- Schema upgrades, MIGRATIONS[v](db) takes schema v to v + 1. Empty in M0.
local MIGRATIONS = {}

DB.db, DB.char, DB.status, DB.lost = nil, nil, nil, false

-- Counts table-valued leaves at prices[region][ruleset][house][itemID]; non-table nodes are skipped.
function DB.CountItems(db)
  local n = 0
  local prices = type(db) == "table" and db.prices
  if type(prices) ~= "table" then return 0 end
  for _, rulesets in pairs(prices) do
    if type(rulesets) == "table" then
      for _, houses in pairs(rulesets) do
        if type(houses) == "table" then
          for _, items in pairs(houses) do
            if type(items) == "table" then
              for _, item in pairs(items) do
                if type(item) == "table" then n = n + 1 end
              end
            end
          end
        end
      end
    end
  end
  return n
end

-- Moves top-level values whose type differs from the defaults' into tbl.corrupt[key]; records
-- prefix .. key in repaired.
local function setAside(tbl, keys, defaults, prefix, repaired)
  for _, key in ipairs(keys) do
    local v = tbl[key]
    if v ~= nil and type(v) ~= type(defaults[key]) then
      if type(tbl.corrupt) ~= "table" then tbl.corrupt = {} end
      tbl.corrupt[key] = v
      tbl[key] = nil
      repaired[#repaired + 1] = prefix .. key
    end
  end
end

local function validMarker(m)
  return type(m) == "table" and type(m.savedAt) == "number" and type(m.items) == "number"
end

local function kind(v)
  if type(v) == "table" then return "table" end
  if v == nil then return "nil" end
  return "invalid"
end

function DB.Touch()
  local API, db, char = ns.API, DB.db, DB.char
  db.savedAt = API.Now()
  db.itemCount = DB.CountItems(db)
  db.addonVersion = ns.VERSION
  if DB.lost and db.itemCount == 0 then return end
  DB.lost = false
  char.dbMarker = { savedAt = db.savedAt, items = db.itemCount }
end

function DB.Load()
  local API = ns.API
  local rawDb, rawChar = API.LoadSaved()
  local dbWas, charWas = kind(rawDb), kind(rawChar)
  local db = dbWas == "table" and rawDb or {}
  local char = charWas == "table" and rawChar or {}
  local marker = validMarker(char.dbMarker) and char.dbMarker or nil
  local dbItems = DB.CountItems(db)

  local verdict
  if marker == nil and dbWas ~= "table" then
    verdict = "first-run"
  elseif marker and marker.items > 0 and dbItems == 0 then
    verdict = "LOST"
  elseif marker and dbWas ~= "table" then
    verdict = "reset"
  else
    verdict = "ok"
  end

  local newerSchema = type(db.schema) == "number" and db.schema > ns.SCHEMA_VERSION
  local status = {
    verdict = verdict, dbWas = dbWas, charWas = charWas, dbItems = dbItems,
    dbSavedAt = type(db.savedAt) == "number" and db.savedAt or nil,
    markerItems = marker and marker.items or nil, markerSavedAt = marker and marker.savedAt or nil,
    newerSchema = newerSchema, charLost = false, repaired = {},
  }

  setAside(db, DB.KEYS, DB.DEFAULTS, "db.", status.repaired)
  setAside(char, DB.CHAR_KEYS, DB.CHAR_DEFAULTS, "char.", status.repaired)
  ns.Util.CopyDefaults(db, DB.DEFAULTS)
  ns.Util.CopyDefaults(char, DB.CHAR_DEFAULTS)
  if not newerSchema then
    for v = db.schema, ns.SCHEMA_VERSION - 1 do
      if MIGRATIONS[v] then MIGRATIONS[v](db) end
    end
  end
  if not marker then char.dbMarker = nil end

  API.StoreSaved(db, char)
  DB.db, DB.char, DB.status = db, char, status
  DB.lost = verdict == "LOST"

  if DB.lost then
    API.Print(("forevernomics: saved price data did not load. This character last saw %d items, saved %s. "):format(
      marker.items, API.FormatDate(marker.savedAt) or tostring(marker.savedAt))
      .. [[Exit the game now (no /reload, no character switch), then in WTF\Account\<account>\SavedVariables ]]
      .. [[copy forevernomics.lua.bak over forevernomics.lua before logging in again.]])
  end
  if newerSchema then
    API.Print(("forevernomics: saved data comes from a newer version (schema %d; this version reads schema %d). ")
      :format(db.schema, ns.SCHEMA_VERSION)
      .. "It is kept unchanged, but some values may not show correctly.")
  end
  if #status.repaired > 0 then
    API.Print(("forevernomics: some saved data had an unexpected format and was set aside (%s). "):format(
      table.concat(status.repaired, ", ")) .. "Prices may need a new scan.")
  end
  DB.Touch()
  return status
end

function DB.CheckCharacter(guid)
  if guid == nil then return end
  local db, status = DB.db, DB.status
  if status.charWas ~= "table" and db.chars[guid] then status.charLost = true end
  db.chars[guid] = db.chars[guid] or ns.API.Now()
end
