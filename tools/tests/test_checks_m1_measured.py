import json

from devwatch_util import record, write_hotfixes

from gendata.checks import m1
from gendata.ingest.context import Context
from gendata.ingest.edits import Measured


def ch(items=None, **kw):
    return dict({"money": 0, "favor": 0, "rep": {}, "items": items or {}, "merchant": False, "diplomat": False}, **kw)


def context(recs, env):
    for i, r in enumerate(recs):
        r.setdefault("key", f"k{i:03}")
    return Context.load(recs, env.data, env.hand, hotfix_file=env.hotfixes)


def judge(row_id, recs, env):
    return next(r for r in m1.ROWS if r.id == row_id).judge(context(recs, env))


def pv(v):
    return {(e.path, e.value) for e in v.edits}


def rewrite_hand(env, fn):
    doc = json.loads(env.hand.read_text(encoding="utf-8"))
    fn(doc)
    env.hand.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n", encoding="utf-8", newline="\n")


def change(items=None, t=1000, n=1, faction="Horde", **kw):
    return record("change", ch(items, **kw), t=t, n=n, faction=faction)


def fill(t=1000):
    return change({"248690": -1, "248767": 1}, t=t)


def turnin(favor, t, money=0, **kw):
    return change({"248767": -1}, t=t, favor=favor, money=money, **kw)


def writ(pouch=284585, t=900):
    return change({str(pouch): 1, "10498": -1}, t=t, rep={"2587": 125}, quests=[94289])


def pouch(money, t, item=284585):
    return change({str(item): -1}, t=t, money=money)


# -- 9.7 -----------------------------------------------------------------------------------------------------

def test_two_agreeing_turnins_measure_the_group(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010, **R0), turnin(15, 1020, **R0)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Crates.248690.favor", 15)}
    assert v.edits[0].reason == "measured in game 1.60.1.fixture: 2 turn-ins of sealed 248767 agree (15 Favor)"


def test_doubled_turnin_is_not_applied(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010), turnin(30, 1020)], ingest_env)
    assert v.status == "open" and v.edits == []
    assert v.note == "2 turn-ins (15, 30): need 2 that agree"


def test_single_turnin_is_open(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010)], ingest_env)
    assert v.status == "open" and v.edits == [] and v.note == "1 turn-in (15): need 2 that agree"


def test_doubled_with_two_base_samples_measures(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010, **R0), turnin(30, 1020, **R0), turnin(15, 1030, **R0)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Crates.248690.favor", 15)}


R0 = {"talents": {"1225456": 0}}   # Performance Bonus read as rank 0


def test_two_agreeing_turnins_wait_while_performance_bonus_may_double(ingest_env):
    # two 30s may both be Performance Bonus doubles of 15, whatever the data says
    for favor in (15, 30, 60):
        v = judge("9.7", [fill(), turnin(favor, 1010), turnin(favor, 1020)], ingest_env)
        assert v.status == "open" and v.edits == [], favor
    v = judge("9.7", [fill(), turnin(30, 1010, 1500), turnin(30, 1020, 1500)], ingest_env)
    assert v.note == ("2 turn-ins (30, 30): Performance Bonus (rank not read) may have doubled them; need 3 that "
                      "agree, or 2 at 15")
    ranked = [turnin(30, 1010, talents={"1225456": 3}), turnin(30, 1020, talents={"1225456": 3})]
    assert "Performance Bonus (rank 3)" in judge("9.7", [fill()] + ranked, ingest_env).note
    # a turn-in at double the base proves it: a turn-in is doubled at most once
    for vals in ([30, 30, 15, 15], [15, 15, 30], [30, 15, 15]):
        recs = [fill()] + [turnin(f, 1010 + 10 * k, f * 50) for k, f in enumerate(vals)]
        v = judge("9.7", recs, ingest_env)
        assert v.status == "pass" and ("Crates.248690.favor", 15) in pv(v), vals


def test_three_agreeing_turnins_or_rank_zero_measure(ingest_env):
    three = [turnin(30, 1010 + 10 * k) for k in range(3)]
    assert ("Crates.248690.favor", 30) in pv(judge("9.7", [fill()] + three, ingest_env))
    none = [turnin(30, 1010, **R0), turnin(30, 1020, **R0)]
    v = judge("9.7", [fill()] + none, ingest_env)
    assert v.status == "pass" and ("Crates.248690.favor", 30) in pv(v)
    mixed = [turnin(30, 1010, **R0), turnin(30, 1020)]   # one window without the rank
    assert judge("9.7", [fill()] + mixed, ingest_env).status == "open"


def test_disagreeing_turnins_need_you(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010), turnin(20, 1020)], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert v.note == ('turn-ins disagree (15, 20); check in game, then edit Data/Overrides.lua '
                      '["Crates.248690.favor"] value')


