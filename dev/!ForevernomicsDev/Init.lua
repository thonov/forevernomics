local addonName, ns = ...

-- Bootstrap: a small event dispatcher, the saved table and /fnd. Handlers read ns.API when they run.
local Init = {}
ns.Init = Init

local handlers = {} -- event -> ordered list of fn

local function dispatch(event, ...)
  local list = handlers[event]
  if not list then return end
  local snapshot = {}
  for i, fn in ipairs(list) do snapshot[i] = fn end
  for _, fn in ipairs(snapshot) do
    local ok, err = pcall(fn, event, ...)
    if not ok then pcall(ns.Store.AddError, err, "") end
  end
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

function Init.Slash()
  local records, errors = ns.Store.Since(ns.Store.Session())
  ns.API.Print(("Forevernomics Dev: %d records, %d errors this session"):format(#records, #errors))
end

local attached = false

ns.API.SetEventHandler(dispatch)

Init.On("ADDON_LOADED", function(_, name)
  if attached or name ~= addonName then return end
  attached = true
  local API = ns.API
  local db = ns.Store.Attach(API.LoadDB())
  API.StoreDB(db)
  API.RegisterSlash(Init.Slash)
end)

Init.On("PLAYER_LOGIN", function()
  local API = ns.API
  ns.Store.Add("session", {
    helper = API.GetHelperVersion(), fnLoaded = API.IsFnLoaded(), fnVersion = API.GetFnVersion(),
    firstLoaded = ns.firstLoaded,
  })
end)
