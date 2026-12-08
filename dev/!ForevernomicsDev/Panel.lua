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

-- Markers written by ingest ({item:<id>}, {currency:<id>}, {faction:<id>}) in a row's texts become what the
-- game shows: linkOf(kind, id) -> link, name. Items and currencies get their in-game link; a faction (no link
-- exists) its name; until the game has the data, "<kind> <id>" is shown. When two of one row share a name, the
-- ID follows in grey, so they can be told apart. Button labels get the plain "[name]" instead: a link on a
-- button is not clickable, and a click there answers the question.
local MARKER = "{(%a+):(%d+)}"
local KINDS = { item = true, currency = true, faction = true }
local GREY = "|cff808080"

local function rowTexts(row)
  local texts = { row.text, row.note }
  for _, q in ipairs(list(row.questions)) do
    texts[#texts + 1] = q.label
    for _, c in ipairs(list(q.choices)) do texts[#texts + 1] = c.label end
  end
  return texts
end

local function linkerOf(row, linkOf)
  local found, order = {}, {}
  for _, text in ipairs(rowTexts(row)) do
    for kind, id in str(text):gmatch(MARKER) do
      local key = kind .. ":" .. id
      if KINDS[kind] and not found[key] then
        found[key] = true
        order[#order + 1] = { key = key, kind = kind, id = id }
      end
    end
  end
  local shown, plainText, byName, names = {}, {}, {}, {}
  for _, m in ipairs(order) do
    local link, name
    if linkOf then link, name = linkOf(m.kind, tonumber(m.id)) end
    local hasName = type(name) == "string" and name ~= ""
    if type(link) == "string" and link ~= "" then
      shown[m.key], plainText[m.key] = link, "[" .. (hasName and name or m.id) .. "]"
    elseif hasName then
      shown[m.key], plainText[m.key] = name, name
    else
      plainText[m.key] = m.kind .. " " .. m.id
      -- An item the game has not loaded yet is still a link: its tooltip and click load the item.
      shown[m.key] = m.kind == "item" and "|cffffffff|Hitem:" .. m.id .. "|h[item " .. m.id .. "]|h|r"
        or plainText[m.key]
    end
    if hasName then
      names[m.key] = name
      byName[name] = (byName[name] or 0) + 1
    end
  end
  for key, name in pairs(names) do
    if byName[name] > 1 then
      local id = GREY .. "(" .. key:match("%d+$") .. ")|r"
      shown[key] = shown[key] .. " " .. id
      plainText[key] = plainText[key] .. " " .. id
    end
  end
  local function link(text)
    return (str(text):gsub(MARKER, function(kind, id) return shown[kind .. ":" .. id] end))
  end
  local function label(text)
    return (str(text):gsub(MARKER, function(kind, id) return plainText[kind .. ":" .. id] end))
  end
  return link, label
end

local function buttonsOf(row, link, label)
  local buttons = {}
  if row.action == "slash" then
    buttons[#buttons + 1] = { label = "Run", kind = "slash", args = row.args }
  elseif row.action == "read" then
    buttons[#buttons + 1] = { label = "Read", kind = "read", reads = row.reads }
  elseif row.action == "answer" then
    for _, q in ipairs(list(row.questions)) do
      for _, c in ipairs(list(q.choices)) do
        local choice = label(c.label)
        buttons[#buttons + 1] = { label = label(q.label) .. ": " .. choice, kind = "answer", row = row.id,
                                  subject = q.subject, choice = c.key, question = link(q.label),
                                  choiceLabel = choice }
      end
    end
  end
  return buttons
end

Panel.AUTO = "recorded automatically"

-- The status tag after a row's step, coloured: done green, open yellow, to redo or check orange/red.
Panel.STATUS_COLORS = {
  pass = "ff20ff20", open = "ffffd100", differs = "ffff8000", unattributed = "ffff8000", ["needs you"] = "ffff2020",
}

function Panel.StatusTag(status)
  status = str(status)
  if status == "" then return "" end
  local color = Panel.STATUS_COLORS[status]
  if not color then return "[" .. status .. "]" end
  return "|c" .. color .. "[" .. status .. "]|r"
end

-- A passive row's note says that nothing needs pressing.
local function noteOf(row)
  local note = str(row.note)
  if row.action ~= "passive" then return note end
  if note == "" then return Panel.AUTO end
  return Panel.AUTO .. "; " .. note
end

-- A passed row starts collapsed, any other row open. shown[id] = { status, open } is the player's choice
-- from the row's +/- button; it holds only while the row keeps that status, so a row the player opened
-- collapses by itself once it passes.
local function collapsedOf(row, shown)
  local choice = type(shown) == "table" and shown[str(row.id)] or nil
  if type(choice) == "table" and choice.status == str(row.status) then return not choice.open end
  return str(row.status) == "pass"
end

-- Model(checklist, newErrors, linkOf, shown) -> { title, errors, rows, footer }: checklist in the Checklist.lua
-- schema (or nil), newErrors this session's error entries; errors is their number. linkOf(kind, id) -> link,
-- name (or nil) gives the links and names (see linkerOf); shown the rows the player opened or closed (see
-- collapsedOf). The footer buttons open the copy box; a row's toggle button opens or closes it.
function Panel.Model(checklist, newErrors, linkOf, shown)
  local n = #list(newErrors)
  local model = { errors = n, rows = {}, footer = {
    { label = n .. " errors", kind = "copy", which = "errors" },
    { label = "Last output", kind = "copy", which = "last" },
    { label = "Session", kind = "copy", which = "session" },
  } }
  if type(checklist) ~= "table" or type(checklist.rows) ~= "table" then
    model.title = "Forevernomics Dev"
    model.rows[1] = { id = "", label = "No checklist", text = Panel.HINT, status = "", statusTag = "",
                      note = "", buttons = {} }
    return model
  end
  model.title = ("Forevernomics Dev: %s (data %s)"):format(str(checklist.milestone), str(checklist.dataBuild))
  for _, row in ipairs(checklist.rows) do
    if type(row) == "table" then
      local link, label = linkerOf(row, linkOf)
      local collapsed = collapsedOf(row, shown)
      model.rows[#model.rows + 1] = { id = str(row.id), label = str(row.label), text = link(row.text),
                                      status = str(row.status), statusTag = Panel.StatusTag(row.status),
                                      note = link(noteOf(row)),
                                      buttons = buttonsOf(row, link, label), auto = row.action == "passive" or nil,
                                      collapsed = collapsed,
                                      toggle = { label = collapsed and "+" or "-", kind = "toggle", row = str(row.id),
                                                 status = str(row.status), open = collapsed } }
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

local function lastText(records, data)
  if type(data) ~= "table" then
    data = nil
    for _, r in ipairs(records) do
      if r.kind == "slash" and type(r.data) == "table" then data = r.data end
    end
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
  local head = ("session %s (since the last /reload): %d records, %d errors"):format(str(session), #records, #errors)
  local lines = { head }
  for _, r in ipairs(records) do lines[#lines + 1] = str(r.kind) .. " " .. compact(r.data) end
  return table.concat(lines, "\n")
end

-- CopyText(which, store) -> text for the copy box: "last" (the last /fn output), "errors" (this session's
-- errors with stacks) or "session" (one line per record since the last /reload). store is ns.Store; last is
-- ns.Actions.last (passed in, so this file stays pure), else the last slash record of the session is used.
function Panel.CopyText(which, store, last)
  local session = store.Session()
  local records, errors = store.Since(session)
  if which == "last" then return lastText(records, last) end
  if which == "errors" then return errorsText(errors) end
  return sessionText(session, records, errors)
end
