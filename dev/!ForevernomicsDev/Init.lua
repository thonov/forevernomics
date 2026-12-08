local addonName, ns = ...

-- Bootstrap: a small event dispatcher, the saved table and /fnd. Handlers read ns.API when they run.
local Init = {}
ns.Init = Init

local handlers = {} -- event -> ordered list of fn

-- Runs fn(...) under xpcall. An error is stored with its stack and forwarded to the game's handler.
local function protect(fn, ...)
  local args, n = { ... }, select("#", ...)
  local ok, err = xpcall(function() fn(unpack(args, 1, n)) end, function(msg)
    return { msg = msg, stack = ns.API.Stack(2) }
  end)
  if not ok then
    local msg = type(err) == "table" and err.msg or err
    local stack = type(err) == "table" and err.stack or nil
    -- A safe string, so an error object whose __tostring throws is still stored.
    pcall(ns.Store.AddError, ns.API.SafeString(msg), stack or "")
    -- Shown in game too; Errors.lua skips recording it a second time.
    ns.forwardingError = true
    pcall(ns.API.ReportError, msg)
    ns.forwardingError = false
  end
end

local function dispatch(event, ...)
  local list = handlers[event]
  if not list then return end
  local snapshot = {}
  for i, fn in ipairs(list) do snapshot[i] = fn end
  for _, fn in ipairs(snapshot) do protect(fn, event, ...) end
end

function Init.On(event, fn)
  local list = handlers[event]
  if not list then
    list = {}
    handlers[event] = list
    ns.API.RegisterEvent(event)
  end
  list[#list + 1] = fn
end

local view -- the panel, made on the first /fnd that needs it
local viewTried = false -- CreatePanel is called once; a failed creation is not retried

local function copyText(which)
  return ns.Panel.CopyText(which, ns.Store, ns.Actions.last)
end

-- Items the last render showed without a link (not loaded yet): their GET_ITEM_INFO_RECEIVED draws again.
-- A missed or failed load is retried a few times; tries counts the renders each item was still missing in.
local waiting, tries = {}, {}
local queued = {} -- [reason] = true while a redraw for it waits: "loaded" or "retry"
local RETRIES, RETRY_SECONDS = 3, 2

local function linkOf(kind, id)
  local API = ns.API
  if kind == "item" then
    local link, name = API.ItemLink(id)
    if not link then waiting[id] = true end
    return link, name
  elseif kind == "currency" then
    return API.CurrencyLink(id), API.GetCurrencyName(id)
  elseif kind == "faction" then
    return nil, API.GetFactionName(id)
  end
end

-- Rows the player opened or closed with their +/- button: [row id] = { status, open } (see Panel.Model).
local shown = {}

local render

-- One queued redraw per reason: later requests for the same reason are folded into it.
local function queueRedraw(reason, seconds)
  if queued[reason] then return end
  queued[reason] = true
  ns.API.After(seconds, function()
    queued[reason] = nil
    protect(render)
  end)
end

render = function()
  local _, errors = ns.Store.Since(ns.Store.Session())
  waiting = {}
  view:Render(ns.Panel.Model(ns.Checklist, errors, linkOf, shown))
  local again = false
  for id in pairs(waiting) do
    tries[id] = (tries[id] or 0) + 1
    if tries[id] <= RETRIES then again = true end
  end
  if again then queueRedraw("retry", RETRY_SECONDS) end
end

-- A panel button: a footer button opens the copy box; a row button runs its action, then the panel is
-- drawn again.
local function onClick(button)
  protect(function()
    if type(button) ~= "table" then return end
    local Actions = ns.Actions
    if button.kind == "copy" then
      view:ShowCopy(copyText(button.which))
      return
    elseif button.kind == "slash" then
      Actions.RunSlash(button.args)
    elseif button.kind == "read" then
      Actions.Read(button.reads)
    elseif button.kind == "answer" then
      Actions.Answer(button.row, button.subject, button.choice)
    elseif button.kind == "toggle" then
      shown[button.row] = { status = button.status, open = button.open }
    end
    render()
  end)
end

local function ensureView()
  if not viewTried then
    viewTried = true
    view = ns.API.CreatePanel({ onClick = onClick })
  end
  if not view then ns.API.Print("Forevernomics Dev: the panel could not be created") end
  return view
end

-- Several items load at once: one redraw shortly after the first of them. A failed load (no such item)
-- draws nothing itself; the bounded retries above ask once more.
Init.On("GET_ITEM_INFO_RECEIVED", function(_, id, success)
  if success ~= true or not view or not waiting[tonumber(id)] then return end
  queueRedraw("loaded", 0.2)
end)

local COPY = { copy = "session", errors = "errors", last = "last" }

-- /fnd: toggle the panel; /fnd copy | errors | last: the copy box.
function Init.Slash(msg)
  local cmd = tostring(msg or ""):match("^%s*(.-)%s*$"):lower()
  if cmd == "" then
    if ensureView() then
      render()
      view:Toggle()
    end
  elseif COPY[cmd] then
    if ensureView() then view:ShowCopy(copyText(COPY[cmd])) end
  else
    ns.API.Print("Forevernomics Dev: /fnd [copy | errors | last]")
  end
end

local attached = false

ns.API.SetEventHandler(dispatch)

Init.On("ADDON_LOADED", function(_, name)
  if attached or name ~= addonName then return end
  attached = true
  local API = ns.API
  local db = ns.Store.Attach(API.LoadDB())
  API.StoreDB(db)
  API.RegisterSlash(function(msg) protect(Init.Slash, msg) end)
end)

Init.On("PLAYER_LOGIN", function()
  local API = ns.API
  ns.HookBugGrabber()
  -- Checked now, not only at load: an addon loaded after the helper may have set its own handler.
  local capture = API.ErrorCaptureActive() == true
  ns.Store.Add("session", {
    helper = API.GetHelperVersion(), fnLoaded = API.IsFnLoaded(), fnVersion = API.GetFnVersion(),
    firstLoaded = ns.firstLoaded, errorCapture = capture,
  })
  if not capture then ns.Store.AddError(ns.NO_CAPTURE, "") end
  ns.Recorders.Start()
end)
