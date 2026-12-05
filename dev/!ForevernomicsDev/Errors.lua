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
