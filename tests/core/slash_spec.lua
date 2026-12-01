local addon = require("helpers.addon")

describe("Slash", function()
  local ns, fake, Slash
  before_each(function()
    ns, fake = addon.boot()
    fake.ctl.fire("ADDON_LOADED", "Forevernomics")
    Slash = ns.Slash
  end)
  local function printed() return fake.ctl.printed end

  it("empty /fn prints the window notice then help", function()
    Slash.Handle("")
    assert.equals("Forevernomics: the window is not available in this version.", printed()[1])
    assert.equals("Forevernomics 0.1.0 commands:", printed()[2])
  end)

  it("help is case-insensitive and ignores spaces", function()
    Slash.Handle("  HELP ")
    assert.equals("Forevernomics 0.1.0 commands:", printed()[1])
    assert.equals("  /fn help - this list", printed()[2])
  end)

  it("version", function()
    Slash.Handle("version")
    assert.equals("Forevernomics 0.1.0 | saved data schema 1 | data tables " .. ns.Data.clientBuild
      .. " | client 1.60.1.71139 (interface 16001)", printed()[1])
  end)

  it("version survives missing build info", function()
    fake.GetBuildInfo = function() return nil end
    Slash.Handle("version")
    assert.equals("Forevernomics 0.1.0 | saved data schema 1 | data tables " .. ns.Data.clientBuild
      .. " | client ? (interface ?)", printed()[1])
  end)

  it("version falls back to none without data tables", function()
    ns.Data.clientBuild = nil
    Slash.Handle("version")
    ns.Data = nil
    Slash.Handle("version")
    for i = 1, 2 do
      assert.equals("Forevernomics 0.1.0 | saved data schema 1 | data tables none"
        .. " | client 1.60.1.71139 (interface 16001)", printed()[i])
    end
  end)

  it("unknown command", function()
    Slash.Handle("bogus")
    assert.equals('Forevernomics: unknown command "bogus".', printed()[1])
  end)

  it("passes the rest of the line untouched", function()
    local got
    Slash.AddCommand("pin", function(rest) got = rest end, "  /fn pin <item link> - pin an item")
    Slash.Handle("PIN  |cff|Hitem:2840::|h[Copper Bar]|h|r ")
    assert.equals("|cff|Hitem:2840::|h[Copper Bar]|h|r", got)
    Slash.Handle("help")
    local found = false
    for _, line in ipairs(printed()) do
      if line == "  /fn pin <item link> - pin an item" then found = true end
    end
    assert.is_true(found)
  end)

  it("duplicate command errors", function()
    assert.has_error(function() Slash.AddCommand("help", function() end, "x") end,
      "duplicate slash command: help")
  end)
end)
