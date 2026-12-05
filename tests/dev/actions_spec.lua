local dev = require("helpers.dev_addon")

local function last(ns, kind)
  local found
  for _, r in ipairs(ns.Store.db.records) do
    if r.kind == kind then found = r end
  end
  return found
end

local function boot(state)
  local ns, fake = dev.boot(state)
  fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
  return ns, fake
end

describe("actions", function()
  it("captures what /fn prints while it runs", function()
    local ns, fake
    ns, fake = dev.boot({ fnSlash = function() fake.ctl.chat("Forevernomics 0.1.0 | data tables x") end })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    local lines = ns.Actions.RunSlash("version")
    assert.same({ "Forevernomics 0.1.0 | data tables x" }, lines)
    assert.same({ args = "version", ok = true, lines = lines }, last(ns, "slash").data)
  end)

  it("passes the arguments and keeps only the lines printed while /fn runs", function()
    local ns, fake, got
    ns, fake = boot({ fnSlash = function(args)
      got = args
      fake.ctl.chat("one"); fake.ctl.chat("two")
    end })
    fake.ctl.chat("before")
    ns.Actions.RunSlash("probe ah")
    fake.ctl.chat("after")
    assert.equals("probe ah", got)
    assert.same({ "one", "two" }, last(ns, "slash").data.lines)
    assert.same({ args = "probe ah", ok = true, lines = { "one", "two" } }, ns.Actions.last)
  end)

  it("keeps the last output for a run with keepLast", function()
    local ns, fake
    ns, fake = boot({ fnSlash = function(args) fake.ctl.chat("ran " .. args) end })
    ns.Actions.RunSlash("version")
    ns.Actions.RunSlash("probe ah", { keepLast = true })
    assert.same({ args = "version", ok = true, lines = { "ran version" } }, ns.Actions.last)
    assert.same({ "ran probe ah" }, last(ns, "slash").data.lines)
  end)

  it("installs the chat hook on its first run only", function()
    local ns, fake = boot({ fnSlash = function() end })
    assert.equals(0, fake.ctl.chatHooks)
    ns.Actions.RunSlash("version")
    ns.Actions.RunSlash("version")
    assert.equals(1, fake.ctl.chatHooks)
  end)

  it("un-escapes the pipes Forevernomics escapes when it prints", function()
    local ns, fake
    ns, fake = boot({ fnSlash = function() fake.ctl.chat("a || b ||cffff0000") end })
    assert.same({ "a | b |cffff0000" }, ns.Actions.RunSlash("version"))
  end)

  it("records a failure when Forevernomics is not loaded", function()
    local ns = boot()
    local lines = ns.Actions.RunSlash("version")
    assert.same({}, lines)
    assert.same({ args = "version", ok = false, err = "Forevernomics is not loaded", lines = {} },
                last(ns, "slash").data)
  end)

  it("records the error and the lines printed before /fn failed", function()
    local ns, fake
    ns, fake = boot({ stack = "fn stack", fnSlash = function()
      fake.ctl.chat("partial")
      error("Interface/AddOns/Forevernomics/Core/Slash.lua:9: slash broke", 0)
    end })
    ns.Actions.RunSlash("probe")
    local msg = "Interface/AddOns/Forevernomics/Core/Slash.lua:9: slash broke"
    assert.same({ args = "probe", ok = false, err = msg, lines = { "partial" } }, last(ns, "slash").data)
    local errors = ns.Store.db.errors
    assert.equals(1, #errors)
    assert.equals(msg, errors[1].msg)
    assert.equals("fn stack", errors[1].stack)
    assert.equals(1, errors[1].count)
    assert.same({ msg }, fake.ctl.prevErrors)
    assert.is_false(ns.forwardingError)
  end)

  it("stores no error when Forevernomics is only missing", function()
    local ns, fake = boot()
    ns.Actions.RunSlash("version")
    assert.same({}, ns.Store.db.errors)
    assert.same({}, fake.ctl.prevErrors)
  end)

  it("records an answer", function()
    local ns, fake = boot()
    ns.Actions.Answer("6", "264136", "can")
    assert.same({ row = "6", subject = "264136", choice = "can" }, last(ns, "answer").data)
    assert.same({ "Forevernomics Dev: row 6 264136: can saved" }, fake.ctl.printed)
  end)

  it("reads names and leaves out missing ones", function()
    local ns = boot({
      currencies = { [3402] = { name = "Merchant's Favor", quantity = 1 } },
      factions = { [2587] = { name = "Durotar Supply and Logistics", reaction = 5, standing = 0 } },
    })
    ns.Actions.Read({ { kind = "currency", id = 3402 }, { kind = "faction", id = 2586 },
                      { kind = "faction", id = 2587 } })
    assert.same({ currencies = { [3402] = "Merchant's Favor" }, factions = { [2587] = "Durotar Supply and Logistics" } },
                last(ns, "read").data)
  end)

  it("leaves out an empty name map", function()
    local ns = boot()
    ns.Actions.Read({ { kind = "faction", id = 2586 } })
    assert.same({}, last(ns, "read").data)
  end)
end)
