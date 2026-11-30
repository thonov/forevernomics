local addon = require("helpers.addon")

local BEGIN = "FN BEGIN t=1795996800 v=0.1.0 args=ah"
local P04 = 'FN P04 map=1453 mapName="Stormwind City" zone="Stormwind City" real="Stormwind City" '
  .. 'sub="Trade District" faction=Alliance npc=8719 npcName="Auctioneer Fitch"'
local P02 = "FN P02 264011=pending 262888=pending 262889=pending 262890=pending 248682=true"
local P03 = "FN P03 depositItem=2840 qty=1 d1=15 d2=30 d3=60 cut=manual"
local P14 = 'FN P14 copper=true durations="12 Hours / 24 Hours / 48 Hours"'
local P01_OK = "FN P01 searchFromTimer=OK item=2840 dt=0.70s throttleDrop=false"
local P01_BLOCKED = "FN P01 searchFromTimer=BLOCKED fn=SendSearchQuery() throttleDrop=false"
local P01_TIMEOUT = "FN P01 searchFromTimer=NO_RESPONSE timeout=5 throttleDrop=false"
local P01_ABORTED = "FN P01 searchFromTimer=ABORTED reason=ah-closed throttleDrop=false"
local BLOCK_EVENTS = { "ADDON_ACTION_FORBIDDEN", "ADDON_ACTION_BLOCKED" }
local P18 = "FN P18 item=2840 total=1234 rows=3 sumLoaded=200 full=false"
local END = "FN END ah=done"

