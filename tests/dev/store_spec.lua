local dev = require("helpers.dev_addon")

local IDENTITY = { char = "Thon", realm = "Realm", faction = "Horde", build = "1.60.1.71309" }

describe("Store", function()
  it("wraps records in the contract envelope", function()
    local ns, fake = dev.boot({ now = 5000, identity = { char = "Thon", realm = "Realm", faction = "Horde", build = "1.60.1.71309" } })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    local r = ns.Store.Add("answer", { row = "4" })
    assert.same({ id = "5000-1", session = 5000, kind = "answer", t = 5000, char = "Thon", realm = "Realm",
                  faction = "Horde", build = "1.60.1.71309", data = { row = "4" } }, r)
  end)

  it("numbers records per session and stamps the current time", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    ns.Store.Add("answer", { row = "1" })
    fake.ctl.advance(7)
    local r = ns.Store.Add("answer", { row = "2" })
    assert.equals("5000-2", r.id)
    assert.equals(5000, r.session)
    assert.equals(5007, r.t)
    assert.equals(5000, ns.Store.Session())
  end)

  it("gives two loads in the same second different sessions", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    ns.Store.Add("answer", { row = "1" })
    ns.Store.AddError("boom", "")
    local db = ns.Store.Attach(ns.Store.db)
    assert.equals(5001, ns.Store.Session())
    local r = ns.Store.Add("answer", { row = "2" })
    assert.equals("5001-1", r.id)
    assert.equals(3, #db.records + #db.errors)
  end)

  it("uses session 0 when the server time is unknown", function()
    local ns, fake = dev.boot({ identity = IDENTITY })
    fake.Now = function() return nil end
    ns.Store.Attach(nil)
    assert.equals(0, ns.Store.Session())
  end)

  it("caps errors queued before ADDON_LOADED at 200", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    for i = 1, 201 do ns.Store.AddError("early " .. i, "") end
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    assert.equals(200, #ns.Store.db.errors)
    assert.equals("early 2", ns.Store.db.errors[1].msg)
  end)

  it("caps records at 2000, dropping the oldest", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    for i = 1, 2001 do ns.Store.Add("answer", { row = tostring(i) }) end
    local records = ns.Store.db.records
    assert.equals(2000, #records)
    assert.equals("5000-2", records[1].id)
    assert.equals("5000-2001", records[2000].id)
  end)

  it("counts a repeated error instead of adding it", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    ns.Store.AddError("boom", "stack A")
    ns.Store.AddError("boom", "stack A")
    ns.Store.AddError("boom", "stack B")
    local errors = ns.Store.db.errors
    assert.equals(2, #errors)
    assert.equals(2, errors[1].count)
    assert.equals("5000-e1", errors[1].id)
    assert.equals(1, errors[2].count)
    assert.equals("5000-e2", errors[2].id)
  end)

  it("caps errors at 200, dropping the oldest", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    for i = 1, 201 do ns.Store.AddError("boom " .. i, "") end
    assert.equals(200, #ns.Store.db.errors)
    assert.equals("5000-e2", ns.Store.db.errors[1].id)
  end)

  it("keeps errors raised before ADDON_LOADED", function()
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY })
    fake.ctl.raise("early boom")
    fake.ctl.raise("early boom")
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    local errors = ns.Store.db.errors
    assert.equals(1, #errors)
    assert.equals("early boom", errors[1].msg)
    assert.equals("5000-e1", errors[1].id)
    assert.equals(5000, errors[1].session)
    assert.equals(2, errors[1].count)
    assert.equals("1.60.1.71309", errors[1].build)
  end)

  it("starts a new db for another schema", function()
    local old = { schema = 0, records = { { id = "1-1" } }, errors = {} }
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY, db = old })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    assert.same({ schema = 1, records = {}, errors = {} }, ns.Store.db)
    assert.equals(ns.Store.db, fake.ctl.state.db)
  end)

  it("keeps earlier sessions of the same schema and returns only this session's entries", function()
    local earlier = { id = "4000-1", session = 4000, kind = "answer", t = 4000, data = {} }
    local db = { schema = 1, records = { earlier }, errors = {} }
    local ns, fake = dev.boot({ now = 5000, identity = IDENTITY, db = db })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    assert.equals(db, ns.Store.db)
    local r = ns.Store.Add("answer", { row = "1" })
    ns.Store.AddError("boom", "")
    assert.equals(2, #db.records)
    local records, errors = ns.Store.Since(ns.Store.Session())
    assert.same({ r }, records)
    assert.equals(1, #errors)
    local all = ns.Store.Since(4000)
    assert.equals(2, #all)
  end)
end)
