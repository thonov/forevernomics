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
  return tostring(v)
end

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
  ForevernomicsDevDB = db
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

-- Chains onto the current error handler: onError(msg, stack) runs under pcall, then the previous handler
-- always gets the original arguments.
function API.InstallErrorHandler(onError)
  safe(function()
    local prev = geterrorhandler()
    seterrorhandler(function(msg, ...)
      pcall(onError, safeString(msg), safeString(debugstack(2)))
      return prev(msg, ...)
    end)
  end)
end

-- Slash command and chat ----------------------------------------------------------------------------------

function API.RegisterSlash(fn)
  SLASH_FNDEV1 = "/fnd"
  SlashCmdList.FNDEV = fn
end

function API.Print(text)
  safe(function() DEFAULT_CHAT_FRAME:AddMessage((tostring(text):gsub("|", "||"))) end)
end
