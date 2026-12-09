import json
import re

from devwatch_util import error, record

from gendata.checks import m1
from gendata.ingest.context import Context
from gendata.ingest.edits import DELETE, Editor, HandValue, Measured, current
from gendata.ingest.model import Verdict, currency, faction, item, plain

B = "1.60.1.fixture"
OPTS = [{"item": 7911, "qty": 10}, {"item": 10620, "qty": 20}, {"item": 11370, "qty": 20}]   # fixture override value
P09_M0 = 'FN P09 11370="Dark Iron Ore" 11099="Dark Iron Ore" tip248697="Waylaid Crate: Artisan Ore / Requires Level 35"'
P09_PENDING = "FN P09 11370=pending 11099=pending tip248697=pending"


def context(recs, env):
    for i, r in enumerate(recs):
        r.setdefault("key", f"k{i}")
    return Context.load(recs, env.data, env.hand)


def judge(row_id, recs, env):
    return next(r for r in m1.ROWS if r.id == row_id).judge(context(recs, env))


def pv(v):
    return {(e.path, json.dumps(e.value, sort_keys=True)) for e in v.edits}


def answer(row, subject, choice, n=1):
    return record("answer", {"row": row, "subject": subject, "choice": choice}, n=n)


def probe(lines, t):
    return {"key": f"probe|{t}", "id": None, "session": None, "kind": "probe", "t": t, "char": "Thon",
            "realm": "Realm", "faction": "Horde", "build": "1.60.1.71139", "data": {"args": "", "lines": lines}}


def rewrite_hand(env, fn):
    doc = json.loads(env.hand.read_text(encoding="utf-8"))
    fn(doc)
    env.hand.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n", encoding="utf-8", newline="\n")


def rekey(doc):
    doc["ahZones"]["data"]["1435"] = doc["ahZones"]["data"].pop("1434")


# -- rows and constants --------------------------------------------------------------------------------------

def test_rows_in_order_with_actions():
    assert [r.id for r in m1.ROWS] == ["1", "2", "3", "4", "5a", "5b", "5c", "6", "7", "8", "9.3", "9.7", "9.11",
                                       "9a-a", "9a-b", "9a-c", "9a-d", "9a-e", "9a-f", "10"]
    rows = {r.id: r for r in m1.ROWS}
    assert rows["2"].action.kind == "slash" and rows["2"].action.args == "version"
    assert rows["3"].action.args == "probe"
    q = rows["4"].action.questions
    assert [(x.subject, x.label) for x in q] == [("248697", "{item:248697}")]
    assert [c.key for c in q[0].choices] == ["only-11370", "both", "only-11099"]
    assert [c.label for c in q[0].choices] == ["Only {item:11370} fills it", "{item:11099} fills it too",
                                               "Only {item:11099} fills it"]
    assert [x.subject for x in rows["6"].action.questions] == ["264136", "264139", "264156", "264159"]
    assert [x.label for x in rows["6"].action.questions] == ["{item:264136}", "{item:264139}", "{item:264156}",
                                                              "{item:264159}"]
    assert rows["9a-d"].action.reads == (("currency", 3402), ("faction", 2586), ("faction", 2587))
    assert [rows[i].section for i in ("1", "3", "5a", "7", "9.3", "10")] == ["A", "B", "C", "D", "E", "F"]
    assert rows["9a-e"].section == rows["9a-f"].section == "E"
    assert rows["9a-e"].action.kind == rows["9a-f"].action.kind == "passive"
    assert rows["9a-e"].text == "Turn in writs of each tier you can, one at a time, at least 3 seconds apart"
    assert "You're Hired!" in rows["9a-f"].text and "Special Deliveries" in rows["9a-f"].text
    assert m1.MD_PARENTS == {"9": ("9.3", "9.7", "9.11")}


def test_helper_texts_link_items_instead_of_ids():
    rows = {r.id: r for r in m1.ROWS}
    assert rows["4"].text == ("Hold 20 each of {item:11370} and {item:11099}, open the fill of {item:248697}, "
                              "click what filled it")
    assert rows["8"].text == "Open a vendor that sells {item:3372}"
    assert "{item:284584}, {item:284585}, {item:284586}" in rows["9.11"].text
    assert rows["9a-b"].text.startswith("Buy {item:262902}, use it on an empty {item:248682} (any empty crate works), "
                                        "turn in {item:262917};")
    for r in m1.ROWS:   # every item ID in a helper text is a marker
        assert not re.search(r"(?<!item:)\b\d{4,}\b", r.text), r.id


