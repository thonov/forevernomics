-- FakeDevAPI: the test double for dev/!ForevernomicsDev/API.lua. Same function names, state in fake.ctl.state.
local FakeDevAPI = {}

local function copy(t)
  if type(t) ~= "table" then return t end
  local c = {}
  for k, v in pairs(t) do c[k] = v end
  return c
end

-- A constructor, never a module-level table, so no two fakes share any nested table.
local function defaults()
  return {
    now = 1795996800, time = 0,
    db = nil, -- ForevernomicsDevDB as the game loaded it
    identity = { char = "Thon", realm = "Realm", faction = "Horde", build = "1.60.1.71139" },
    helperVersion = "0.1.0", fnVersion = "0.1.0",
    fnLoadedAtStart = false, -- Forevernomics' slash command already registered when the helper loads
    stack = "fake stack", -- what debugstack returns (error handler and Stack)
  }
end

function FakeDevAPI.new(state)
  local s = defaults()
  for k, v in pairs(state or {}) do s[k] = v end
  if s.fnLoaded == nil then s.fnLoaded = s.fnLoadedAtStart end

  local handler
  local timers, seq = {}, 0
  local ctl = { state = s, printed = {}, registered = {}, slash = {}, prevErrors = {} }
  local fake = { ctl = ctl }

  -- The game's handler before the helper chained its own: records each message.
  local errorHandler = function(msg) ctl.prevErrors[#ctl.prevErrors + 1] = msg end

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

  -- Raises a Lua error the way the client does: it calls the current error handler with the message only.
  function ctl.raise(msg) errorHandler(msg) end

  function fake.SetEventHandler(fn) handler = fn end
  function fake.RegisterEvent(e) ctl.registered[e] = true end
  function fake.After(sec, fn)
    seq = seq + 1
    timers[#timers + 1] = { at = s.time + sec, seq = seq, fn = fn }
  end
  function fake.Now() return s.now end
  function fake.LoadDB() return s.db end
  function fake.StoreDB(db) s.db = db end
  function fake.GetIdentity() return copy(s.identity) end
  function fake.GetHelperVersion() return s.helperVersion end
  function fake.GetFnVersion() return s.fnVersion end
  function fake.IsFnLoaded() return s.fnLoaded == true end
  local function safeString(v)
    local ok, text = pcall(tostring, v)
    if ok and type(text) == "string" then return text end
    return "<unprintable>"
  end
  fake.SafeString = safeString
  -- Chains like API.lua: onError (and its arguments) under pcall, then the previous handler, always.
  function fake.InstallErrorHandler(onError)
    local prev = errorHandler
    errorHandler = function(msg, ...)
      pcall(function() onError(safeString(msg), s.stack) end)
      return prev(msg, ...)
    end
  end
  function fake.Stack() return s.stack end
  function fake.ReportError(msg) pcall(errorHandler, msg) end
  function fake.RegisterSlash(fn) ctl.slash.FNDEV = { commands = { "/fnd" }, handler = fn } end
  function fake.Print(text) ctl.printed[#ctl.printed + 1] = text end

  return fake
end

return FakeDevAPI
