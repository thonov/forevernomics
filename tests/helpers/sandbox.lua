-- Strict sandbox environment for addon files: only the pure-layer globals exist.
local Sandbox = {}

local PURE = {
  "assert", "error", "ipairs", "next", "pairs", "pcall", "xpcall", "select", "setmetatable",
  "getmetatable", "rawget", "rawset", "rawequal", "tonumber", "tostring", "type", "unpack",
  "coroutine", "math", "string", "table",
}
local TABLES = { coroutine = true, math = true, string = true, table = true }
-- Fields that do not exist in Lua 5.1 and must not leak in when tests run on 5.2+.
local NOT_51 = { table = { "unpack", "pack" }, math = { "ult" } }

local function copyTable(name, src)
  local t = {}
  for k, v in pairs(src) do t[k] = v end
  for _, k in ipairs(NOT_51[name] or {}) do t[k] = nil end
  return t
end

function Sandbox.new(opts)
  opts = opts or {}
  local env = {}
  for _, name in ipairs(PURE) do
    local v = _G[name]
    if name == "unpack" then v = _G.unpack or rawget(table, "unpack") end
    if TABLES[name] then v = copyTable(name, v) end
    env[name] = v
  end
  env._G = env
  for k, v in pairs(opts.globals or {}) do env[k] = v end
  if not opts.permissive then
    setmetatable(env, {
      __index = function(_, name)
        error("global '" .. tostring(name) .. "' is not available (tests/helpers/sandbox.lua)", 0)
      end,
    })
  end
  return env
end

return Sandbox
