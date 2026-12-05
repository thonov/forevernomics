-- Loads the developer helper (dev/!ForevernomicsDev) into a strict sandbox, the way the game does.
local addon = require("helpers.addon")
local Sandbox = require("helpers.sandbox")

local dev = { DIR = "dev/!ForevernomicsDev/", NAME = "!ForevernomicsDev" }

-- dev.boot(state?) -> ns, fake, env: every helper toc file except API.lua and Checklist.lua, with ns.API a
-- fake_dev_api built from `state` and ns.Checklist = state.checklist. state.checklistFile (repo-relative)
-- is loaded after the other files in place of Checklist.lua and wins over state.checklist.
function dev.boot(state)
  local fake = require("helpers.fake_dev_api").new(state)
  local env = Sandbox.new()
  local ns = addon.load({
    files = addon.tocFiles(dev.DIR .. "!ForevernomicsDev.toc"), dir = dev.DIR, name = dev.NAME,
    except = { ["API.lua"] = true, ["Checklist.lua"] = true },
    ns = { API = fake, Checklist = state and state.checklist }, env = env,
  })
  if state and state.checklistFile then
    addon.load({ files = { state.checklistFile }, name = dev.NAME, ns = ns, env = env })
  end
  return ns, fake, env
end

return dev
