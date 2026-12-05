local _, ns = ...

-- Actions: run /fn and keep what it prints, read names, save answers. Each gives one raw record (Helper
-- record contract); nothing here is judged.
local Actions = {}
ns.Actions = Actions

Actions.last = nil -- the last slash record's data, for the copy box

local hooked = false
local capture -- the lines list while /fn runs, else nil

-- Forevernomics' API.Print escapes "|" as "||"; the captured line gets the text it printed back.
local function onChat(text)
  if capture then capture[#capture + 1] = (ns.API.SafeString(text):gsub("||", "|")) end
end

-- RunSlash(args, opts?) -> lines: the chat lines shown while /fn <args> ran. The chat hook goes in on the
-- first run, not at load, so a run right after ADDON_LOADED works too. An error /fn throws is stored with its
-- stack (row 1 judges Forevernomics' load errors) and forwarded to the game, as the dispatcher does.
-- opts.keepLast: the run is recorded but Actions.last (the copy box's "Last output") stays the user's last
-- Run (the AH auto-probe passes it).
function Actions.RunSlash(args, opts)
  local API = ns.API
  if not hooked then hooked = API.HookChat(onChat) == true end
  local outer = capture
  local lines = {}
  capture = lines
  local ok, err, stack = API.RunFnSlash(args)
  capture = outer
  local data = { args = args, ok = ok == true, lines = lines }
  if not data.ok then data.err = API.SafeString(err) end
  if not data.ok and stack ~= nil then
    pcall(ns.Store.AddError, data.err, stack)
    ns.forwardingError = true
    pcall(API.ReportError, err)
    ns.forwardingError = false
  end
  if not (type(opts) == "table" and opts.keepLast) then Actions.last = data end
  ns.Store.Add("slash", data)
  return lines
end

local READ_KINDS = {
  currency = { field = "currencies", get = "GetCurrencyName" },
  faction = { field = "factions", get = "GetFactionName" },
}

-- Read(reads): one read record with the names of a row's reads ({ { kind, id }, ... }); a name the game
-- does not give is left out, and so is an empty map.
function Actions.Read(reads)
  local data = {}
  for _, entry in ipairs(type(reads) == "table" and reads or {}) do
    local how = type(entry) == "table" and READ_KINDS[entry.kind]
    if how and entry.id ~= nil then
      local name = ns.API[how.get](entry.id)
      if name ~= nil then
        data[how.field] = data[how.field] or {}
        data[how.field][entry.id] = ns.API.SafeString(name)
      end
    end
  end
  ns.Store.Add("read", data)
  return data
end

function Actions.Answer(rowId, subject, choice)
  ns.Store.Add("answer", { row = rowId, subject = subject, choice = choice })
  ns.API.Print(("Forevernomics Dev: row %s %s: %s saved"):format(tostring(rowId), tostring(subject), tostring(choice)))
end
