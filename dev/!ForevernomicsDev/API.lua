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
