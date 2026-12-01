local data = require("helpers.data")

for _, dir in ipairs({ "tests/fixtures/data", "Data" }) do
  describe("overrides in " .. dir, function()
    local Data = data.load(dir)
    local Overrides = Data.Overrides or {}

    it("every override has a value, a C/L/U confidence, a reason and string seen values", function()
      for path, entry in pairs(Overrides) do
        assert.is_not_nil(entry.value, path .. ": value")
        assert.truthy(entry.confidence == "C" or entry.confidence == "L" or entry.confidence == "U",
          path .. ": confidence")
        assert.is_string(entry.reason, path .. ": reason")
        assert.truthy(entry.reason:match("%S"), path .. ": reason is empty")
        assert.is_table(entry.seen, path .. ": seen")
        for source, text in pairs(entry.seen) do
          assert.is_string(source, path .. ": seen source")
          assert.is_string(text, path .. ": seen " .. tostring(source))
        end
      end
    end)

    it("override values match the generated tables", function()
      for path, entry in pairs(Overrides) do
        local found, value = data.resolve(Data, path)
        if found then assert.same(entry.value, value, path) end
      end
    end)
  end)
end
