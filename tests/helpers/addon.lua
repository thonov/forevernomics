-- Loads the addon's toc files into a sandbox, the way the game does.
local Sandbox = require("helpers.sandbox")

local addon = { NAME = "Forevernomics" }

local function readFile(path)
  local f = assert(io.open(path, "rb"))
  local src = f:read("*a")
  f:close()
  if src:sub(1, 3) == "\239\187\191" then src = src:sub(4) end
  return src
end

function addon.tocFiles(path)
  path = path or (addon.NAME .. ".toc")
  local files = {}
  for line in readFile(path):gmatch("[^\r\n]+") do
    line = line:match("^%s*(.-)%s*$")
    if line ~= "" and line:sub(1, 1) ~= "#" and line:match("%.lua$") then
      files[#files + 1] = (line:gsub("\\", "/"))
    end
  end
  return files
end

local function compile(src, path, env)
  if loadstring then
    local chunk, err = loadstring(src, "@" .. path)
    if not chunk then error(err, 0) end
    setfenv(chunk, env)
    return chunk
  end
  local chunk, err = load(src, "@" .. path, "t", env)
  if not chunk then error(err, 0) end
  return chunk
end

-- addon.load(opts?) -> ns, env. opts: files (toc entries, default this addon's toc), except (set of toc
-- entries to skip), ns, env or sandbox, name (the addon name passed to each file, default addon.NAME) and
-- dir (a prefix joined onto each toc entry to open it, default "").
function addon.load(opts)
  opts = opts or {}
  local files = opts.files or addon.tocFiles()
  local except = opts.except or {}
  local ns = opts.ns or {}
  local env = opts.env or Sandbox.new(opts.sandbox)
  local name = opts.name or addon.NAME
  local dir = opts.dir or ""
  for _, entry in ipairs(files) do
    if not except[entry] then
      local path = dir .. entry
      compile(readFile(path), path, env)(name, ns)
    end
  end
  return ns, env
end

-- addon.boot(state?) -> ns, fake, env: loads every toc file except Core/API.lua into a strict sandbox,
-- with ns.API set to a FakeAPI built from `state`.
function addon.boot(state)
  local fake = require("helpers.fake_api").new(state)
  local ns, env = addon.load({ except = { ["Core/API.lua"] = true }, ns = { API = fake } })
  return ns, fake, env
end

return addon
