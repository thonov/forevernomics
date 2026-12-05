local _, ns = ...

-- Panel: the pure view model of the in-game panel and the copy-box texts. API.CreatePanel draws them.
local Panel = {}
ns.Panel = Panel

Panel.HINT = "run tools\\devwatch.ps1 once to create Checklist.lua"

local function list(v)
  if type(v) == "table" then return v end
  return {}
end

local function str(v)
  if v == nil then return "" end
  return tostring(v)
end

local function buttonsOf(row)
  local buttons = {}
  if row.action == "slash" then
    buttons[#buttons + 1] = { label = "Run", kind = "slash", args = row.args }
  elseif row.action == "read" then
    buttons[#buttons + 1] = { label = "Read", kind = "read", reads = row.reads }
  elseif row.action == "answer" then
    for _, q in ipairs(list(row.questions)) do
      for _, c in ipairs(list(q.choices)) do
        buttons[#buttons + 1] = { label = str(q.label) .. ": " .. str(c.label), kind = "answer", row = row.id,
                                  subject = q.subject, choice = c.key }
      end
    end
  end
  return buttons
end

-- Model(checklist, newErrors) -> { title, errors, rows }: checklist in the Checklist.lua schema (or nil),
-- newErrors this session's error entries; errors is their number.
function Panel.Model(checklist, newErrors)
  local model = { errors = #list(newErrors), rows = {} }
  if type(checklist) ~= "table" or type(checklist.rows) ~= "table" then
    model.title = "Forevernomics Dev"
    model.rows[1] = { id = "", label = "No checklist", text = Panel.HINT, status = "", note = "", buttons = {} }
    return model
  end
  model.title = ("Forevernomics Dev: %s (data %s)"):format(str(checklist.milestone), str(checklist.dataBuild))
  for _, row in ipairs(checklist.rows) do
    if type(row) == "table" then
      model.rows[#model.rows + 1] = { id = str(row.id), label = str(row.label), text = str(row.text),
                                      status = str(row.status), note = str(row.note), buttons = buttonsOf(row) }
    end
  end
  return model
end

-- Compact one-line text of a value: keys sorted (numbers first), lists as { a, b }.
local compact

local function quote(s)
  s = s:gsub("\\", "\\\\"):gsub("\"", "\\\""):gsub("\n", "\\n"):gsub("\r", "\\r")
  return "\"" .. s .. "\""
end

local function keyBefore(a, b)
  local ta, tb = type(a), type(b)
  if ta ~= tb then return ta == "number" end
  if ta == "number" or ta == "string" then return a < b end
  return tostring(a) < tostring(b)
end

local function isList(t)
  local n = 0
  for _ in pairs(t) do n = n + 1 end
  return n == #t
end

function compact(v)
  local t = type(v)
  if t == "string" then return quote(v) end
  if t ~= "table" then return tostring(v) end
  local parts = {}
  if isList(v) then
    for _, item in ipairs(v) do parts[#parts + 1] = compact(item) end
    return "{" .. table.concat(parts, ",") .. "}"
  end
  local keys = {}
  for k in pairs(v) do keys[#keys + 1] = k end
  table.sort(keys, keyBefore)
  for _, k in ipairs(keys) do
    local key
    if type(k) == "string" and k:match("^[%a_][%w_]*$") then
      key = k
    elseif type(k) == "string" then
      key = "[" .. quote(k) .. "]"
    else
      key = "[" .. tostring(k) .. "]"
    end
    parts[#parts + 1] = key .. "=" .. compact(v[k])
  end
  return "{" .. table.concat(parts, ",") .. "}"
end
Panel.Compact = compact

local function lastText(records)
  local data
  for _, r in ipairs(records) do
    if r.kind == "slash" and type(r.data) == "table" then data = r.data end
  end
  if not data then return "no /fn output this session" end
  local lines = { ("/fn %s -> %s"):format(str(data.args), data.ok and "ok" or ("error: " .. str(data.err))) }
  for _, line in ipairs(list(data.lines)) do lines[#lines + 1] = str(line) end
  return table.concat(lines, "\n")
end

local function errorsText(errors)
  if #errors == 0 then return "no errors this session" end
  local blocks = {}
  for i, e in ipairs(errors) do
    local head = ("[%d] %s (x%s, Forevernomics %s, helper %s)"):format(i, str(e.msg), str(e.count or 1),
      e.fnVersion and str(e.fnVersion) or "?", e.helper and str(e.helper) or "?")
    local stack = str(e.stack)
    blocks[#blocks + 1] = stack ~= "" and (head .. "\n" .. stack) or head
  end
  return table.concat(blocks, "\n\n")
end

local function sessionText(session, records, errors)
  local lines = { ("session %s: %d records, %d errors"):format(str(session), #records, #errors) }
  for _, r in ipairs(records) do lines[#lines + 1] = str(r.kind) .. " " .. compact(r.data) end
  return table.concat(lines, "\n")
end

-- CopyText(which, store) -> text for the copy box: "last" (the last /fn output), "errors" (this session's
-- errors with stacks) or "session" (one line per record this session). store is ns.Store.
function Panel.CopyText(which, store)
  local session = store.Session()
  local records, errors = store.Since(session)
  if which == "last" then return lastText(records) end
  if which == "errors" then return errorsText(errors) end
  return sessionText(session, records, errors)
end
