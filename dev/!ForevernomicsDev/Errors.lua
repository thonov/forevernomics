local _, ns = ...

-- Runs at file load, before ADDON_LOADED. Forevernomics registers its slash command at its own
-- ADDON_LOADED, so if it is not there yet, the helper's files ran first.
ns.firstLoaded = not ns.API.IsFnLoaded()

-- ns.Store.AddError is looked up per error, so a replaced AddError is the one used.
ns.API.InstallErrorHandler(function(msg, stack) ns.Store.AddError(msg, stack) end)
