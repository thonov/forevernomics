local dev = require("helpers.dev_addon")

local MSG = "Interface/AddOns/Forevernomics/Core/Probe.lua:3: boom"

describe("Error capture", function()
  it("records the error and still calls the previous handler", function()
    local ns, fake = dev.boot({ now = 5000, helperVersion = "0.1.0", fnVersion = "0.2.0", stack = "stack text" })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.raise(MSG)
    assert.same({ MSG }, fake.ctl.prevErrors)
    local e = ns.Store.db.errors[1]
    assert.equals(MSG, e.msg)
    assert.equals("stack text", e.stack)
    assert.equals(1, e.count)
    assert.equals(5000, e.t)
    assert.equals("0.2.0", e.fnVersion)
    assert.equals("0.1.0", e.helper)
  end)

  it("calls the previous handler even when recording fails", function()
    local ns, fake = dev.boot({ now = 5000 })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    ns.Store.AddError = function() error("store broken", 0) end
    fake.ctl.raise(MSG)
    assert.same({ MSG }, fake.ctl.prevErrors)
  end)

  it("calls the previous handler when the message cannot be printed", function()
    local ns, fake = dev.boot({ now = 5000 })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    local bad = setmetatable({}, { __tostring = function() error("no text", 0) end })
    fake.ctl.raise(bad)
    assert.equals(1, #fake.ctl.prevErrors)
    assert.equals(bad, fake.ctl.prevErrors[1])
    assert.equals("<unprintable>", ns.Store.db.errors[1].msg)
  end)

  it("API.lua chains onto the game's handler even for an unprintable message", function()
    local current
    local prevCalls, levels = {}, {}
    local globals = {
      geterrorhandler = function() return current end,
      seterrorhandler = function(fn) current = fn end,
      debugstack = function(level) levels[#levels + 1] = level; return "game stack" end,
      issecretvalue = function() return false end,
    }
    current = function(msg) prevCalls[#prevCalls + 1] = msg end
    local ns = require("helpers.addon").load({ files = { "API.lua" }, dir = dev.DIR, name = dev.NAME,
                                                sandbox = { globals = globals } })
    local seen = {}
    ns.API.InstallErrorHandler(function(msg, stack) seen[#seen + 1] = { msg, stack } end)
    local bad = setmetatable({}, { __tostring = function() error("no text", 0) end })
    current(bad)
    current("plain")
    assert.same({ bad, "plain" }, prevCalls)
    assert.same({ { "<unprintable>", "game stack" }, { "plain", "game stack" } }, seen)
    -- Closure, pcall and handler sit above the erroring frame.
    assert.same({ 4, 4 }, levels)
    ns.API.InstallErrorHandler(function() error("recorder broke", 0) end)
    current("again")
    assert.equals("again", prevCalls[3])
  end)

  it("notes whether Forevernomics was loaded first", function()
    local ns = dev.boot({ fnLoadedAtStart = true })
    assert.is_false(ns.firstLoaded)
    local ns2 = dev.boot()
    assert.is_true(ns2.firstLoaded)
  end)
end)
