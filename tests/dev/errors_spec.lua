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

  it("notes whether Forevernomics was loaded first", function()
    local ns = dev.boot({ fnLoadedAtStart = true })
    assert.is_false(ns.firstLoaded)
    local ns2 = dev.boot()
    assert.is_true(ns2.firstLoaded)
  end)
end)
