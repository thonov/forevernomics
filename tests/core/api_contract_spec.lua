local addon = require("helpers.addon")
local FakeAPI = require("helpers.fake_api")

describe("Core/API.lua contract", function()
  it("Core/API.lua and FakeAPI expose the same functions", function()
    local ns = addon.load({ files = { "Core/API.lua" }, sandbox = { permissive = true } })
    local fake = FakeAPI.new()
    for name, v in pairs(ns.API) do
      if type(v) == "function" then
        assert.is_true(type(fake[name]) == "function", "FakeAPI is missing function: " .. name)
      end
    end
    for name, v in pairs(fake) do
      if name ~= "ctl" then
        assert.is_true(type(v) == "function", "FakeAPI key is not a function: " .. name)
        assert.is_true(type(ns.API[name]) == "function", "Core/API.lua is missing function: " .. name)
      end
    end
  end)

  it("Core/API.lua makes no game call at load", function()
    assert.has_no.errors(function()
      addon.load({ files = { "Core/Constants.lua", "Core/API.lua" } })
    end)
  end)

  it("FakeAPI instances share no state", function()
    local a = FakeAPI.new()
    a.StoreSaved({ x = 1 }, {})
    assert.is_nil(FakeAPI.new().ctl.state.saved.db)
    local b = FakeAPI.new({ addonFields = { forevernomics = {} } })
    assert.is_nil(b.GetAddOnField("forevernomics", "Version"))
  end)
end)
