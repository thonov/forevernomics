local _, ns = ...

-- Runs at file load, before ADDON_LOADED. Forevernomics registers its slash command at its own
-- ADDON_LOADED, so if it is not there yet, the helper's files ran first.
ns.firstLoaded = not ns.API.IsFnLoaded()

-- ns.Store.AddError is looked up per error, so a replaced AddError is the one used. An error the helper's
-- dispatcher already recorded and now forwards (ns.forwardingError) is not recorded twice.
ns.API.InstallErrorHandler(function(msg, stack)
  if ns.forwardingError then return end
  ns.Store.AddError(msg, stack)
end)

ns.NO_CAPTURE = "error capture is not active (another addon such as BugGrabber owns the error handler)"

-- BugGrabber (loaded before the helper) keeps the error handler to itself; its callback still hands the
-- helper each error. While the helper's own handler is active, it already recorded the error.
-- An error whose message this session already stored (the dispatcher recorded it, then BugGrabber grabbed
-- the forwarded copy, perhaps later) is skipped: each error appears once in /fnd errors.
local function onGrabbed(msg, stack)
  if ns.forwardingError or ns.API.ErrorCaptureActive() then return end
  local _, errors = ns.Store.Since(ns.Store.Session())
  for _, e in ipairs(errors or {}) do
    if e.msg == msg then return end
  end
  ns.Store.AddError(msg, stack)
end

ns.bugGrabberHooked = false

-- Called at file load and again at PLAYER_LOGIN (Init.lua); registers the callback once.
function ns.HookBugGrabber()
  if not ns.bugGrabberHooked then ns.bugGrabberHooked = ns.API.HookBugGrabber(onGrabbed) == true end
end

ns.HookBugGrabber()