def test_plain_turns_item_markers_back_into_ids():
    assert item(3372) == "{item:3372}"
    assert plain("writs {item:264136}, {item:264139} disagree; Vendor.3372") == "writs 264136, 264139 disagree; Vendor.3372"
    assert currency(3402) == "{currency:3402}" and faction(2587) == "{faction:2587}"
    assert plain("{currency:3402} is Favor, {faction:2587} is Horde, {other:1}") == "3402 is Favor, 2587 is Horde, {other:1}"


def test_task6_rows_open_without_records(ingest_env):
    for rid in ("9.3", "9.7", "9.11", "9a-a", "9a-b"):
        v = judge(rid, [], ingest_env)
        assert v.status == "open" and v.edits == [] and v.note != "not judged yet", rid


def test_watch_lists_ids(ingest_env):
    w = m1.watch(context([], ingest_env))
    assert w["currencies"] == [3402] and w["factions"] == [2586, 2587] and w["spells"] == [1225485, 1225456]
    assert w["writs"] == [264136, 264139, 264156, 264159]
    expected = ({248682, 248690, 248697} | set(range(248765, 248780)) | {284584, 284585, 284586}
                | {262902, 262917, 280179} | {264011, 264037, 264089} | {264136, 264139, 264156, 264159}
                | {3391, 8069, 10498})
    assert w["items"] == sorted(expected)


# -- row 1, 2, 3 ---------------------------------------------------------------------------------------------

def test_load_counts_forevernomics_errors(ingest_env):
    stack = "Interface\\AddOns\\Forevernomics\\Core\\Probe.lua:3: in function"
    sess = record("session", {"fnLoaded": True, "firstLoaded": True})
    v = judge("1", [sess, error("boom", stack=stack, session=1000)], ingest_env)
    assert v.status == "needs you" and v.note == "1 Forevernomics error(s) since load: boom"
    assert "helper loaded first: yes" in v.evidence
    v = judge("1", [record("session", {"fnLoaded": True, "firstLoaded": True}),
                    error("boom", stack=stack, session=999)], ingest_env)
    assert v.status == "pass"


def test_load_ignores_other_addons_errors_and_needs_fn_loaded(ingest_env):
    sess = record("session", {"fnLoaded": True, "firstLoaded": True})
    v = judge("1", [sess, error("x", stack="Interface/AddOns/Other/a.lua:1", session=1000)], ingest_env)
    assert v.status == "pass" and "helper loaded first: yes" in v.evidence
    v = judge("1", [record("session", {"fnLoaded": False, "firstLoaded": True})], ingest_env)
    assert v.status == "needs you"
    assert judge("1", [], ingest_env).status == "open"


def test_version_matches(ingest_env):
    line = ("Forevernomics 0.1.0 | saved data schema 1 | data tables 1.60.1.fixture | client 1.60.1.fixture "
            "(interface 16001)")
    v = judge("2", [record("slash", {"args": "version", "ok": True, "lines": [line]})], ingest_env)
    assert v.status == "pass" and v.edits == []


