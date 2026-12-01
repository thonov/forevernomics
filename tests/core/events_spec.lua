local addon = require("helpers.addon")

describe("Events", function()
  local ns, fake, Events
  before_each(function()
    ns, fake = addon.boot()
    Events = ns.Events
    Events.Attach()
  end)

  it("registers on the first handler and unregisters after the last", function()
    local h1, h2 = function() end, function() end
    Events.On("BAG_UPDATE", h1)
    Events.On("BAG_UPDATE", h2)
    assert.is_true(fake.ctl.registered.BAG_UPDATE)
    Events.Off("BAG_UPDATE", h1)
    assert.is_true(fake.ctl.registered.BAG_UPDATE)
    Events.Off("BAG_UPDATE", h2)
    assert.is_nil(fake.ctl.registered.BAG_UPDATE)
  end)

  it("passes the event name and payload", function()
    local got
    Events.On("ADDON_LOADED", function(...) got = { n = select("#", ...), ... } end)
    fake.ctl.fire("ADDON_LOADED", "forevernomics", false)
    assert.same({ n = 3, "ADDON_LOADED", "forevernomics", false }, got)
  end)

  it("same handler twice is called once", function()
    local count = 0
    local h = function() count = count + 1 end
    Events.On("BAG_UPDATE", h)
    Events.On("BAG_UPDATE", h)
    fake.ctl.fire("BAG_UPDATE")
    assert.equals(1, count)
  end)

  it("runs handlers in subscription order", function()
    local order = {}
    Events.On("BAG_UPDATE", function() order[#order + 1] = 1 end)
    Events.On("BAG_UPDATE", function() order[#order + 1] = 2 end)
    fake.ctl.fire("BAG_UPDATE")
    assert.same({ 1, 2 }, order)
  end)

  it("Off during dispatch does not skip the next handler", function()
    local ran2 = false
    local h1
    h1 = function() Events.Off("BAG_UPDATE", h1) end
    Events.On("BAG_UPDATE", h1)
    Events.On("BAG_UPDATE", function() ran2 = true end)
    fake.ctl.fire("BAG_UPDATE")
    assert.is_true(ran2)
  end)

  it("an erroring handler is reported and later handlers still run", function()
    local ran2 = false
    Events.On("BAG_UPDATE", function() error("boom", 0) end)
    Events.On("BAG_UPDATE", function() ran2 = true end)
    fake.ctl.fire("BAG_UPDATE")
    assert.equals(1, #fake.ctl.errors)
    assert.is_true(ran2)
  end)
end)
