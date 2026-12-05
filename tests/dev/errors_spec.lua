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

  it("knows whether its handler is still the game's", function()
    local ns, fake = dev.boot({ now = 5000 })
    assert.is_true(ns.API.ErrorCaptureActive())
    fake.ctl.replaceHandler(function() end) -- a later addon sets its own handler
    assert.is_false(ns.API.ErrorCaptureActive())
  end)

  it("records errorCapture in the session and a helper error when it is not active", function()
    local ns, fake = dev.boot({ now = 5000, blockErrorHandler = true }) -- BugGrabber's no-op seterrorhandler
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.fire("PLAYER_LOGIN")
    local r = ns.Store.db.records[1]
    assert.equals("session", r.kind)
    assert.is_false(r.data.errorCapture)
    local errors = ns.Store.db.errors
    assert.equals(1, #errors)
    assert.equals("error capture is not active (another addon such as BugGrabber owns the error handler)",
                  errors[1].msg)
    local ns2, fake2 = dev.boot({ now = 5000 })
    fake2.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake2.ctl.fire("PLAYER_LOGIN")
    assert.is_true(ns2.Store.db.records[1].data.errorCapture)
    assert.equals(0, #ns2.Store.db.errors)
  end)

  it("checks again at login: an addon loaded later may own the handler", function()
    local ns, fake = dev.boot({ now = 5000 })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.replaceHandler(function() end)
    fake.ctl.fire("PLAYER_LOGIN")
    assert.is_false(ns.Store.db.records[1].data.errorCapture)
    assert.equals(1, #ns.Store.db.errors)
  end)

  it("records BugGrabber's errors while its own handler is not active", function()
    local ns, fake = dev.boot({ now = 5000, blockErrorHandler = true, bugGrabber = true })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.bugGrabbed({ message = MSG, stack = "bg stack" })
    fake.ctl.bugGrabbed("not an error object")
    local e = ns.Store.db.errors[1]
    assert.equals(1, #ns.Store.db.errors)
    assert.equals(MSG, e.msg)
    assert.equals("bg stack", e.stack)
  end)

  it("ignores BugGrabber's copy of an error its own handler recorded", function()
    local ns, fake = dev.boot({ now = 5000, bugGrabber = true })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.raise(MSG)
    fake.ctl.bugGrabbed({ message = MSG, stack = "bg stack" })
    assert.equals(1, #ns.Store.db.errors)
    assert.equals(1, ns.Store.db.errors[1].count)
  end)

  it("skips BugGrabber's copy of an error this session already stored", function()
    local ns, fake = dev.boot({ now = 5000, blockErrorHandler = true, bugGrabber = true })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    ns.Init.On("TEST_EVENT", function() error("handler broke", 0) end)
    fake.ctl.fire("TEST_EVENT") -- the dispatcher stores it and forwards it to the game
    fake.ctl.bugGrabbed({ message = "handler broke", stack = "bg stack" }) -- BugGrabber's copy, later
    fake.ctl.bugGrabbed({ message = MSG, stack = "bg stack" })
    fake.ctl.bugGrabbed({ message = MSG, stack = "bg stack 2" })
    local errors = ns.Store.db.errors
    assert.equals(2, #errors)
    assert.equals("handler broke", errors[1].msg)
    assert.equals(1, errors[1].count)
    assert.equals(MSG, errors[2].msg)
    assert.equals(1, errors[2].count)
  end)

  it("hooks BugGrabber at login when it was not there at load", function()
    local ns, fake = dev.boot({ now = 5000, blockErrorHandler = true })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    fake.ctl.state.bugGrabber = true
    fake.ctl.fire("PLAYER_LOGIN")
    fake.ctl.bugGrabbed({ message = MSG, stack = "bg stack" })
    assert.equals(MSG, ns.Store.db.errors[2].msg)
  end)

  it("API.lua: capture state and the BugGrabber callback", function()
    local current = function() end
    local callbacks = {}
    local globals = {
      geterrorhandler = function() return current end,
      seterrorhandler = function(fn) current = fn end,
      debugstack = function() return "game stack" end,
      issecretvalue = function() return false end,
    }
    local env = require("helpers.sandbox").new({ globals = globals })
    local ns = require("helpers.addon").load({ files = { "API.lua" }, dir = dev.DIR, name = dev.NAME, env = env })
    assert.is_false(ns.API.ErrorCaptureActive())
    assert.is_false(ns.API.HookBugGrabber(function() end)) -- no BugGrabber
    ns.API.InstallErrorHandler(function() end)
    assert.is_true(ns.API.ErrorCaptureActive())
    current = function() end
    assert.is_false(ns.API.ErrorCaptureActive())

    env.BugGrabber = { RegisterCallback = function(owner, event, fn)
      callbacks[#callbacks + 1] = { owner = owner, event = event, fn = fn }
    end }
    local seen = {}
    assert.is_true(ns.API.HookBugGrabber(function(msg, stack) seen[#seen + 1] = { msg, stack } end))
    assert.equals(1, #callbacks)
    assert.equals("BugGrabber_BugGrabbed", callbacks[1].event)
    callbacks[1].fn("BugGrabber_BugGrabbed", { message = "boom", stack = "s" })
    callbacks[1].fn("BugGrabber_BugGrabbed", "not a table")
    callbacks[1].fn("BugGrabber_BugGrabbed", { message = "no stack" })
    assert.same({ { "boom", "s" }, { "no stack", "" } }, seen)
    env.BugGrabber = { RegisterCallback = function() error("broken", 0) end }
    assert.is_false(ns.API.HookBugGrabber(function() end))
  end)

  it("notes whether Forevernomics was loaded first", function()
    local ns = dev.boot({ fnLoadedAtStart = true })
    assert.is_false(ns.firstLoaded)
    local ns2 = dev.boot()
    assert.is_true(ns2.firstLoaded)
  end)
end)
