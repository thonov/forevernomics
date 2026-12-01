local _, ns = ...

local Slash = {}
ns.Slash = Slash

local commands = {} -- name -> fn(rest)
local helpLines = {} -- registration order

function Slash.AddCommand(name, fn, helpLine)
  if commands[name] then error("duplicate slash command: " .. name, 0) end
  commands[name] = fn
  helpLines[#helpLines + 1] = helpLine
end

local function printHelp()
  local API = ns.API
  API.Print(("forevernomics %s commands:"):format(tostring(ns.VERSION or "?")))
  for _, line in ipairs(helpLines) do API.Print(line) end
end

local function q(v)
  if v == nil then return "?" end
  return tostring(v)
end

local function printVersion()
  local API = ns.API
  local b = API.GetBuildInfo() or {}
  local client
  if b.version ~= nil and b.build ~= nil then client = b.version .. "." .. b.build end
  local schema = ns.DB.db and ns.DB.db.schema
  API.Print(("forevernomics %s | saved data schema %s | data tables %s | client %s (interface %s)"):format(
    q(ns.VERSION), q(schema), (ns.Data and ns.Data.clientBuild) and tostring(ns.Data.clientBuild) or "none",
    q(client), q(b.interface)))
end

function Slash.Handle(msg)
  local name, rest = ns.Util.SplitFirst(msg or "")
  if name == "" then
    ns.API.Print("forevernomics: the window is not available in this version.")
    printHelp()
    return
  end
  local fn = commands[name]
  if fn then
    fn(rest)
  else
    ns.API.Print(('forevernomics: unknown command "%s".'):format(name))
    printHelp()
  end
end

function Slash.Register()
  ns.API.RegisterSlash("FOREVERNOMICS", { "/fn", "/forevernomics" }, Slash.Handle)
end

Slash.AddCommand("help", printHelp, "  /fn help - this list")
Slash.AddCommand("version", printVersion, "  /fn version - addon, saved data and client versions")