def test_turnin_without_fill_is_unattributed(ingest_env):
    v = judge("9.7", [turnin(15, 1010), turnin(15, 1020)], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "sealed {item:248767} was never seen being filled" in v.note
    assert v.findings and all("248767" in f and "15" in f for f in v.findings)


def test_sealed_filled_from_two_groups_needs_you(ingest_env):
    recs = [fill(), change({"248682": -1, "248767": 1}, t=1005), turnin(15, 1010), turnin(15, 1020)]
    v = judge("9.7", recs, ingest_env)
    assert v.status == "needs you" and v.edits == []


def test_silver_ratio_from_base_turnins(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010, 750, **R0), turnin(15, 1020, 750, **R0)], ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Crates.248690.favor", 15), ("Rewards.silver.perFavor", 50)}


def test_silver_ratios_disagree_need_you(ingest_env):
    v = judge("9.7", [fill(), turnin(15, 1010, 750, **R0), turnin(15, 1020, 900, **R0)], ingest_env)
    assert v.status == "needs you" and pv(v) == {("Crates.248690.favor", 15)}
    assert "edit tools/hand_data.json rewards.silver.perFavor" in v.note


def test_mixed_and_other_windows_explained(ingest_env):
    recs = [fill(), turnin(15, 1010, **R0), turnin(15, 1020, **R0),
            change({"248767": -1, "2840": 3}, t=1030, favor=15),
            change(t=1040, favor=20)]
    v = judge("9.7", recs, ingest_env)
    assert v.status == "pass" and pv(v) == {("Crates.248690.favor", 15)}   # combine: pass outranks unattributed
    assert judge("9.7", recs[3:4], ingest_env).status == "unattributed"
    assert "1030: sealed {item:248767} -1, items {item:2840}:3, {item:248767}:-1" in v.note
    assert "1040: items none" in v.note
    # a rep-only window and a Shipping Label window are not reported
    v = judge("9.7", [change(t=1040, rep={"2587": 10}), change({"280179": -1}, t=1050, favor=50)], ingest_env)
    assert v.status == "open" and "1040" not in v.note and "1050" not in v.note


# -- 9a-a ----------------------------------------------------------------------------------------------------

