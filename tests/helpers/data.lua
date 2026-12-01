-- Loads generated Data/*.lua files (or the checked-in fixture copies) in the addon sandbox.
local addon = require("helpers.addon")

local data = {}

data.NAMES = { "Meta", "Crates", "Writs", "Rewards", "Recipes", "Vendor", "Tracked", "AHZones", "Fees", "Overrides" }

local function path(dir, name)
  return dir .. "/" .. name .. ".lua"
end

function data.exists(dir, name)
  local f = io.open(path(dir, name), "rb")
  if f then f:close() end
  return f ~= nil
end

-- data.load(dir) -> ns.Data, with every existing <dir>/<Name>.lua loaded in toc order.
function data.load(dir)
  local files = {}
  for _, name in ipairs(data.NAMES) do
    if data.exists(dir, name) then files[#files + 1] = path(dir, name) end
  end
  local ns = addon.load({ files = files, ns = {} })
  return ns.Data or {}
end

local THREE = { Crates = true, Writs = true, Rewards = true, Vendor = true }

-- data.resolve(Data, path) -> found, value. Handles "<Table>.<key>.<field>" for Crates, Writs, Rewards
-- and Vendor; returns false for Recipes.* and for two-segment record paths.
function data.resolve(Data, p)
  local segs = {}
  for seg in p:gmatch("[^%.]+") do segs[#segs + 1] = tonumber(seg) or seg end
  if #segs ~= 3 or not THREE[segs[1]] then return false end
  local tbl = Data[segs[1]]
  local rec = tbl and tbl[segs[2]]
  if type(rec) ~= "table" then return false end
  return true, rec[segs[3]]
end

return data