describe("Probe ah", function()
  local ns, fake, ctl

  local function boot(state, open, beforeProbe)
    state = state or {}
    state.npc = { guid = "Creature-0-3020-0-12-8719-00001A2B3C", name = "Auctioneer Fitch" }
    ns, fake = addon.boot(state)
    ctl = fake.ctl
    ctl.fire("ADDON_LOADED", "forevernomics")
    if open ~= false then ctl.fire("AUCTION_HOUSE_SHOW") end
    for i = #ctl.printed, 1, -1 do ctl.printed[i] = nil end
    if beforeProbe then beforeProbe() end
    ns.Slash.Handle("probe ah")
  end

  local function countPrefix(prefix)
    local n = 0
    for _, l in ipairs(ctl.printed) do
      if l:sub(1, #prefix) == prefix then n = n + 1 end
    end
    return n
  end

  local function finishOK()
    ctl.advance(0.5)
    ctl.advance(0.7)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
  end

  it("closed AH prints a hint", function()
    boot(nil, false)
    ctl.advance(10)
    assert.same({ BEGIN, 'FN PAH ah=closed hint="open the Auction House, then run /fn probe ah"' }, ctl.printed)
  end)

  it("immediate lines", function()
    boot()
    assert.same({ BEGIN, P04, P02, P03, P14 }, ctl.printed)
    assert.equals(0, #ctl.calls)
  end)

  it("search runs from a timer and reports OK with P18", function()
    boot()
    finishOK()
    assert.same({ "SendCommoditySearch", 2840 }, ctl.calls[1])
    assert.same({ BEGIN, P04, P02, P03, P14, P01_OK, P18, END }, ctl.printed)
  end)

  it("results for another item are ignored", function()
    boot()
    ctl.advance(0.5)
    ctl.advance(0.7)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2841)
    assert.equals(0, countPrefix("FN P01"))
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.equals(P01_OK, ctl.printed[6])
  end)

  for _, blockEvent in ipairs(BLOCK_EVENTS) do
    it("blocked search (" .. blockEvent .. ")", function()
      boot()
      assert.is_true(ctl.registered.ADDON_ACTION_BLOCKED)
      assert.is_true(ctl.registered.ADDON_ACTION_FORBIDDEN)
      ctl.advance(0.5)
      ctl.fire(blockEvent, "forevernomics", "SendSearchQuery()")
      assert.equals(P01_BLOCKED, ctl.printed[6])
      assert.equals(END, ctl.printed[7])
      assert.equals(0, countPrefix("FN P18"))
    end)

    it("blocked synchronously inside the send (" .. blockEvent .. ")", function()
      boot({ searchFires = { blockEvent, "forevernomics", "SendSearchQuery()" } })
      ctl.advance(0.5)
      ctl.advance(10)
      assert.equals(1, countPrefix("FN P01"))
      assert.same({ BEGIN, P04, P02, P03, P14, P01_BLOCKED, END }, ctl.printed)
      assert.is_nil(ctl.registered.ADDON_ACTION_FORBIDDEN)
      assert.is_nil(ctl.registered.ADDON_ACTION_BLOCKED)
    end)
  end

  it("a Copper Bar result before the send is ignored", function()
    boot()
    ctl.advance(0.1)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.equals(0, countPrefix("FN P01"))
    assert.equals(0, #ctl.calls)
    ctl.advance(0.4)
    assert.same({ "SendCommoditySearch", 2840 }, ctl.calls[1])
    ctl.advance(0.7)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.same({ BEGIN, P04, P02, P03, P14, P01_OK, P18, END }, ctl.printed)
  end)

  it("our block event before the send is ignored", function()
    boot()
    ctl.advance(0.1)
    ctl.fire("ADDON_ACTION_FORBIDDEN", "forevernomics", "SendSearchQuery()")
    assert.equals(0, countPrefix("FN P01"))
    ctl.advance(0.4)
    assert.equals(1, #ctl.calls)
    ctl.advance(5)
    assert.equals(P01_TIMEOUT, ctl.printed[6])
  end)

  it("AH closed before the send aborts without sending", function()
    boot()
    ctl.advance(0.1)
    ctl.fire("AUCTION_HOUSE_CLOSED")
    ctl.advance(10)
    assert.equals(0, #ctl.calls)
    assert.same({ BEGIN, P04, P02, P03, P14, P01_ABORTED, END }, ctl.printed)
  end)

  it("the send timer aborts when the AH is no longer open", function()
    boot()
    ns.State.ahOpen = false
    ctl.advance(10)
    assert.equals(0, #ctl.calls)
    assert.same({ BEGIN, P04, P02, P03, P14, P01_ABORTED, END }, ctl.printed)
  end)

  it("AH closed after the send aborts", function()
    boot()
    ctl.advance(0.5)
    ctl.advance(0.3)
    ctl.fire("AUCTION_HOUSE_CLOSED")
    ctl.advance(10)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.equals(1, #ctl.calls)
    assert.same({ BEGIN, P04, P02, P03, P14, P01_ABORTED, END }, ctl.printed)
  end)

  it("finish unsubscribes the SearchTest AUCTION_HOUSE_CLOSED handler", function()
    local live = {}
    boot(nil, nil, function()
      local on, off = ns.Events.On, ns.Events.Off
      ns.Events.On = function(e, fn)
        if e == "AUCTION_HOUSE_CLOSED" then live[fn] = true end
        return on(e, fn)
      end
      ns.Events.Off = function(e, fn)
        if e == "AUCTION_HOUSE_CLOSED" then live[fn] = nil end
        return off(e, fn)
      end
    end)
    assert.is_not_nil(next(live))
    finishOK()
    assert.is_nil(next(live))
    local n = #ctl.printed
    ctl.fire("AUCTION_HOUSE_CLOSED")
    assert.equals(n, #ctl.printed)
    assert.is_false(ns.State.ahOpen)
    assert.is_true(ctl.registered.AUCTION_HOUSE_CLOSED)
  end)

  it("a throttle drop while pending is reported on P01", function()
    boot()
    assert.is_true(ctl.registered.AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED)
    ctl.advance(0.5)
    ctl.fire("AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED")
    ctl.advance(5)
    assert.equals("FN P01 searchFromTimer=NO_RESPONSE timeout=5 throttleDrop=true", ctl.printed[6])
    assert.equals(END, ctl.printed[7])
    assert.is_nil(ctl.registered.AUCTION_HOUSE_THROTTLED_MESSAGE_DROPPED)
  end)

  it("a result just before the timeout is still OK", function()
    boot()
    ctl.advance(0.5)
    ctl.advance(4.99)
    assert.equals(0, countPrefix("FN P01"))
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.equals("FN P01 searchFromTimer=OK item=2840 dt=4.99s throttleDrop=false", ctl.printed[6])
  end)

  it("NO_RESPONSE appears exactly at SEARCH_DELAY + SEARCH_TIMEOUT", function()
    boot()
    local at = ns.Probe.SEARCH_DELAY + ns.Probe.SEARCH_TIMEOUT
    ctl.advance(at - 0.01)
    assert.equals(0, countPrefix("FN P01"))
    ctl.advance(0.01)
    assert.equals(at, ctl.state.time)
    assert.equals(P01_TIMEOUT, ctl.printed[6])
  end)

  it("another addon's block is ignored", function()
    boot()
    ctl.advance(0.5)
    ctl.fire("ADDON_ACTION_FORBIDDEN", "OtherAddon", "X()")
    ctl.advance(5)
    assert.equals(P01_TIMEOUT, ctl.printed[6])
  end)

  it("timeout", function()
    boot()
    ctl.advance(5.5)
    assert.equals(P01_TIMEOUT, ctl.printed[6])
    assert.equals(END, ctl.printed[7])
    assert.is_nil(ctl.registered.COMMODITY_SEARCH_RESULTS_UPDATED)
    assert.is_nil(ctl.registered.ADDON_ACTION_BLOCKED)
  end)

  it("send error", function()
    boot({ searchOk = false, searchErr = "boom" })
    ctl.advance(0.5)
    assert.equals("FN P01 searchFromTimer=ERROR err=boom throttleDrop=false", ctl.printed[6])
    assert.equals(END, ctl.printed[7])
    ctl.advance(10)
    assert.equals(1, countPrefix("FN P01"))
  end)

  it("finishes once", function()
    boot()
    finishOK()
    ctl.advance(10)
    ctl.fire("COMMODITY_SEARCH_RESULTS_UPDATED", 2840)
    assert.equals(1, countPrefix("FN P01"))
    assert.equals(1, countPrefix("FN END"))
  end)

  it("async lines go to the same probe log run", function()
    boot()
    finishOK()
    local log = ns.DB.char.probeLog
    local run = log[#log]
    assert.equals(END, run.lines[#run.lines])
    assert.equals(BEGIN, run.lines[1])
  end)
end)
