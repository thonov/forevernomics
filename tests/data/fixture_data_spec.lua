local data = require("helpers.data")

describe("fixture data", function()
  local Data = data.load("tests/fixtures/data")

  it("crafted solid shot needs 200", function()
    assert.equals(200, Data.Tracked[8069].maxNeededQty)
    assert.equals(1, Data.Tracked[8069].level)
  end)

  it("earthroot keeps the bundle quantity", function()
    assert.equals(10, Data.Tracked[2449].maxNeededQty)
  end)

  it("expert favor carries its confidence", function()
    assert.equals(15, Data.Crates[248690].favor)
    assert.equals("L", Data.Crates[248690].conf.favor)
  end)

  it("writ names keep their apostrophes", function()
    assert.equals("Craftsman's Writ: Elixir of Ogre's Strength", Data.Writs[264011].name)
  end)

  it("fees and zones", function()
    assert.equals(0.15, Data.Fees.Neutral.cut)
    assert.equals("Tanaris", Data.AHZones[1446].zone)
    assert.equals("Gadgetzan", Data.AHZones[1446].subzone)
  end)

  it("faction writ from hand data", function()
    assert.equals("Alliance", Data.Writs[264089].faction)
    assert.is_nil(Data.Writs[264011].faction)
  end)

  it("meta sets the client build for /fn version", function()
    assert.equals(Data.Meta.clientBuild, Data.clientBuild)
    assert.equals("1.60.1.fixture", Data.clientBuild)
  end)

  it("craft route is on", function()
    assert.is_true(Data.Meta.craftRoute)
  end)

  it("bronze bar recipe yields 2", function()
    assert.equals(2, Data.Recipes[2841][1].yield)
  end)

  it("vendor price is per unit", function()
    assert.equals(40, Data.Vendor[3372].price)
  end)

  it("materials stop at level 5", function()
    for _, t in pairs(Data.Tracked) do
      assert.is_true(t.level <= 5)
    end
  end)
end)