def test_pouch_ids_measured_and_conflict(ingest_env):
    v = judge("9a-a", [writ()], ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.pouchItem", 284585)}
    assert v.edits[0].reason == "measured in game 1.60.1.fixture: writ 264089 gave pouch 284585"
    v = judge("9a-a", [writ(), writ(284586, t=950)], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert "edit tools/hand_data.json rewards.Expert.pouchItem" in v.note


def test_mixed_pouch_gain_is_unattributed(ingest_env):
    v = judge("9a-a", [change({"284585": 1, "264011": -1}, t=900, rep={"2587": 125}, quests=[94289])], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert ("900: writ {item:264011} does not match quest 94289, items {item:264011}:-1, {item:284585}:1, "
            "quests 94289") in v.note


# -- 9.11 ----------------------------------------------------------------------------------------------------

def test_pouch_values_mean_with_L(ingest_env):
    v = judge("9.11", [writ(), pouch(7400, 1000), pouch(7600, 1010)], ingest_env)
    assert v.status == "pass"
    (e,) = v.edits
    assert (e.path, e.value, e.confidence) == ("Rewards.Expert.pouchCopper", 7500, "L")
    assert "range 7400-7600" in e.reason


def test_pouch_values_equal_are_C(ingest_env):
    v = judge("9.11", [writ(), pouch(7509, 1000), pouch(7509, 1010)], ingest_env)
    assert v.status == "pass"
    assert v.edits == [Measured("Rewards.Expert.pouchCopper", 7509,
                                "measured in game 1.60.1.fixture: 2 openings, all 7509", "C")]


def test_pouch_single_opening_is_note_only(ingest_env):
    v = judge("9.11", [writ(), pouch(7509, 1000)], ingest_env)
    assert v.status == "open" and v.edits == [] and "7509" in v.note


def test_pouch_without_tier_mapping_is_unattributed(ingest_env):
    v = judge("9.11", [pouch(7400, 1000), pouch(7600, 1010)], ingest_env)
    assert v.status == "unattributed" and v.edits == []


def test_pouch_tier_from_confirmed_hand_data(ingest_env):
    rewrite_hand(ingest_env, lambda d: d["confidence"]["data"].__setitem__("Rewards.Expert.pouchItem", "C"))
    v = judge("9.11", [pouch(7509, 1000), pouch(7509, 1010)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.pouchCopper", 7509)}


def test_writ_observation_overrides_the_hand_pouch_mapping(ingest_env):
    def setup(pouch_item):
        def fn(d):
            d["rewards"]["data"]["Expert"]["pouchItem"] = pouch_item
            d["confidence"]["data"]["Rewards.Expert.pouchItem"] = "C"
        rewrite_hand(ingest_env, fn)

    def recs():
        return [writ(284586), pouch(7000, 1000), pouch(9000, 1010),
                pouch(7000, 1020, item=284586), pouch(9000, 1030, item=284586)]
    setup(284585)
    v = judge("9.11", recs(), ingest_env)
    assert v.status == "pass" and len(v.edits) == 1
    (e,) = v.edits
    assert (e.path, e.value, e.confidence) == ("Rewards.Expert.pouchCopper", 8000, "L")
    assert "mean of 2 openings" in e.reason
    assert "pouch {item:284585} has no tier" in v.note
    setup(284586)   # as the 9a-a edit would write it
    w = judge("9.11", recs(), ingest_env)
    assert (w.status, w.note, w.edits) == (v.status, v.note, v.edits)


def test_two_pouches_at_once_are_unattributed_with_reason(ingest_env):
    v = judge("9.11", [writ(), change({"284585": -2}, t=1000, money=15000)], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "2 at once: space them at least 3 seconds apart" in v.note


# -- 9a-b ----------------------------------------------------------------------------------------------------

def test_receipt_cost_and_rep(ingest_env):
    recs = [change({"262902": 1}, t=1000, favor=-15, merchant=True, standing={"2587": 5}),
            change({"262902": -1, "248690": -1, "262917": 1}, t=1010),
            change({"262917": -1}, t=1020, rep={"2587": 50})]
    v = judge("9a-b", recs, ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Rewards.receipt.favor", 15), ("Rewards.receipt.item", 262902), ("Rewards.receipt.rep", 50)}
    assert any("bought at Friendly" in x for x in v.evidence)
    assert v.carried == ["M1 follow-up: receipt minStanding (buying above Friendly cannot prove the minimum)"]


def test_receipt_costs_disagree_need_you(ingest_env):
    recs = [change({"262902": 1}, t=1000, favor=-15, merchant=True, standing={"2587": 5}),
            change({"262902": 2}, t=1010, favor=-40, merchant=True, standing={"2587": 5})]
    v = judge("9a-b", recs, ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert "receipt costs disagree (15, 20)" in v.note


def test_receipt_rep_with_diplomat_rank_unread_is_unattributed(ingest_env):
    v = judge("9a-b", [change({"262917": -1}, t=1020, rep={"2587": 55}, diplomat=True)], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "Diplomat adds a bonus whose rank was not read" in v.note
    v = judge("9a-b", [change({"262917": -1}, t=1020, rep={"2587": 82}, talents={"1225485": 5})], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "container rep 82 fits no single base at Diplomat rank 5" in v.note


def test_receipt_rep_removes_the_diplomat_rank(ingest_env):
    recs = [change({"262917": -1}, t=1020, rep={"2587": 55}, diplomat=True, talents={"1225485": 5}),
            change({"262917": -1}, t=1030, rep={"2587": 51}, diplomat=True, talents={"1225485": 1})]
    v = judge("9a-b", recs, ingest_env)
    assert v.status in ("pass", "differs") and pv(v) == {("Rewards.receipt.rep", 50)}
    assert "container +50 rep (Diplomat removed)" in v.note
    assert v.edits[0].reason.endswith("2 containers gave 50 rep after removing Diplomat")
    assert "1020: container turned in, 55 rep at Diplomat rank 5 (base 50)" in v.evidence
    rank0 = judge("9a-b", [change({"262917": -1}, t=1020, rep={"2587": 50}, talents={"1225485": 0})], ingest_env)
    assert pv(rank0) == {("Rewards.receipt.rep", 50)} and "removed" not in rank0.note


def test_base_rep_takes_any_rounding_and_refuses_two_fits():
    # an exact product wins: 50 x 1.10 = 55, 50 x 1.02 = 51, 200 x 1.10 = 220
    assert m1._base_rep(55, 5) == 50 and m1._base_rep(51, 1) == 50 and m1._base_rep(220, 5) == 200
    assert m1._base_rep(50, 0) == 50
    # 56 is 51 x 1.1 = 56.1 rounded down, or 50 x 1.1 rounded up from a float 55.000000000000007: no base
    assert m1._base_rep(56, 5) is None
    # one fit only: 54 at rank 4 is 50 x 1.08 exactly
    assert m1._base_rep(54, 4) == 50
    # 82 is 74 x 1.1 = 81.4 rounded up or 75 x 1.1 = 82.5 rounded down: two fit, so no base is taken
    assert m1._base_rep(82, 5) is None and m1._base_rep(138, 5) is None


def test_receipt_nothing_recorded_is_open(ingest_env):
    v = judge("9a-b", [], ingest_env)
    assert v.status == "open" and v.carried


# -- 9.3 -----------------------------------------------------------------------------------------------------

def sale(name, buyout, consignment, *, map=1454, sub="Orgrimmar", t=1000, n=1, faction="Horde", item=2840):
    return [record("listing", {"item": item, "name": name, "qty": 1, "unitPrice": buyout, "map": map,
                               "subZone": sub}, t=t, n=n, faction=faction),
            record("invoice", {"invoiceType": "seller", "itemName": name, "buyout": buyout, "bid": 0,
                               "deposit": 0, "consignment": consignment, "count": 1, "sender": "AH"},
                   t=t + 100, n=n + 1, faction=faction)]


def horde():
    return sale("Copper Bar", 10000, 500)


def neutral_15():
    return sale("Linen Cloth", 10000, 1500, map=1434, sub="Booty Bay", t=2000, item=2589)


def bb_ah_1435():
    return record("ah", {"map": 1435, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"}, t=500)


def test_horde_cut_measured_by_a_matched_sale(ingest_env):
    v = judge("9.3", horde(), ingest_env)
    assert v.status == "pass" and pv(v) == {("Fees.Horde.cut", 0.05)}
    assert v.evidence == ["sold Copper Bar for 10000, cut 500, sender AH, at map 1454 / Orgrimmar"]
    assert v.carried == ["M1 follow-up: Alliance AH cut (one character)"]


def test_no_sale_is_open(ingest_env):
    v = judge("9.3", [], ingest_env)
    assert v.status == "open" and v.edits == []


def test_neutral_sale_measures_cut_and_house(ingest_env):
    v = judge("9.3", horde() + neutral_15(), ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Fees.Horde.cut", 0.05), ("Fees.Neutral.cut", 0.15), ("AHZones.1434.house", "Neutral")}
    house = next(e for e in v.edits if e.path == "AHZones.1434.house")
    assert house.reason == "measured in game 1.60.1.fixture: sale at map 1434 took 0.15, the Horde AH took 0.05"


def test_neutral_sale_without_faction_sale_edits_nothing(ingest_env):
    v = judge("9.3", sale("Linen Cloth", 10000, 1000, map=1434, sub="Booty Bay", item=2589), ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "sell one item at the Horde AH too" in v.note


def test_neutral_rate_equal_to_measured_faction_rate_needs_you(ingest_env):
    recs = sale("Copper Bar", 10000, 1000) + sale("Linen Cloth", 10000, 1000, map=1434, sub="Booty Bay", t=2000,
                                                  item=2589)
    v = judge("9.3", recs, ingest_env)
    assert v.status == "needs you"
    assert not any(p.startswith(("Fees.Neutral", "AHZones")) for p, _ in pv(v))
    assert "took the Horde cut 0.1: not a neutral house?" in v.note


def test_neutral_sale_matched_by_subzone_is_not_a_faction_sale(ingest_env):
    recs = horde() + sale("Linen Cloth", 10000, 1500, map=1435, sub="Booty Bay", t=2000, item=2589)
    v = judge("9.3", recs, ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Fees.Horde.cut", 0.05), ("Fees.Neutral.cut", 0.15)}
    assert "its AH location is not settled" in v.note


def test_neutral_sale_after_a_rekey_measures_the_new_house(ingest_env):
    def recs():
        return horde() + sale("Linen Cloth", 10000, 1500, map=1435, sub="Booty Bay", t=2000, item=2589) + [bb_ah_1435()]
    v = judge("9.3", recs(), ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Fees.Horde.cut", 0.05), ("Fees.Neutral.cut", 0.15), ("AHZones.1435.house", "Neutral")}
    assert "not settled" not in v.note

    def rekey(doc):
        doc["ahZones"]["data"]["1435"] = doc["ahZones"]["data"].pop("1434")
    rewrite_hand(ingest_env, rekey)
    w = judge("9.3", recs(), ingest_env)
    assert (w.status, w.note, w.edits) == (v.status, v.note, v.edits)


def test_faction_sale_at_neutral_rate_needs_you(ingest_env):
    v = judge("9.3", sale("Copper Bar", 10000, 1500), ingest_env)
    assert v.status == "needs you" and v.edits == []


def test_other_factions_rate_equal_to_this_runs_neutral_rate_needs_you(ingest_env):
    def recs():
        return (sale("Copper Bar", 10000, 1000)
                + sale("Linen Cloth", 10000, 1200, map=1434, sub="Booty Bay", t=2000, item=2589)
                + sale("Tin Bar", 10000, 1200, map=1453, sub="Stormwind City", t=3000, faction="Alliance",
                       item=3576))
    v = judge("9.3", recs(), ingest_env)
    assert v.status == "needs you"
    assert pv(v) == {("Fees.Horde.cut", 0.1), ("Fees.Neutral.cut", 0.12), ("AHZones.1434.house", "Neutral")}
    assert "sales at the Alliance AH show the Neutral cut 0.12" in v.note
    rewrite_hand(ingest_env, lambda d: d["fees"]["data"]["Neutral"].__setitem__("cut", 0.12))
    w = judge("9.3", recs(), ingest_env)
    assert (w.status, w.note, w.edits) == (v.status, v.note, v.edits)


def test_cut_correction_rounds_to_whole_percent(ingest_env):
    v = judge("9.3", sale("Copper Bar", 1019, 101), ingest_env)
    assert v.status == "pass" and pv(v) == {("Fees.Horde.cut", 0.1)}


def test_cut_not_a_whole_percent_needs_you(ingest_env):
    v = judge("9.3", sale("Copper Bar", 10000, 1050), ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert "cut not a whole percent: consignment 1050 of buyout 10000" in v.note
    assert "edit tools/hand_data.json fees.Horde.cut" in v.note


def test_unmatched_invoice_is_unattributed(ingest_env):
    recs = [record("invoice", {"invoiceType": "seller", "itemName": "Copper Bar", "buyout": 10000, "bid": 0,
                               "deposit": 0, "consignment": 500, "count": 1}, t=1100)]
    v = judge("9.3", recs, ingest_env)
    assert v.status == "unattributed" and v.edits == []


def test_invoice_before_its_listing_or_other_faction_is_unattributed(ingest_env):
    lst, inv = sale("Copper Bar", 10000, 500)
    inv["t"] = 900
    v = judge("9.3", [lst, inv], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    lst, inv = sale("Copper Bar", 10000, 500)
    inv["faction"] = "Alliance"
    v = judge("9.3", [lst, inv], ingest_env)
    assert v.status == "unattributed" and v.edits == []


def test_small_sale_is_not_used_for_a_new_rate(ingest_env):
    v = judge("9.3", sale("Copper Bar", 500, 50), ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "sell for 10s or more" in v.note


def test_small_sale_rated_against_the_large_sales_rate(ingest_env):
    def recs():
        return sale("Copper Bar", 10000, 1000) + sale("Linen Cloth", 500, 50, t=2000, item=2589)
    v = judge("9.3", recs(), ingest_env)
    assert v.status == "pass" and pv(v) == {("Fees.Horde.cut", 0.1)}
    assert "sell for 10s or more" not in v.note
    rewrite_hand(ingest_env, lambda d: d["fees"]["data"]["Horde"].__setitem__("cut", 0.1))
    w = judge("9.3", recs(), ingest_env)
    assert (w.status, w.note, w.edits) == (v.status, v.note, v.edits)


def test_small_sale_at_the_current_cut_measures_it(ingest_env):
    v = judge("9.3", sale("Copper Bar", 500, 25), ingest_env)
    assert v.status == "pass" and pv(v) == {("Fees.Horde.cut", 0.05)}


def test_faction_sales_that_disagree_need_you(ingest_env):
    recs = sale("Copper Bar", 10000, 500) + sale("Linen Cloth", 10000, 1000, t=2000, item=2589)
    v = judge("9.3", recs, ingest_env)
    assert v.status == "needs you"
    assert not any(p.startswith("Fees") for p, _ in pv(v))
    assert "Horde AH sales disagree" in v.note and "edit tools/hand_data.json fees.Horde.cut" in v.note


def test_sold_listing_is_used_up(ingest_env):
    # the faction listing sells; the same name and price listed later at a neutral house sells too
    recs = horde() + sale("Copper Bar", 10000, 1500, map=1434, sub="Booty Bay", t=2000, n=3)
    v = judge("9.3", recs, ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Fees.Horde.cut", 0.05), ("Fees.Neutral.cut", 0.15), ("AHZones.1434.house", "Neutral")}


def test_two_open_listings_at_two_maps_are_unattributed(ingest_env):
    lst1, inv = sale("Copper Bar", 10000, 500)
    lst2, _ = sale("Copper Bar", 10000, 500, map=1434, sub="Booty Bay", t=1050, n=3)
    v = judge("9.3", [lst1, lst2, inv], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "listed at two maps" in v.note


def test_ambiguous_sales_use_no_listing(ingest_env):
    lst_a, inv1 = sale("Copper Bar", 500, 25)
    lst_b, inv2 = sale("Copper Bar", 500, 25, map=1434, sub="Booty Bay", t=1050, n=3)
    inv1["t"], inv2["t"] = 2000, 2100
    v = judge("9.3", [lst_a, lst_b, inv1, inv2], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert v.note == "Copper Bar sold for 500: listed at two maps"
    assert len(v.evidence) == 2


def test_count_above_the_listed_quantity_does_not_match(ingest_env):
    lst = record("listing", {"item": 2840, "name": "Copper Bar", "qty": 5, "unitPrice": 600, "map": 1454,
                             "subZone": "Orgrimmar"}, t=1000)
    inv = record("invoice", {"invoiceType": "seller", "itemName": "Copper Bar", "buyout": 9000, "bid": 0,
                             "deposit": 0, "consignment": 450, "count": 15}, t=1100, n=2)
    v = judge("9.3", [lst, inv], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "Copper Bar sold for 9000: no matching listing" in v.note


def test_commodity_listing_sells_in_parts(ingest_env):
    lst = record("listing", {"item": 2840, "name": "Copper Bar", "qty": 20, "unitPrice": 600, "map": 1454,
                             "subZone": "Orgrimmar"}, t=1000)

    def inv(count, t):
        return record("invoice", {"invoiceType": "seller", "itemName": "Copper Bar", "buyout": 600 * count,
                                  "bid": 0, "deposit": 0, "consignment": 30 * count, "count": count},
                      t=t, n=t)
    v = judge("9.3", [lst, inv(5, 1100), inv(15, 1200)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Fees.Horde.cut", 0.05)}
    assert v.note.startswith("Horde cut 0.05 (2 sales)")
    v = judge("9.3", [lst, inv(5, 1100), inv(15, 1200), inv(1, 1300)], ingest_env)   # the 21st unit: no listing
    assert v.status == "pass" and "Copper Bar sold for 600: no matching listing" in v.note


def test_foreign_build_sale_is_not_judged(ingest_env):
    recs = [dict(r, build="1.60.1.99999") for r in horde()]
    v = judge("9.3", recs, ingest_env)
    assert v.status == "open" and v.edits == []


# -- hotfix cut-offs ------------------------------------------------------------------------------------------

def test_pouch_openings_before_a_hotfix_are_ignored(ingest_env):
    recs = [writ(t=900), pouch(7000, 950), pouch(18000, 1000), pouch(18000, 1010)]
    v = judge("9.11", recs, ingest_env)                           # no hotfix: the old opening disagrees
    assert v.edits[0].confidence == "L"
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Rewards.Expert.pouchCopper"]))
    v = judge("9.11", recs, ingest_env)   # the writ before the hotfix still maps the pouch to its tier
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.pouchCopper", 18000)}
    assert v.edits[0].confidence == "C" and v.edits[0].reason == "measured in game 1.60.1.fixture: 2 openings, all 18000"
    assert v.evidence == ["1 opening before hotfix hf1 ignored"]
    untimed = dict(pouch(7000, 1020), t=None)
    v = judge("9.11", recs + [untimed], ingest_env)
    assert pv(v) == {("Rewards.Expert.pouchCopper", 18000)} and v.evidence == ["2 openings before hotfix hf1 ignored"]


def test_pouch_openings_of_an_untouched_tier_are_kept(ingest_env):
    write_hotfixes(ingest_env.hotfixes, ("hf1", 5000, [], ["Rewards.Artisan.pouchCopper"]))
    v = judge("9.11", [writ(), pouch(7509, 1000), pouch(7509, 1010)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.pouchCopper", 7509)} and v.evidence == []


def test_crate_fills_before_a_hotfix_are_ignored(ingest_env):
    bugged = change({"248690": -1, "248765": 1}, t=900)        # before the fix: a lower-tier sealed crate
    apprentice = [change({"248682": -1, "248765": 1}, t=900),
                  change({"248765": -1}, t=910, favor=5, **R0), change({"248765": -1}, t=920, favor=5, **R0)]
    expert = [fill(t=1000), turnin(15, 1010, **R0), turnin(15, 1020, **R0)]
    recs = [bugged, turnin(15, 950, **R0)] + apprentice + expert
    assert judge("9.7", recs, ingest_env).status == "needs you"   # no hotfix: 248765 filled from two groups
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Crates.248690.favor"]))
    v = judge("9.7", recs, ingest_env)
    assert v.status == "pass", v.note
    assert pv(v) == {("Crates.248690.favor", 15), ("Crates.248682.favor", 5)}
    assert "3 turn-ins of sealed 248767 agree" in next(e.reason for e in v.edits if e.path == "Crates.248690.favor")
    assert v.evidence == ["1 fill before hotfix hf1 ignored"]


def test_turnins_of_crates_filled_only_before_a_hotfix_are_ignored(ingest_env):
    # a run in progress: the sealed crate was filled before the hotfix and turned in after it
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Crates.248690.favor"]))
    v = judge("9.7", [fill(t=900), turnin(15, 1010, **R0), turnin(15, 1020, **R0)], ingest_env)
    assert "never seen being filled" not in v.note and v.status != "unattributed" and v.findings == []
    assert v.edits == []
    assert v.evidence == ["1 fill before hotfix hf1 ignored", "2 turn-ins of sealed crates filled before hotfix hf1 ignored"]
    v = judge("9.7", [fill(t=900), fill(t=1005), turnin(15, 1010, **R0), turnin(15, 1020, **R0)], ingest_env)
    assert v.status == "pass" and v.evidence == ["1 fill before hotfix hf1 ignored"]


def test_a_hotfix_keeps_evidence_of_unaffected_crates_in_the_group(ingest_env):
    crates = ingest_env.data / "Crates.lua"
    text = crates.read_text(encoding="utf-8")
    crates.write_text(text.replace("  [248697] =", '  [248691] = { favor = 15, level = 20, name = "Expert Ore", '
                                   'quality = "common", tier = "Expert" },\n  [248697] ='),
                      encoding="utf-8", newline="\n")
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Crates.248690.favor"]))
    other = change({"248691": -1, "248767": 1}, t=900)        # an unaffected crate of the same group
    recs = [other, turnin(15, 910, **R0), turnin(15, 920, **R0)]
    v = judge("9.7", recs, ingest_env)
    assert v.status == "pass" and pv(v) == {("Crates.248691.favor", 15)}
    assert v.evidence == ["Crates.248690.favor not written: not filled since hotfix hf1"]
    v = judge("9.7", recs + [fill(t=1000)], ingest_env)        # the touched crate filled again since the hotfix
    assert pv(v) == {("Crates.248690.favor", 15), ("Crates.248691.favor", 15)} and v.evidence == []


# -- 9a-e writ rep -------------------------------------------------------------------------------------------

def jwrit(rep, t, **kw):
    """A Journeyman writ (264011: quest 94004, asks 3391 x1) that gives the Journeyman pouch."""
    return change({"284584": 1, "3391": -1}, t=t, rep={"2587": rep}, quests=[94004], **kw)


def ewrit(rep, t, **kw):
    """An Expert writ (264089: quest 94289, asks 10498 x1) that gives the Expert pouch."""
    return change({"284585": 1, "10498": -1}, t=t, rep={"2587": rep}, quests=[94289], **kw)


def test_writ_rep_per_tier(ingest_env):
    v = judge("9a-e", [jwrit(175, 900), ewrit(225, 910), ewrit(225, 920)], ingest_env)
    assert v.status == "pass"
    assert v.edits == [
        Measured("Rewards.Journeyman.rep", 175, "measured in game 1.60.1.fixture: 1 writ gave 175 rep"),
        Measured("Rewards.Expert.rep", 225, "measured in game 1.60.1.fixture: 2 writs gave 225 rep")]
    assert v.note == "Journeyman 175 rep; Expert 225 rep"
    assert "900: writ 264011 (Journeyman) gave 175 rep" in v.evidence
    assert judge("9a-e", [], ingest_env).status == "open"


def test_writ_rep_removes_the_diplomat_rank(ingest_env):
    recs = [ewrit(135, 900, diplomat=True, talents={"1225485": 4}), ewrit(125, 910, talents={"1225485": 0})]
    v = judge("9a-e", recs, ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.rep", 125)}
    assert v.edits[0].reason == "measured in game 1.60.1.fixture: 2 writs gave 125 rep after removing Diplomat"
    assert "Expert 125 rep (Diplomat removed)" in v.note
    assert "900: writ 264089 (Expert) gave 135 rep at Diplomat rank 4 (base 125)" in v.evidence


def test_writ_rep_with_diplomat_unread_or_unsure_is_unattributed(ingest_env):
    v = judge("9a-e", [ewrit(137, 900, diplomat=True)], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "writ rep: Diplomat adds a bonus whose rank was not read" in v.note
    v = judge("9a-e", [jwrit(82, 900, talents={"1225485": 5})], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "writ 264011 rep 82 fits no single base at Diplomat rank 5" in v.note


def test_writ_rep_disagreeing_needs_you(ingest_env):
    v = judge("9a-e", [ewrit(225, 900), ewrit(230, 910)], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert 'Expert writs gave 225, 230 rep; check in game, then edit Data/Overrides.lua ["Rewards.Expert.rep"]' \
        in v.note


def test_writ_rep_before_a_hotfix_is_ignored(ingest_env):
    recs = [ewrit(125, 900), ewrit(225, 1000), dict(ewrit(125, 1010), t=None)]
    assert judge("9a-e", recs, ingest_env).status == "needs you"   # no hotfix: 125 and 225 disagree
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Rewards.Expert.rep"]))
    v = judge("9a-e", recs, ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.Expert.rep", 225)}
    assert v.evidence[0] == "2 writs before hotfix hf1 ignored"


def test_mixed_writ_window_is_unattributed_on_writ_rep(ingest_env):
    v = judge("9a-e", [change({"284585": 1, "264011": -1}, t=900, rep={"2587": 125}, quests=[94289])], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "900: writ {item:264011} does not match quest 94289" in v.note
    # a writ turned in with a one-time quest in the same window
    merged = change({"10498": -1}, t=910, rep={"2587": 3225}, money=25000, favor=25, quests=[94289, 95001])
    for row in ("9a-a", "9a-e"):
        v = judge(row, [merged], ingest_env)
        assert v.status == "unattributed" and v.edits == [], row


def test_mixed_writ_window_before_a_hotfix_of_every_tier_is_ignored(ingest_env):
    rec = change({"284585": 1, "264011": -1}, t=900, rep={"2587": 125}, quests=[94289])
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Rewards.Journeyman.rep", "Rewards.Expert.rep"]))
    v = judge("9a-e", [rec], ingest_env)   # Artisan is untouched: the window could still measure it
    assert v.status == "unattributed"
    write_hotfixes(ingest_env.hotfixes, ("hf1", 1000, [], ["Rewards.*.rep"]))
    v = judge("9a-e", [rec], ingest_env)
    assert v.status == "open" and "900: " not in v.note
    assert v.evidence == ["1 mixed window before hotfix hf1 ignored"]


def test_writ_paying_money_without_a_pouch_needs_you_on_pouch_ids(ingest_env):
    rec = change({"10498": -1}, t=900, rep={"2587": 225}, money=25000, quests=[94289])
    v = judge("9a-a", [rec], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert v.findings == ["writ 264089 paid 25000 copper without a pouch (t=900): the pouch data may be obsolete, or "
                          "the pouch was opened in the same window; check in game"]
    assert "900: writ 264089 gave no pouch, 25000 copper, 225 rep" in v.evidence
    assert pv(judge("9a-e", [rec], ingest_env)) == {("Rewards.Expert.rep", 225)}
    assert judge("9.11", [rec, pouch(7400, 1000), pouch(7600, 1010)], ingest_env).status == "unattributed"


# -- 9a-f one-time quests --------------------------------------------------------------------------------------

def hired(rep=3000, favor=25, t=2000, quest=95001, title="You're Hired!", **kw):
    titles = {str(quest): title} if title else {}
    return change(t=t, rep={"2587": rep}, favor=favor, quests=[quest], titles=titles, **kw)


def test_one_time_quests_measured(ingest_env):
    recs = [hired(), hired(4000, 30, 2100, 95002, "Special Deliveries")]
    v = judge("9a-f", recs, ingest_env)
    assert v.status == "pass"
    assert pv(v) == {("Rewards.youreHired.rep", 3000), ("Rewards.youreHired.favor", 25),
                     ("Rewards.specialDeliveries.rep", 4000), ("Rewards.specialDeliveries.favor", 30)}
    assert all(e.confidence == "C" for e in v.edits)
    assert v.edits[0].reason == "measured in game 1.60.1.fixture: You're Hired! (quest 95001) gave 3000 rep"
    assert "You're Hired! (quest 95001): 3000 rep, 25 Favor" in v.note
    assert "2000: quest 95001 You're Hired! gave 3000 rep, 25 Favor" in v.evidence


def test_one_time_quest_id_edited_when_the_data_has_the_path(ingest_env):
    rewards = ingest_env.data / "Rewards.lua"
    text = rewards.read_text(encoding="utf-8")
    rewards.write_text(text.replace("  firstCrate =", "  youreHired = { quest = 1, rep = 3000 },\n  firstCrate ="),
                       encoding="utf-8", newline="\n")
    v = judge("9a-f", [hired()], ingest_env)
    assert ("Rewards.youreHired.quest", 95001) in pv(v)


def test_one_time_quest_open_and_other_titles(ingest_env):
    assert judge("9a-f", [], ingest_env).status == "open"
    v = judge("9a-f", [hired(title="Some Other Quest"), hired(title=None)], ingest_env)
    assert v.status == "open" and v.edits == []


def test_one_time_quest_diplomat(ingest_env):
    v = judge("9a-f", [hired(3300, diplomat=True, talents={"1225485": 5})], ingest_env)
    assert pv(v) == {("Rewards.youreHired.rep", 3000), ("Rewards.youreHired.favor", 25)}
    assert v.edits[0].reason.endswith("gave 3000 rep after removing Diplomat")
    v = judge("9a-f", [hired(3060, diplomat=True)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.youreHired.favor", 25)}   # pass outranks unattributed
    assert "You're Hired! rep: Diplomat adds a bonus whose rank was not read" in v.note
    v = judge("9a-f", [hired(3060, favor=0, diplomat=True)], ingest_env)
    assert v.status == "unattributed" and v.edits == []


def test_one_time_quest_disagreeing_needs_you(ingest_env):
    v = judge("9a-f", [hired(), hired(3100, t=2100)], ingest_env)
    assert v.status == "needs you" and ("Rewards.youreHired.rep", 3000) not in pv(v)
    assert "You're Hired! rep disagrees (3000, 3100)" in v.note


def test_one_time_quest_before_a_hotfix_is_ignored(ingest_env):
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], ["Rewards.youreHired.rep", "Rewards.youreHired.favor"]))
    v = judge("9a-f", [hired(t=1990)], ingest_env)
    assert v.status == "open" and v.edits == [] and v.evidence[0] == "1 quest turn-in before hotfix hf1 ignored"
    v = judge("9a-f", [hired(t=1990), hired(t=2000)], ingest_env)
    assert v.status == "pass" and len(v.edits) == 2


def test_one_time_quest_stale_for_one_path_is_not_counted_ignored(ingest_env):
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], ["Rewards.youreHired.favor"]))
    v = judge("9a-f", [hired(t=1990)], ingest_env)
    assert v.status == "pass" and pv(v) == {("Rewards.youreHired.rep", 3000)}
    assert v.evidence == ["1990: quest 95001 You're Hired! gave 3000 rep, 25 Favor (favor before hotfix hf1 ignored)"]


def test_one_time_quest_merged_window_is_unattributed(ingest_env):
    merged = change({"248767": -1}, t=2000, rep={"2587": 3000}, favor=40, quests=[95001],
                    titles={"95001": "You're Hired!"})
    v = judge("9a-f", [merged], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert "2000: " in v.note
    two = change(t=2010, rep={"2587": 7000}, favor=55, quests=[95001, 95002],
                 titles={"95001": "You're Hired!", "95002": "Special Deliveries"})
    v = judge("9a-f", [two], ingest_env)
    assert v.status == "unattributed" and v.edits == []


def test_untitled_turn_in_with_one_time_values_is_unattributed(ingest_env):
    rewards = ingest_env.data / "Rewards.lua"
    text = rewards.read_text(encoding="utf-8")
    rewards.write_text(text.replace("  firstCrate =", "  youreHired = { favor = 25, rep = 3000 },\n  firstCrate ="),
                       encoding="utf-8", newline="\n")
    v = judge("9a-f", [hired(3300, title=None, diplomat=True, talents={"1225485": 5})], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert v.note == ("quest 95001 (title not recorded) gave 3300 rep, 25 Favor, as You're Hired! should; if it was "
                      "You're Hired!, check in game, then edit Data/Overrides.lua")
    v = judge("9a-f", [hired(3100, title=None)], ingest_env)   # other values: not this row's quest
    assert v.status == "open" and v.note == "no turn-in of either quest with its title recorded yet"
    write_hotfixes(ingest_env.hotfixes, ("hf1", 3000, [], ["Rewards.youreHired.rep"]))
    assert judge("9a-f", [hired(title=None)], ingest_env).status == "open"   # before the hotfix: not it