def test_version_other_build_needs_you(ingest_env):
    line = ("Forevernomics 0.1.0 | saved data schema 1 | data tables 1.60.1.fixture | client 1.60.1.71309 "
            "(interface 16001)")
    v = judge("2", [record("slash", {"args": "version", "ok": True, "lines": [line]})], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert v.note == "client 1.60.1.71309, data tables 1.60.1.fixture: rebuild the data for the client build"
    assert judge("2", [], ingest_env).status == "open"


def test_probe_names_match_m0(ingest_env):
    v = judge("3", [probe(["FN BEGIN t=1000", P09_M0], 1000), probe([P09_PENDING], 2000)], ingest_env)
    assert v.status == "pass" and v.edits == []


def test_probe_only_pending_is_open(ingest_env):
    v = judge("3", [probe([P09_PENDING], 2000)], ingest_env)
    assert v.status == "open" and v.note == "P09 still pending; run /fn probe again after the items load"


def test_probe_name_difference_differs(ingest_env):
    line = P09_M0.replace('11099="Dark Iron Ore"', '11099="Dark Iron Ore (old)"')
    v = judge("3", [probe([line], 1000)], ingest_env)
    assert v.status == "differs" and v.edits == []
    assert v.findings == ["11099: M0 Dark Iron Ore, now Dark Iron Ore (old)"]


def test_probe_error_line_skipped(ingest_env):
    v = judge("3", [probe(['FN P09 error="boom"'], 1000)], ingest_env)
    assert v.status == "open" and "pending" in v.note


# -- row 4 ---------------------------------------------------------------------------------------------------

def test_ore_only_11370_measures_the_current_list(ingest_env):
    v = judge("4", [answer("4", "248697", "only-11370")], ingest_env)
    assert v.status == "pass"
    assert v.edits == [Measured("Crates.248697.options", OPTS, f"confirmed in game {B}: only 11370 fills the bundle")]


def test_ore_both_appends_11099(ingest_env):
    v = judge("4", [answer("4", "248697", "both")], ingest_env)
    assert v.status == "pass" and v.edits[0].value == OPTS + [{"item": 11099, "qty": 20}]


def test_ore_both_is_stable_when_already_applied(ingest_env):
    p = ingest_env.data / "Overrides.lua"
    p.write_text(p.read_text(encoding="utf-8").replace("{ item = 11370, qty = 20 } }, confidence",
                 "{ item = 11370, qty = 20 }, { item = 11099, qty = 20 } }, confidence"), encoding="utf-8", newline="\n")
    v = judge("4", [answer("4", "248697", "both")], ingest_env)
    assert v.edits[0].value == OPTS + [{"item": 11099, "qty": 20}]
    assert [o["item"] for o in v.edits[0].value].count(11099) == 1


def test_ore_differing_answers_take_the_latest(ingest_env):
    v = judge("4", [answer("4", "248697", c, n=i) for i, c in enumerate(["both", "only-11370"])], ingest_env)
    assert v.status == "pass" and v.edits[0].value == OPTS
    assert v.evidence == ["earlier answer both at 1000"]


def test_ore_only_11099_needs_you(ingest_env):
    v = judge("4", [answer("4", "248697", "only-11099")], ingest_env)
    assert v.status == "needs you" and v.edits == [] and v.note.endswith('["Crates.248697.options"]')
    assert judge("4", [], ingest_env).status == "open"


# -- rows 5a-5c ----------------------------------------------------------------------------------------------

def test_ah_location_pass_keeps_house_unconfirmed(ingest_env):
    ctx = context([record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    verdicts = {r.id: r.judge(ctx) for r in m1.ROWS if r.id != "10"}
    assert verdicts["5a"].status == "pass"
    assert pv(verdicts["5a"]) == {("AHZones.1434.zone", '"Stranglethorn Vale"'), ("AHZones.1434.subzone", '"Booty Bay"')}
    m1.finish(ctx, verdicts)
    assert "house unconfirmed" in verdicts["5a"].note
    assert "house unconfirmed" not in verdicts["5b"].note   # no AH record there
    m1.finish(ctx, verdicts)
    assert verdicts["5a"].note.count("house unconfirmed") == 1


def test_ah_house_note_dropped_when_9_3_measures_the_house(ingest_env):
    ctx = context([record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    verdicts = {r.id: r.judge(ctx) for r in m1.ROWS if r.id != "10"}
    verdicts["9.3"] = Verdict("pass", "", edits=[Measured("AHZones.1434.house", "Neutral", "r")])
    m1.finish(ctx, verdicts)
    assert "house unconfirmed" not in verdicts["5a"].note


def test_ah_texts_corrected(ingest_env):
    v = judge("5a", [record("ah", {"map": 1434, "realZone": "Stranglethorn", "subZone": "Booty Bay"})], ingest_env)
    assert v.status == "pass" and ("AHZones.1434.zone", '"Stranglethorn"') in pv(v)


def test_ah_new_map_rekeys(ingest_env):
    v = judge("5a", [record("ah", {"map": 1435, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    assert v.edits == [HandValue("ahZones", ("1434",), DELETE),
                       HandValue("ahZones", ("1435",), {"house": "Neutral", "zone": "Stranglethorn Vale", "subzone": "Booty Bay"})]


def test_ah_rekey_onto_another_neutral_map_needs_you(ingest_env):
    # map 1446 is Gadgetzan's key: rekeying Booty Bay onto it would overwrite row 5b's entry
    v = judge("5a", [record("ah", {"map": 1446, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    assert v.status == "needs you" and v.edits == []


def test_ah_record_on_another_neutral_map_guards_both_rows(ingest_env):
    recs = [record("ah", {"map": 1446, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})]
    ctx = context(recs, ingest_env)
    rows = {r.id: r for r in m1.ROWS}
    for rid in ("5a", "5b"):
        v = rows[rid].judge(ctx)
        assert v.status == "needs you" and v.edits == [], rid
        assert m1.final_key(ctx, rid) is None
    assert rows["5c"].judge(ctx).status == "open" and m1.final_key(ctx, "5c") is None


def test_final_key(ingest_env):
    ctx = context([record("ah", {"map": 1435, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"}),
                   record("ah", {"map": 1446, "realZone": "Tanaris", "subZone": "Gadgetzan"}, n=2),
                   record("ah", {"map": 1452, "realZone": "Winterspring", "subZone": "Everlook"}, n=3),
                   record("ah", {"map": 1452, "realZone": "Winterspring", "subZone": "Everlook Inn"}, n=4)],
                  ingest_env)
    assert [m1.final_key(ctx, r) for r in ("5a", "5b", "5c")] == [1435, 1446, None]


def test_ah_incomplete_record_left_out(ingest_env):
    recs = [record("ah", {"map": 1434, "realZone": "", "subZone": "Booty Bay"}, t=900),
            record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"}, n=2)]
    v = judge("5a", recs, ingest_env)
    assert v.status == "pass" and len(v.edits) == 2
    assert v.evidence == ["AH record incomplete (t=900): map 1434, /Booty Bay"]
    v = judge("5a", [record("ah", {"realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    assert v.status == "open" and v.evidence == ["AH record incomplete (t=1000): map None, Stranglethorn Vale/Booty Bay"]


def test_ah_disagreeing_records_need_you(ingest_env):
    v = judge("5a", [record("ah", {"map": m, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"}, n=m) for m in (1434, 1435)], ingest_env)
    assert v.status == "needs you" and v.edits == [] and "1434" in v.note and "1435" in v.note


def test_ah_missing_hand_entry_needs_you(ingest_env):
    rewrite_hand(ingest_env, lambda doc: doc["ahZones"]["data"].pop("1434"))
    v = judge("5a", [record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})], ingest_env)
    assert v.status == "needs you" and v.edits == [] and v.note.endswith("by hand")
    assert judge("5a", [], ingest_env).status == "open"


def test_ah_rekey_on_already_rekeyed_data_stages_nothing(ingest_env):
    rewrite_hand(ingest_env, rekey)
    recs = [record("ah", {"map": 1435, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})]
    v = judge("5a", recs, ingest_env)
    assert v.status == "pass" and v.edits == [HandValue("ahZones", ("1434",), DELETE),
        HandValue("ahZones", ("1435",), {"house": "Neutral", "zone": "Stranglethorn Vale", "subzone": "Booty Bay"})]
    ed = Editor(context(recs, ingest_env), ingest_env, ingest_env.state / "applied.json")
    assert ed.apply("5a", v.edits) == ([], False) and ed.finish() == []


def test_ah_unknown_house_listed_in_5a_evidence(ingest_env):
    recs = [record("ah", {"map": 1454, "realZone": "Orgrimmar", "subZone": "The Drag"}),
            record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"}, n=2)]
    ctx = context(recs, ingest_env)
    rows = {r.id: r for r in m1.ROWS}
    assert rows["5a"].judge(ctx).evidence == ["AH at Orgrimmar / The Drag (map 1454): not a known neutral house"]
    assert rows["5b"].judge(ctx).evidence == []


def test_is_neutral_same_after_a_text_correction(ingest_env):
    recs = [record("ah", {"map": 1434, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay Harbor"})]
    ctx = context(recs, ingest_env)
    assert m1.is_neutral(ctx, None, "Booty Bay Harbor") and not m1.is_neutral(ctx, None, "Orgrimmar")
    rewrite_hand(ingest_env, lambda doc: doc["ahZones"]["data"]["1434"].__setitem__("subzone", "Booty Bay Harbor"))
    ctx = context(recs, ingest_env)
    assert m1.is_neutral(ctx, None, "Booty Bay Harbor") and not m1.is_neutral(ctx, None, "Orgrimmar")


def test_is_neutral_same_after_a_rekey(ingest_env):
    recs = [record("ah", {"map": 1435, "realZone": "Stranglethorn Vale", "subZone": "Booty Bay"})]
    ctx = context(recs, ingest_env)
    assert m1.is_neutral(ctx, 1435, None) and not m1.is_neutral(ctx, 1454, None)
    rewrite_hand(ingest_env, rekey)
    ctx = context(recs, ingest_env)
    assert m1.is_neutral(ctx, 1435, None) and not m1.is_neutral(ctx, 1454, None)


def test_is_neutral_reads_constants_and_unwritten_hand_entries(ingest_env):
    rewrite_hand(ingest_env, lambda doc: doc["ahZones"]["data"].__setitem__(
        "1500", {"house": "Neutral", "zone": "Somewhere", "subzone": "Elsewhere"}))
    ctx = context([], ingest_env)
    assert m1.is_neutral(ctx, 1452, None) and m1.is_neutral(ctx, None, "Gadgetzan")
    assert m1.is_neutral(ctx, 1500, None) and m1.is_neutral(ctx, None, "Elsewhere")
    assert not m1.is_neutral(ctx, None, None)


# -- row 6 ---------------------------------------------------------------------------------------------------

def test_writ_listed_for_other_faction_needs_you(ingest_env):
    v = judge("6", [answer("6", "264089", "can")], ingest_env)   # fixture Writs.lua lists 264089 as Alliance
    assert v.status == "needs you" and v.edits == []
    assert v.findings == ["Writ 264089 is listed Alliance but can be accepted on Horde: the factionWrits listing may be wrong"]


def test_writ_listed_for_own_faction_cannot_needs_you(ingest_env):
    v = judge("6", [answer("6", "264136", "cannot")], ingest_env)   # fixture hand factionWrits: 264136 Horde
    assert v.status == "needs you" and v.edits == [] and len(v.findings) == 1
    assert v.findings[0] == ("Writ 264136 is listed Horde but cannot be accepted on Horde: the listing may be wrong "
                             "or the writ is gated (standing, one-time, already done, or level 20/35); check in game")
    assert "daily" not in v.findings[0]


def test_unlisted_writ_cannot_needs_you(ingest_env):
    v = judge("6", [answer("6", "264159", "cannot")], ingest_env)   # 264159 is in neither fixture listing
    assert v.status == "needs you" and v.edits == [] and "may be Alliance-only" in v.findings[0]


def test_writ_unknown_choice_needs_you(ingest_env):
    v = judge("6", [answer("6", "264136", "maybe")], ingest_env)
    assert v.status == "needs you" and v.edits == []
    assert v.findings == ["Writ 264136: answer maybe on faction Horde is not understood; answer again"]


def test_writ_listing_from_writs_table_before_hand(ingest_env):
    rewrite_hand(ingest_env, lambda doc: doc["factionWrits"]["data"].__setitem__("264089", "Horde"))
    v = judge("6", [answer("6", "264089", "can")], ingest_env)
    assert "264089 (listed Alliance): can accept on Horde" in v.evidence
    assert v.status == "needs you" and "is listed Alliance" in v.findings[0]


def test_writs_all_answered_consistently_pass(ingest_env):
    recs = [answer("6", str(w), "can", n=i) for i, w in enumerate((264136, 264139, 264156, 264159))]
    recs.append(record("quest", {"accepted": 94289}, t=1500))
    v = judge("6", recs + [answer("6", "264089", "cannot", n=9)], ingest_env)
    assert v.status == "pass" and v.edits == [] and v.findings == []
    assert "264136 (listed Horde): can accept on Horde" in v.evidence
    assert "264159 (listed no faction): can accept on Horde" in v.evidence
    assert "writ 264089: quest 94289 accepted at 1500" in v.evidence
    assert v.carried == ["M1 follow-up: writs 264136, 264139, 264156 and 264159 on the other faction (one character)"]


def test_writs_latest_answer_wins_and_partial_is_open(ingest_env):
    recs = [answer("6", "264159", "cannot", n=1), {**answer("6", "264159", "can", n=2), "t": 2000}]
    v = judge("6", recs, ingest_env)
    assert v.status == "open" and v.findings == []
    assert judge("6", [], ingest_env).status == "open"


# -- row 7 ---------------------------------------------------------------------------------------------------

def test_recipe_yield_difference_is_measured(ingest_env):
    rec = {"profession": "Mining", "recipes": [{"spell": 2659, "item": 2841, "yieldMin": 1, "yieldMax": 1,
           "reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]}]}
    v = judge("7", [record("recipes", rec)], ingest_env)
    assert v.status == "pass" and {e.path: e.value for e in v.edits} == {
        "Recipes.2659.yieldMin": 1, "Recipes.2659.yieldMax": 1,
        "Recipes.2659.reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]}


def test_recipe_reagent_order_alone_is_a_pass(ingest_env):
    rec = {"profession": "Mining", "recipes": [{"spell": 2659, "item": 2841, "yieldMin": 2, "yieldMax": 2,
           "reagents": [{"item": 3576, "qty": 1}, {"item": 2840, "qty": 1}]}]}
    recs = [record("recipes", rec)]
    v = judge("7", recs, ingest_env)
    reagents = next(e for e in v.edits if e.path == "Recipes.2659.reagents")
    assert v.status == "pass" and reagents.value == current(context(recs, ingest_env), "Recipes.2659.reagents")
    assert reagents.value == [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]


def test_recipe_discovery_and_others(ingest_env):
    rec = {"profession": "Mining", "recipes": [
        {"spell": 99999, "item": 3372, "yieldMin": 1, "yieldMax": 1, "reagents": [{"item": 1, "qty": 1}]},
        {"spell": 88888, "item": 12345, "yieldMin": 1, "yieldMax": 1, "reagents": [{"item": 1, "qty": 1}]}]}
    v = judge("7", [record("recipes", rec)], ingest_env)
    assert v.status == "open" and v.edits == []
    assert v.carried == ["Discovery: recipe 99999 (item 3372) is not in Data/Recipes.lua"]
    assert v.note == "compared 0, other recipes 1"
    assert judge("7", [], ingest_env).status == "open"


def test_recipe_incomplete_record(ingest_env):
    bad = {"spell": 2659, "item": 2841, "yieldMin": 2, "yieldMax": 2, "reagents": {}}
    v = judge("7", [record("recipes", {"profession": "Mining", "recipes": [bad]})], ingest_env)
    assert v.status == "open" and v.edits == []
    assert v.evidence == ["recipe 2659: incomplete record, not compared"]
    assert v.note == "compared 0, other recipes 0, incomplete 1"


def test_recipe_uses_latest_complete_entry(ingest_env):
    good = {"spell": 2659, "item": 2841, "yieldMin": 2, "yieldMax": 2,
            "reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]}
    bad = {**good, "reagents": {}}
    recs = [record("recipes", {"profession": "Mining", "recipes": [good]}),
            record("recipes", {"profession": "Mining", "recipes": [bad]}, t=2000)]
    v = judge("7", recs, ingest_env)
    assert v.status == "pass" and v.evidence == [] and v.note == "compared 1, other recipes 0"
    assert {e.path: e.value for e in v.edits}["Recipes.2659.yieldMin"] == 2


# -- row 8 ---------------------------------------------------------------------------------------------------

def test_vial_price_matches(ingest_env):
    v = judge("8", [record("merchant", {"items": [{"item": 3372, "price": 200, "stack": 5}]})], ingest_env)
    assert v.status == "pass" and [(e.path, e.value) for e in v.edits] == [("Vendor.3372.price", 40)]
    assert v.edits[0].reason == f"in game {B}: 200 per 5"


def test_vial_highest_price_wins(ingest_env):
    recs = [record("merchant", {"items": [{"item": 3372, "price": 180, "stack": 5}]}),
            record("merchant", {"items": [{"item": 3372, "price": 225, "stack": 5}]}, n=2)]
    v = judge("8", recs, ingest_env)
    assert v.status == "pass" and [(e.path, e.value) for e in v.edits] == [("Vendor.3372.price", 45)]


def test_vial_discounted_price_needs_you(ingest_env):
    v = judge("8", [record("merchant", {"items": [{"item": 3372, "price": 180, "stack": 5}]})], ingest_env)
    assert v.status == "needs you" and v.edits == []


def test_vial_extended_cost_skipped(ingest_env):
    v = judge("8", [record("merchant", {"items": [{"item": 3372, "price": 0, "stack": 1, "currency": 3402}]})], ingest_env)
    assert v.status == "open" and v.edits == []


def test_vial_malformed_is_unattributed(ingest_env):
    v = judge("8", [record("merchant", {"items": [{"item": 3372, "price": 201, "stack": 5}]})], ingest_env)
    assert v.status == "unattributed" and v.edits == []
    assert v.evidence == ["3372: 201 per 5 not a whole unit price"]


def test_vial_no_price_in_data_needs_you(ingest_env):
    p = ingest_env.data / "Vendor.lua"
    p.write_text(p.read_text(encoding="utf-8").replace("[3372] = { price = 40 }", "[3372] = { }"),
                 encoding="utf-8", newline="\n")
    v = judge("8", [record("merchant", {"items": [{"item": 3372, "price": 200, "stack": 5}]})], ingest_env)
    assert v.status == "needs you" and v.edits == [] and "no price in data" in v.note


# -- 9a-c, 9a-d, sign-off ------------------------------------------------------------------------------------

def test_names_confirm_own_faction_only(ingest_env):
    rec = record("read", {"currencies": {3402: "Merchant's Favor"}, "factions": {2587: "Durotar Supply and Logistics"}})
    v = judge("9a-d", [rec], ingest_env)
    assert v.status == "pass"
    assert {(e.path, e.value) for e in v.edits} == {("Rewards.currency.favorCurrency", 3402),
                                                    ("Rewards.currency.hordeFaction", 2587)}
    assert any("2586" in c for c in v.carried)
    assert v.note == "{currency:3402} is the Favor currency, {faction:2587} is the Horde faction"


def test_names_wrong_name_needs_you(ingest_env):
    rec = record("read", {"currencies": {3402: "Honor"}, "factions": {2587: "Durotar Supply and Logistics"}})
    v = judge("9a-d", [rec], ingest_env)
    assert v.status == "needs you" and v.edits == [] and "Honor" in v.note
    assert judge("9a-d", [], ingest_env).status == "open"


def test_first_crate_always_open_and_carried(ingest_env):
    v = judge("9a-c", [], ingest_env)
    assert v.status == "open" and any("Shipping Label 280179" in c for c in v.carried)


def test_signoff_open_until_rows_done(ingest_env):
    ctx = context([], ingest_env)
    verdicts = {r.id: Verdict("open" if r.id in ("6", "9a-c", "10") else "pass", "") for r in m1.ROWS}
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "pass" and verdicts["10"].evidence == []
    assert all("house" not in verdicts[i].note for i in ("5a", "5b", "5c"))
    verdicts["4"] = Verdict("needs you", "")
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "open" and verdicts["10"].note.startswith("0 open, 1 need you")


def test_signoff_does_not_wait_for_the_one_time_quests(ingest_env):
    ctx = context([], ingest_env)
    verdicts = {r.id: Verdict("open" if r.id in ("9a-c", "9a-f", "10") else "pass", "") for r in m1.ROWS}
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "pass"
    verdicts["9a-e"] = Verdict("open", "")
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "open" and verdicts["10"].note.startswith("1 open, 0 need you")


def test_signoff_missing_verdict_counts_as_open(ingest_env):
    ctx = context([], ingest_env)
    verdicts = {r.id: Verdict("pass", "") for r in m1.ROWS if r.id not in ("7", "10")}
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "open" and verdicts["10"].note.startswith("1 open, 0 need you")


# -- final-review fixes: rows 1, 3, 4, 6, 10 ----------------------------------------------------------------

def test_load_matches_forevernomics_path_case_insensitively(ingest_env):
    stack = r"Interface\AddOns\forevernomics\Core\Probe.lua:3: in function"
    sess = record("session", {"fnLoaded": True, "firstLoaded": True})
    v = judge("1", [sess, error("boom", stack=stack, session=1000)], ingest_env)
    assert v.status == "needs you" and v.note == "1 Forevernomics error(s) since load: boom"


def test_load_error_capture_inactive_needs_you(ingest_env):
    v = judge("1", [record("session", {"fnLoaded": True, "firstLoaded": True, "errorCapture": False})], ingest_env)
    assert v.status == "needs you"
    assert v.note == "error capture was not active (BugGrabber?); disable it or check /fnd errors"
    v = judge("1", [record("session", {"fnLoaded": True, "firstLoaded": True, "errorCapture": True})], ingest_env)
    assert v.status == "pass"


def test_load_helper_loaded_after_forevernomics_needs_you(ingest_env):
    v = judge("1", [record("session", {"fnLoaded": True, "firstLoaded": False})], ingest_env)
    assert v.status == "needs you"
    assert v.note == "the helper loaded after Forevernomics; its load errors were not captured"
    assert "helper loaded first: no" in v.evidence


def test_load_uses_sessions_of_the_data_build(ingest_env):
    other = record("session", {"fnLoaded": False, "firstLoaded": True}, t=2000, build="1.60.1.99999")
    assert judge("1", [other], ingest_env).status == "open"
    ours = record("session", {"fnLoaded": True, "firstLoaded": True})
    v = judge("1", [ours, other], ingest_env)
    assert v.status == "pass"
    assert v.note == "no Forevernomics error since load; latest session is build 1.60.1.99999, not 1.60.1.fixture"
    stack = "Interface/AddOns/Forevernomics/Core/Probe.lua:3:"
    v = judge("1", [ours, other, error("boom", stack=stack, session=2000, build="1.60.1.99999")], ingest_env)
    assert v.status == "pass"


def test_probe_reads_slash_captures_too(ingest_env):
    changed = P09_M0.replace('11099="Dark Iron Ore"', '11099="Dark Iron Ore (old)"')
    slash = record("slash", {"args": "probe", "ok": True, "lines": [changed]}, t=3000)
    v = judge("3", [probe([P09_M0], 1000), slash], ingest_env)
    assert v.status == "differs" and v.evidence == [changed]
    v = judge("3", [{**slash, "t": 500}, probe([P09_M0], 1000)], ingest_env)
    assert v.status == "pass"
    other = record("slash", {"args": "version", "ok": True, "lines": [changed]}, t=3000)
    assert judge("3", [probe([P09_M0], 1000), other], ingest_env).status == "pass"


def test_ore_latest_answer_wins(ingest_env):
    first = {**answer("4", "248697", "only-11370", n=1), "t": 900}
    v = judge("4", [first, answer("4", "248697", "both", n=2)], ingest_env)
    assert v.status == "pass" and v.edits[0].value == OPTS + [{"item": 11099, "qty": 20}]
    assert "earlier answer only-11370 at 900" in v.evidence


def test_writs_use_answers_of_the_data_build(ingest_env):
    other = record("answer", {"row": "6", "subject": "264136", "choice": "cannot"}, build="1.60.1.99999")
    v = judge("6", [other], ingest_env)
    assert v.status == "open" and v.evidence == []


def test_signoff_names_row_6(ingest_env):
    ctx = context([], ingest_env)
    verdicts = {r.id: Verdict("open" if r.id in ("9a-c", "10") else "pass", "") for r in m1.ROWS}
    verdicts["6"] = Verdict("needs you", "")
    m1.finish(ctx, verdicts)
    assert verdicts["10"].status == "open" and verdicts["10"].note == "0 open, 0 need you; review git diff, then commit; row 6 needs you"


def test_ore_conflict_after_an_ingest_says_how_to_redo(ingest_env):
    ctx = context([], ingest_env)
    verdicts = {r.id: Verdict("pass", "") for r in m1.ROWS if r.id != "10"}
    verdicts["4"] = Verdict("needs you", 'only 11370 fills the bundle; Crates.248697.options: ingest set [...] (C) in row 4')
    m1.finish(ctx, verdicts)
    assert verdicts["4"].note.endswith("; to take the new answer, revert the Crates.248697.options line in "
                                       "Data/Overrides.lua and delete its entry from applied.json")
    verdicts["4"] = Verdict("needs you", "no override Crates.248697.options; edit it")
    m1.finish(ctx, verdicts)
    assert "applied.json" not in verdicts["4"].note


EQ = "1.60.1.70999"   # listed as equivalent in the fixture wago pin


def version_line(tables, client):
    return f"Forevernomics 0.1.0 | saved data schema 1 | data tables {tables} | client {client} (interface 16001)"


def test_version_equivalent_client_passes(ingest_env):
    v = judge("2", [record("slash", {"args": "version", "ok": True, "lines": [version_line(B, EQ)]}, build=EQ)],
              ingest_env)
    assert v.status == "pass" and v.edits == []
    assert v.note == f"client {EQ} (equivalent to {B}), data tables {B}"


def test_version_tables_must_be_the_data_build(ingest_env):
    v = judge("2", [record("slash", {"args": "version", "ok": True, "lines": [version_line(EQ, B)]})], ingest_env)
    assert v.status == "needs you"
    assert v.note == (f"client {B}, data tables {EQ}: the addon has older data loaded; /reload so it loads the data "
                      f"for {B}, then press Run again")
    v = judge("2", [record("slash", {"args": "version", "ok": True, "lines": [version_line(EQ, "1.60.1.1")]})],
              ingest_env)
    assert v.note == f"client 1.60.1.1, data tables {EQ}: rebuild the data for the client build"


def test_load_treats_an_equivalent_session_as_ours(ingest_env):
    ours = record("session", {"fnLoaded": True, "firstLoaded": True}, build=EQ)
    v = judge("1", [ours], ingest_env)
    assert v.status == "pass" and v.note == "no Forevernomics error since load"
    stack = "Interface/AddOns/Forevernomics/Core/Probe.lua:3:"
    v = judge("1", [ours, error("boom", stack=stack, session=1000, build=EQ)], ingest_env)
    assert v.status == "needs you"
