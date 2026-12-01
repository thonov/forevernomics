local _, ns = ...

local Util = {}
ns.Util = Util

function Util.Trim(s)
  return (s:match("^%s*(.-)%s*$"))
end

-- First whitespace-separated word (lowercased) and the trimmed remainder in its original case.
function Util.SplitFirst(s)
  if type(s) ~= "string" then return "", "" end
  local first, rest = s:match("^%s*(%S+)%s*(.-)%s*$")
  if not first then return "", "" end
  return first:lower(), rest
end

function Util.Words(s)
  local words = {}
  for w in s:gmatch("%S+") do words[#words + 1] = w end
  return words
end

local function deepCopy(v)
  if type(v) ~= "table" then return v end
  local c = {}
  for k, x in pairs(v) do c[k] = deepCopy(x) end
  return c
end

-- Fills missing keys from defaults, recursing into tables present on both sides. Never overwrites.
function Util.CopyDefaults(dst, defaults)
  for k, v in pairs(defaults) do
    local cur = dst[k]
    if cur == nil then
      dst[k] = deepCopy(v)
    elseif type(cur) == "table" and type(v) == "table" then
      Util.CopyDefaults(cur, v)
    end
  end
  return dst
end

function Util.NpcIDFromGUID(guid)
  if type(guid) ~= "string" then return nil end
  local fields = {}
  for f in (guid .. "-"):gmatch("([^-]*)-") do fields[#fields + 1] = f end
  local kind, id = fields[1], fields[6]
  if kind ~= "Creature" and kind ~= "Vehicle" then return nil end
  return tonumber(id)
end
