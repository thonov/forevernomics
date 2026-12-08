local dev = require("helpers.dev_addon")

local QUESTIONS = {
  { subject = "264136", label = "Writ 264136", choices = { { key = "can", label = "Can accept" },
                                                           { key = "cannot", label = "Cannot accept" } } },
}
local READS = { { kind = "currency", id = 3402 }, { kind = "faction", id = 2587 } }

local CHECKLIST = {
  milestone = "m1", dataBuild = "1.60.1.fixture", watch = {},
  rows = {
    { id = "2", label = "Version", text = "Press Run", action = "slash", status = "pass", note = "ok", args = "version" },
    { id = "9a-d", label = "Names", text = "Press Read", action = "read", status = "open", note = "", reads = READS },
    { id = "6", label = "Faction writs", text = "Click", action = "answer", status = "needs you", note = "n",
      questions = QUESTIONS },
    { id = "7", label = "Recipes", text = "Open", action = "passive", status = "open", note = "" },
  },
}

local function boot(state)
  local ns, fake = dev.boot(state)
  fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
  return ns, fake
end

describe("panel model", function()
  it("builds buttons from row actions", function()
    local ns = dev.boot()
    local model = ns.Panel.Model(CHECKLIST, { {}, {} })
    assert.equals(2, model.errors)
    assert.is_string(model.title)
    assert.equals(4, #model.rows)
    local r = model.rows[1]
    assert.same({ id = "2", label = "Version", text = "Press Run", status = "pass", note = "ok",
                  statusTag = "|cff20ff20[pass]|r", collapsed = true,
                  toggle = { label = "+", kind = "toggle", row = "2", status = "pass", open = true },
                  buttons = { { label = "Run", kind = "slash", args = "version" } } }, r)
    assert.same({ { label = "Read", kind = "read", reads = READS } }, model.rows[2].buttons)
    assert.same({
      { label = "Writ 264136: Can accept", kind = "answer", row = "6", subject = "264136", choice = "can",
        question = "Writ 264136", choiceLabel = "Can accept" },
      { label = "Writ 264136: Cannot accept", kind = "answer", row = "6", subject = "264136", choice = "cannot",
        question = "Writ 264136", choiceLabel = "Cannot accept" },
    }, model.rows[3].buttons)
    assert.same({}, model.rows[4].buttons)
    assert.equals("recorded automatically", model.rows[4].note)
    assert.is_true(model.rows[4].auto)
  end)

  it("shows item markers as the game's item links, with the ID only when two share a name", function()
    local ns = dev.boot()
    local links = {
      [11370] = { "|cffffffff|Hitem:11370::|h[Dark Iron Ore]|h|r", "Dark Iron Ore" },
      [11099] = { "|cffffffff|Hitem:11099::|h[Dark Iron Ore]|h|r", "Dark Iron Ore" },
      [248697] = { "|cff1eff00|Hitem:248697::|h[Waylaid Crate]|h|r", "Waylaid Crate" },
    }
    local function linkOf(kind, id)
      assert.equals("item", kind)
      return links[id][1], links[id][2]
    end
    local checklist = { milestone = "m1", dataBuild = "b", rows = {
      { id = "4", label = "Ore fill", text = "Hold {item:11370} and {item:11099}", action = "answer",
        status = "open", note = "crate {item:248697}",
        questions = { { subject = "248697", label = "{item:248697}",
                        choices = { { key = "only-11370", label = "Only {item:11370} fills it" } } } } },
    } }
    local row = ns.Panel.Model(checklist, {}, linkOf).rows[1]
    local ore1 = links[11370][1] .. " |cff808080(11370)|r"
    local ore2 = links[11099][1] .. " |cff808080(11099)|r"
    assert.equals("Hold " .. ore1 .. " and " .. ore2, row.text)
    assert.equals("crate " .. links[248697][1], row.note)
    -- a button shows the plain name: a link there could not be clicked
    assert.same({ label = "[Waylaid Crate]: Only [Dark Iron Ore] |cff808080(11370)|r fills it", kind = "answer",
                  row = "4", subject = "248697", choice = "only-11370", question = links[248697][1],
                  choiceLabel = "Only [Dark Iron Ore] |cff808080(11370)|r fills it" }, row.buttons[1])
  end)

  it("shows currencies as links and factions by name", function()
    local ns = dev.boot()
    local checklist = { rows = { { id = "9a-d", label = "Names", action = "read", status = "pass",
                                   text = "Press Read", note = "{currency:3402} is Favor, {faction:2587} is Horde" } } }
    local function linkOf(kind, id)
      if kind == "currency" then return "|Hcurrency:" .. id .. "|h[Favor]|h", "Favor" end
      return nil, "Durotar Supply and Logistics"
    end
    assert.equals("|Hcurrency:3402|h[Favor]|h is Favor, Durotar Supply and Logistics is Horde",
                  ns.Panel.Model(checklist, {}, linkOf).rows[1].note)
    assert.equals("currency 3402 is Favor, faction 2587 is Horde", ns.Panel.Model(checklist, {}).rows[1].note)
  end)

  it("colours the status tag", function()
    local ns = dev.boot()
    assert.equals("|cff20ff20[pass]|r", ns.Panel.StatusTag("pass"))
    assert.equals("|cffffd100[open]|r", ns.Panel.StatusTag("open"))
    assert.equals("|cffff2020[needs you]|r", ns.Panel.StatusTag("needs you"))
    assert.equals("|cffff8000[differs]|r", ns.Panel.StatusTag("differs"))
    assert.equals("[odd]", ns.Panel.StatusTag("odd"))
    assert.equals("", ns.Panel.StatusTag(nil))
  end)

  it("collapses passed rows; the player's choice holds while the status stays", function()
    local ns = dev.boot()
    local function rows(shown)
      local out = {}
      for _, r in ipairs(ns.Panel.Model(CHECKLIST, {}, nil, shown).rows) do out[#out + 1] = r.collapsed end
      return out
    end
    assert.same({ true, false, false, false }, rows())
    assert.same({ false, false, true, false },
                rows({ ["2"] = { status = "pass", open = true }, ["6"] = { status = "needs you", open = false } }))
    -- a choice made under another status no longer holds: the row follows its status again
    assert.same({ true, false, false, false }, rows({ ["2"] = { status = "open", open = true } }))
  end)

  it("links an item the game has not loaded yet, under its ID", function()
    local ns = dev.boot()
    local checklist = { rows = { { id = "8", label = "Vial", text = "sells {item:3372}", action = "answer",
                                   questions = { { subject = "3372", label = "{item:3372}",
                                                   choices = { { key = "a", label = "{item:3372} sold" } } } } } } }
    local LOADING = "|cffffffff|Hitem:3372|h[item 3372]|h|r"
    local row = ns.Panel.Model(checklist, {}, function() return nil end).rows[1]
    assert.equals("sells " .. LOADING, row.text)
    assert.equals("sells " .. LOADING, ns.Panel.Model(checklist, {}).rows[1].text)
    -- buttons cannot be clicked as links: they keep the plain text
    assert.equals("item 3372: item 3372 sold", row.buttons[1].label)
    assert.equals(LOADING, row.buttons[1].question)
    -- currencies and factions without a name stay plain text
    local other = { rows = { { id = "9", label = "N", text = "{currency:3402} {faction:2586}", action = "passive" } } }
    assert.equals("currency 3402 faction 2586", ns.Panel.Model(other, {}).rows[1].text)
  end)

  it("has footer buttons that open the copy box, with the error count", function()
    local ns = dev.boot()
    assert.same({
      { label = "2 errors", kind = "copy", which = "errors" },
      { label = "Last output", kind = "copy", which = "last" },
      { label = "Session", kind = "copy", which = "session" },
    }, ns.Panel.Model(CHECKLIST, { {}, {} }).footer)
    assert.equals("0 errors", ns.Panel.Model(nil, {}).footer[1].label)
  end)

  it("builds the panel from a generated Checklist.lua", function()
    local ns, fake = dev.boot({ checklistFile = "tests/fixtures/dev/Checklist.lua" })
    fake.ctl.fire("ADDON_LOADED", "!ForevernomicsDev")
    local rows = ns.Panel.Model(ns.Checklist, {}).rows
    assert.equals(4, #rows)
    assert.same({ { label = "Run", kind = "slash", args = "version" } }, rows[1].buttons)
    assert.same({ { label = "Read", kind = "read", reads = ns.Checklist.rows[2].reads } }, rows[2].buttons)
    assert.same({ { id = 3402, kind = "currency" }, { id = 2587, kind = "faction" } }, rows[2].buttons[1].reads)
    local labels = {}
    for _, b in ipairs(rows[3].buttons) do
      labels[#labels + 1] = table.concat({ b.label, b.subject, b.choice, b.question, b.choiceLabel }, "|")
    end
    assert.same({ "Writ 264136: Can accept|264136|can|Writ 264136|Can accept",
                  "Writ 264136: Cannot accept|264136|cannot|Writ 264136|Cannot accept",
                  "Writ 264139: Can accept|264139|can|Writ 264139|Can accept",
                  "Writ 264139: Cannot accept|264139|cannot|Writ 264139|Cannot accept" }, labels)
    assert.same({}, rows[4].buttons)
    assert.equals("recorded automatically; compared 0, other recipes 0", rows[4].note)
    assert.equals("needs you", rows[3].status)
  end)

  it("shows a hint when Checklist.lua is missing", function()
    local ns = dev.boot()
    local model = ns.Panel.Model(nil, {})
    assert.equals(1, #model.rows)
    assert.equals("run tools\\devwatch.ps1 once to create Checklist.lua", model.rows[1].text)
    assert.same({}, model.rows[1].buttons)
    assert.equals(0, model.errors)
  end)
end)

describe("copy text", function()
  it("copy text lists this session's errors with stacks", function()
    local ns, fake = boot({ now = 5000, stack = "a.lua:1: in f\nb.lua:2: in g", fnVersion = "0.2.0" })
    fake.ctl.raise("boom")
    fake.ctl.raise("boom")
    assert.equals("[1] boom (x2, Forevernomics 0.2.0, helper 0.1.0)\na.lua:1: in f\nb.lua:2: in g",
                  ns.Panel.CopyText("errors", ns.Store))
  end)

  it("leaves out errors of earlier sessions", function()
    local old = { schema = 1, records = {}, errors = {
      { id = "10-e1", session = 10, t = 10, msg = "old", stack = "", count = 1 },
    } }
    local ns = boot({ now = 5000, db = old })
    assert.equals("no errors this session", ns.Panel.CopyText("errors", ns.Store))
  end)

  it("prefers the Actions' last output and falls back to the store", function()
    local ns = boot()
    ns.Store.Add("slash", { args = "stored", ok = true, lines = {} })
    assert.equals("/fn kept -> ok\nx", ns.Panel.CopyText("last", ns.Store, { args = "kept", ok = true, lines = { "x" } }))
    assert.equals("/fn stored -> ok", ns.Panel.CopyText("last", ns.Store))
  end)

  it("gives the last /fn output", function()
    local ns, fake
    ns, fake = boot({ fnSlash = function() fake.ctl.chat("line 1"); fake.ctl.chat("line 2") end })
    assert.equals("no /fn output this session", ns.Panel.CopyText("last", ns.Store))
    ns.Actions.RunSlash("probe")
    assert.equals("/fn probe -> ok\nline 1\nline 2", ns.Panel.CopyText("last", ns.Store, ns.Actions.last))
    fake.ctl.state.fnSlash = nil
    ns.Actions.RunSlash("version")
    assert.equals("/fn version -> error: Forevernomics is not loaded",
                  ns.Panel.CopyText("last", ns.Store, ns.Actions.last))
  end)
end)

describe("/fnd", function()
  local function slash(fake, msg) fake.ctl.slash.FNDEV.handler(msg) end

  it("/fnd copy opens the copy box with the session summary", function()
    local ns, fake = boot({ now = 5000 })
    fake.ctl.fire("PLAYER_LOGIN")
    ns.Actions.Answer("6", "264136", "can")
    slash(fake, "copy")
    assert.same({ table.concat({
      "session 5000 (since the last /reload): 2 records, 0 errors",
      'session {errorCapture=true,firstLoaded=true,fnLoaded=false,fnVersion="0.1.0",helper="0.1.0"}',
      'answer {choice="can",row="6",subject="264136"}',
    }, "\n") }, fake.ctl.panel.copies)
  end)

  it("writes integer keys and nested lists compactly", function()
    local ns = boot({ now = 5000 })
    ns.Store.Add("read", { currencies = { [3402] = "Merchant's \"Favor\"" } })
    ns.Store.Add("slash", { args = "x", ok = true, lines = { "a\nb", "c" } })
    assert.equals(table.concat({
      "session 5000 (since the last /reload): 2 records, 0 errors",
      'read {currencies={[3402]="Merchant\'s \\"Favor\\""}}',
      'slash {args="x",lines={"a\\nb","c"},ok=true}',
    }, "\n"), ns.Panel.CopyText("session", ns.Store))
  end)

  it("toggles the panel with the checklist model", function()
    local _, fake = boot({ checklist = CHECKLIST })
    slash(fake, "")
    assert.equals(1, fake.ctl.panel.toggles)
    assert.equals(4, #fake.ctl.panel.model.rows)
    slash(fake, "  ")
    assert.equals(2, fake.ctl.panel.toggles)
  end)

  it("opens and closes a row with its toggle button", function()
    local _, fake = boot({ checklist = CHECKLIST })
    slash(fake, "")
    assert.is_true(fake.ctl.panel.model.rows[1].collapsed)
    fake.ctl.panel.handlers.onClick(fake.ctl.panel.model.rows[1].toggle)
    assert.is_false(fake.ctl.panel.model.rows[1].collapsed)
    assert.equals("-", fake.ctl.panel.model.rows[1].toggle.label)
    fake.ctl.panel.handlers.onClick(fake.ctl.panel.model.rows[1].toggle)
    assert.is_true(fake.ctl.panel.model.rows[1].collapsed)
  end)

  it("draws the panel again once a waited item has loaded", function()
    local list = { rows = { { id = "8", label = "Vial", text = "sells {item:3372}", action = "passive" } } }
    local _, fake = boot({ checklist = list })
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 3372, true)   -- no panel yet: nothing to draw
    slash(fake, "")
    assert.equals("sells |cffffffff|Hitem:3372|h[item 3372]|h|r", fake.ctl.panel.model.rows[1].text)
    assert.same({ 3372 }, fake.ctl.itemRequests)
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 999, true)    -- an item the panel does not show
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 3372, false)  -- a failed load draws nothing itself
    fake.ctl.advance(1)
    assert.equals(1, fake.ctl.panel.renders)
    fake.ctl.state.itemInfo[3372] = { name = "Leaded Vial", link = "|Hitem:3372|h[Leaded Vial]|h" }
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 3372, true)
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 3372, true)   -- queued once
    fake.ctl.advance(0.5)
    assert.equals(2, fake.ctl.panel.renders)
    assert.equals("sells |Hitem:3372|h[Leaded Vial]|h", fake.ctl.panel.model.rows[1].text)
    fake.ctl.advance(1)                                    -- the retry queued by the first draw
    assert.equals(3, fake.ctl.panel.renders)
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 3372, true)   -- shown now: nothing waits, nothing retries
    fake.ctl.advance(10)
    assert.equals(3, fake.ctl.panel.renders)
  end)

  it("asks again for an item that did not load, a few times only", function()
    local list = { rows = { { id = "9a-b", label = "Receipt", text = "buy {item:262902}", action = "passive" } } }
    local _, fake = boot({ checklist = list })
    slash(fake, "")
    fake.ctl.fire("GET_ITEM_INFO_RECEIVED", 262902, false)   -- no event at all would look the same
    fake.ctl.advance(60)
    assert.equals(4, fake.ctl.panel.renders)                 -- the first draw and three retries
    assert.same({ 262902, 262902, 262902, 262902 }, fake.ctl.itemRequests)
    fake.ctl.state.itemInfo[262902] = { name = "Forged Delivery Receipt",
                                        link = "|Hitem:262902|h[Forged Delivery Receipt]|h" }
    slash(fake, "")                                          -- opening the panel again still shows it
    assert.equals("buy |Hitem:262902|h[Forged Delivery Receipt]|h", fake.ctl.panel.model.rows[1].text)
  end)

  it("opens the copy box with errors or the last output", function()
    local ns, fake = boot({ now = 5000 })
    slash(fake, "errors")
    slash(fake, "last")
    assert.same({ "no errors this session", "no /fn output this session" }, fake.ctl.panel.copies)
    assert.is_nil(ns.Actions.last)
  end)

  it("opens the copy box from the panel's footer buttons", function()
    local ns, fake = boot({ now = 5000, checklist = CHECKLIST, stack = "s" })
    slash(fake, "")
    fake.ctl.raise("boom")
    slash(fake, "")
    assert.equals("1 errors", fake.ctl.panel.model.footer[1].label)
    fake.ctl.clickFooter(1)
    fake.ctl.clickFooter(3)
    assert.same({ "[1] boom (x1, Forevernomics 0.1.0, helper 0.1.0)\ns",
                  ns.Panel.CopyText("session", ns.Store) }, fake.ctl.panel.copies)
  end)

  it("creates the panel once, also when that failed", function()
    local ns, fake = boot()
    local calls = 0
    ns.API.CreatePanel = function() calls = calls + 1 end
    slash(fake, "")
    slash(fake, "copy")
    assert.equals(1, calls)
    assert.same({ "Forevernomics Dev: the panel could not be created",
                  "Forevernomics Dev: the panel could not be created" }, fake.ctl.printed)
  end)

  it("prints the usage for anything else", function()
    local _, fake = boot()
    slash(fake, "help")
    assert.same({ "Forevernomics Dev: /fnd [copy | errors | last]" }, fake.ctl.printed)
    assert.is_nil(fake.ctl.panel)
  end)

  it("runs a row's action from its button and renders again", function()
    local ns, fake
    ns, fake = boot({ checklist = CHECKLIST, fnSlash = function() fake.ctl.chat("v") end,
                      currencies = { [3402] = { name = "Favor", quantity = 1 } } })
    slash(fake, "")
    fake.ctl.click(1, 1)
    fake.ctl.click(2, 1)
    fake.ctl.click(3, 2)
    local kinds = {}
    for _, r in ipairs(ns.Store.db.records) do kinds[#kinds + 1] = r.kind end
    assert.same({ "slash", "read", "answer" }, kinds)
    assert.same({ row = "6", subject = "264136", choice = "cannot" }, ns.Store.db.records[3].data)
    assert.equals(4, fake.ctl.panel.renders)
  end)

  it("records a button error with its stack instead of throwing", function()
    local ns, fake = boot({ checklist = CHECKLIST, stack = "click stack" })
    slash(fake, "")
    ns.Actions.Answer = function() error("answer broke", 0) end
    fake.ctl.click(3, 1)
    assert.equals("answer broke", ns.Store.db.errors[1].msg)
    assert.equals("click stack", ns.Store.db.errors[1].stack)
    assert.same({ "answer broke" }, fake.ctl.prevErrors)
  end)
end)
