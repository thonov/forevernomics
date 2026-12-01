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
    assert.equals("1.60.1.70009", Data.clientBuild)
  end)

  it("no craft route without a recipe source", function()
    assert.is_false(Data.Meta.craftRoute)
    assert.is_nil(next(Data.Recipes))
  end)
end)
