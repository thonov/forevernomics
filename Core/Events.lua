local _, ns = ...

local Events = {}
ns.Events = Events

local handlers = {} -- event -> ordered list of fn

function Events.Attach()
  ns.API.SetEventHandler(Events.Dispatch)
end

function Events.On(event, fn)
  local list = handlers[event]
  if not list then
    list = {}
    handlers[event] = list
  end
  for _, existing in ipairs(list) do
    if existing == fn then return end
  end
  list[#list + 1] = fn
  if #list == 1 then ns.API.RegisterEvent(event) end
end

function Events.Off(event, fn)
  local list = handlers[event]
  if not list then return end
  for i, existing in ipairs(list) do
    if existing == fn then
      table.remove(list, i)
      break
    end
  end
  if #list == 0 then
    handlers[event] = nil
    ns.API.UnregisterEvent(event)
  end
end

function Events.Dispatch(event, ...)
  local list = handlers[event]
  if not list then return end
  local snapshot = {}
  for i, fn in ipairs(list) do snapshot[i] = fn end
  for _, fn in ipairs(snapshot) do
    local ok, err = pcall(fn, event, ...)
    if not ok then ns.API.ReportError(err) end
  end
end
