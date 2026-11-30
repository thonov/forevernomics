local addon = require("helpers.addon")

local USAGE = "forevernomics: usage: /fn probe [ah | quest <questID> ... | item <itemID>]"

describe("Probe", function()
  local ns, fake, Probe, state

  local function boot(s)
    state = s or {}
    ns, fake = addon.boot(state)
    fake.ctl.fire("ADDON_LOADED", "forevernomics")
    local p = fake.ctl.printed
    for i = #p, 1, -1 do p[i] = nil end
    Probe = ns.Probe
  end

  local function run(args)
    ns.Slash.Handle(args)
    return fake.ctl.printed
  end

  before_each(function() boot() end)

  it("Line quotes only when needed", function()
    assert.equals('FN P05 realm="" region=1 name="Booty Bay" ok=true x=nil q="a\'b"',
      Probe.Line("P05", { { "realm", "" }, { "region", 1 }, { "name", "Booty Bay" }, { "ok", true },
        { "x", nil }, { "q", 'a"b' } }))
  end)

  it("anywhere run prints BEGIN, the 12 checks in order, then END", function()
    local p = run("probe")
    local expected = {
      'FN BEGIN t=1795996800 v=0.1.0 args=""',
      "FN P00 build=1.60.1.71139 iface=16001 tocIface=16001 project=18 camelot=18 forever=true secretAPI=true",
      "FN P02 264011=pending 262888=pending 262889=pending 262890=pending 248682=true",
      'FN P05 region=1 regionName=US realm="" norm="" realmID=0 hardcore=false selfFound=false warMode=false',
      "FN P06 dropEvent=AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED exists=true",
      "FN P09 11370=pending 11099=pending tip248697=pending",
      "FN P10 tip248549=pending tip275642=pending",
      "FN P12 favor.qty=120 favor.accountWide=true favor.transferable=false rep2586.accountWide=true "
        .. "rep2586.standing=3000 rep2587.accountWide=nil rep2587.standing=nil",
      'FN P13 faction=Alliance check="try writs 264136 264139 264156 264159 on the other faction"',
      'FN P14 copper=true durations="12 Hours / 24 Hours / 48 Hours"',
      "FN P15 db=nil dbItems=0 dbSavedAt=nil char=nil markerItems=nil markerSavedAt=nil charLost=false "
        .. "newerSchema=false repaired=none verdict=first-run",
      "FN P16 auctionator=false auctionatorTitle=nil auctionatorAuthor=nil auctionatorVersion=nil "
        .. "auctionatorAPIv1=false auctionatorLike=none tsm=false tsmVersion=nil",
      'FN P17 diplomat1225485=not-known check="compare reputation from the first crate turn-in with and '
        .. 'without Diplomat"',
      'FN END n=12 ah=closed hint="at an Auction House run /fn probe ah"',
    }
    assert.equals(#expected, #p)
    for i, line in ipairs(expected) do assert.equals(line, p[i]) end
  end)

  it("P15 reports a lost price database", function()
    boot({ saved = { char = { dbMarker = { savedAt = 1795910400, items = 512 } } } })
    local p = run("probe")
    assert.equals("FN P15 db=nil dbItems=0 dbSavedAt=nil char=table markerItems=512 markerSavedAt=1795910400 "
      .. "charLost=false newerSchema=false repaired=none verdict=LOST", p[11])
  end)

  it("P09 prints names and tooltips when cached", function()
    boot({ items = { [11370] = { name = "Dark Iron Ore" },
                     [248697] = { tooltip = { "Waylaid Crate: Artisan Ore", "Use: Open" } } } })
    local p = run("probe")
    assert.equals('FN P09 11370="Dark Iron Ore" 11099=pending tip248697="Waylaid Crate: Artisan Ore / Use: Open"',
      p[6])
  end)

  it("an empty tooltip prints pending, not an empty string", function()
    boot({ items = { [2840] = { name = "Copper Bar", tooltip = {} } } })
    local p = run("probe item 2840")
    assert.equals("tip=pending", p[2]:match("tip=.*$"))
  end)

  it("P16 finds an Auctionator fork in another folder", function()
    boot({ addonList = { { name = "Auctionator-Forever", title = "Auctionator (Forever fork)" } } })
    local p = run("probe")
    assert.equals("FN P16 auctionator=false auctionatorTitle=nil auctionatorAuthor=nil auctionatorVersion=nil "
      .. "auctionatorAPIv1=false auctionatorLike=Auctionator-Forever tsm=false tsmVersion=nil", p[12])
  end)

  it("P14 survives a missing duration label", function()
    boot({ durations = { "12 Hours", nil, "48 Hours" } })
    local p = run("probe")
    assert.equals('FN P14 copper=true durations="12 Hours / nil / 48 Hours"', p[10])
  end)

  it("a throwing check yields an error line and the run continues", function()
    fake.GetBuildInfo = function() error("boom", 0) end
    local p = run("probe")
    assert.equals("FN P00 error=boom", p[2])
    assert.equals('FN END n=12 ah=closed hint="at an Auction House run /fn probe ah"', p[#p])
  end)

  it("a value that fails to format yields an error line and the run continues", function()
    local bad = setmetatable({}, { __tostring = function() error("bad value", 0) end })
    fake.GetBuildInfo = function() return { interface = bad } end
    local p = run("probe")
    assert.equals('FN P00 error="bad value"', p[2])
    assert.equals('FN END n=12 ah=closed hint="at an Auction House run /fn probe ah"', p[#p])
  end)

  it("EmitCheck is shared by the anywhere and AH probes", function()
    local r = { lines = {} }
    Probe.EmitCheck(r, "PX", function() return { { "a", 1 } } end)
    Probe.EmitCheck(r, "PY", function() error("boom", 0) end)
    assert.same({ "FN PX a=1", "FN PY error=boom" }, r.lines)
  end)

  it("END shows ah=open at the Auction House", function()
    fake.ctl.fire("AUCTION_HOUSE_SHOW")
    local p = run("probe")
    assert.equals("FN END n=12 ah=open", p[#p])
  end)

  it("the run is saved to the probe log", function()
    run("probe")
    local log = fake.ctl.state.saved.char.probeLog
    assert.equals("", log[1].args)
    assert.equals(14, #log[1].lines)
  end)

  it("a corrupt probe log does not break the run", function()
    boot({ saved = { char = { probeLog = "x" } } })
    run("probe")
    assert.equals(1, #fake.ctl.state.saved.char.probeLog)
  end)

  it("the probe log keeps the last 20 runs", function()
    for _ = 1, 21 do run("probe") end
    assert.equals(20, #fake.ctl.state.saved.char.probeLog)
  end)

  it("quest probe", function()
    boot({ questsDone = { [94237] = true } })
    local p = run("probe quest 94237 94004")
    assert.equals("FN P08 dailyReset=3600 q94237=done q94004=not-done", p[2])
  end)

  it("item probe", function()
    local p = run("probe item 2840")
    assert.equals('FN PI item=2840 name="Copper Bar" quality=1 bind=0 stack=200 sell=10 isCommodity=true '
      .. 'tip="Copper Bar / Max Stack: 200"', p[2])
    p = run("probe item 99999")
    assert.equals("FN PI item=99999 name=pending quality=nil bind=nil stack=nil sell=nil isCommodity=pending "
      .. "tip=pending", p[4])
  end)

  it("probe item with a bad id prints usage", function()
    for _, args in ipairs({ "probe item abc", "probe quest", "probe bogus" }) do
      local p = fake.ctl.printed
      for i = #p, 1, -1 do p[i] = nil end
      run(args)
      assert.equals(1, #p)
      assert.equals(USAGE, p[1])
    end
    assert.is_nil(fake.ctl.state.saved.char.probeLog[1])
  end)

  it("help lists probe", function()
    local p = run("help")
    local found = false
    for _, line in ipairs(p) do
      if line == "  /fn probe [ah | quest <questID> ... | item <itemID>] - print game facts for the developer checklist" then
        found = true
      end
    end
    assert.is_true(found)
  end)
end)
