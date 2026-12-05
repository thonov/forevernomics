import json
from pathlib import Path

import pytest

from gendata.build import build
from gendata.ingest.context import Context
from gendata.ingest.edits import (
    DELETE, Editor, HandValue, Measured, current, hand_target, render_override,
)
from gendata.model import GenError
from gendata.overrides import TEMPLATE, load_overrides, parse_overrides

REPO = Path(__file__).resolve().parents[2]
FIX = Path(__file__).parent / "fixtures"
NOTE = "In-game check 1.60.1.fixture, row 9.3 (docs/checklists/m1.md)."


def editor(env, recs=()):
    return Editor(Context.load(list(recs), env.data, env.hand), env, env.state / "applied.json")


def hand(env):
    return json.loads(env.hand.read_text(encoding="utf-8"))


def ledger(env):
    return json.loads((env.state / "applied.json").read_text(encoding="utf-8"))["entries"]


def test_hand_json_round_trips_byte_for_byte():
    for p in (REPO / "tools/hand_data.json", FIX / "hand_data.json"):
        text = p.read_text(encoding="utf-8")
        assert json.dumps(json.loads(text), indent=2, ensure_ascii=True) + "\n" == text


def test_render_override_reproduces_an_existing_line():
    line = next(l for l in (REPO / "Data/Overrides.lua").read_text(encoding="utf-8").splitlines()
                if l.startswith('  ["Vendor.3372.price"]'))
    o = parse_overrides(TEMPLATE.replace("{\n}", "{\n" + line + "\n}"))["Vendor.3372.price"]
    assert render_override(o.path, o.value, o.confidence, o.reason, o.seen) == line


def test_hand_target_and_current(ingest_env):
    ctx = Context.load([], ingest_env.data, ingest_env.hand)
    assert hand_target("Fees.Horde.cut") == ("fees", ("Horde", "cut"))
    assert hand_target("AHZones.1434.house") == ("ahZones", ("1434", "house"))
    assert hand_target("Rewards.currency.favorCurrency") == ("rewards", ("currency", "favorCurrency"))
    assert hand_target("Rewards.currency.hordeFaction") is None and hand_target("Rewards.Expert.pouchCopper") is None
    assert (current(ctx, "Fees.Horde.cut"), current(ctx, "Crates.248690.favor")) == (0.05, 15)
    assert (current(ctx, "Recipes.2659.yieldMin"), current(ctx, "Rewards.Expert.pouchCopper")) == (2, 7509)
    assert current(ctx, "Crates.999999.favor") is None


def test_hand_target_covers_every_hand_field():
    assert hand_target("Rewards.Expert.sealedWrit") == ("rewards", ("Expert", "sealedWrit"))
    assert hand_target("Rewards.silver.perFavor") == ("rewards", ("silver", "perFavor"))
    assert hand_target("Writs.264089.faction") == ("factionWrits", ("264089",))
    for p in ("Fees.Other.cut", "AHZones.1434.name", "Rewards.receipt.favor", "Rewards.firstCrate.favor",
              "Rewards.Expert.rep", "Crates.248682.favor", "Vendor.3372.price", "Recipes.2659.yieldMax"):
        assert hand_target(p) is None, p


def test_measured_equal_and_already_C_stages_nothing(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.7", [Measured("Crates.248682.favor", 5, "r")]) == ([], False)
    assert ed.finish() == [] and not (ingest_env.state / "applied.json").exists()


def test_confirm_of_a_hand_value_writes_its_C_key_and_notes(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.3", [Measured("Fees.Horde.cut", 0.05, "r")]) == ([], False)
    assert ed.finish() == ["tools/hand_data.json"]
    doc = hand(ingest_env)
    assert doc["confidence"]["data"]["Fees.Horde.cut"] == "C" and doc["fees"]["data"]["Horde"]["cut"] == 0.05
    assert doc["fees"]["source"].endswith(" " + NOTE) and doc["confidence"]["source"].endswith(" " + NOTE)
    assert ledger(ingest_env)["Fees.Horde.cut"] == {"value": '{"confidence": "C", "value": 0.05}', "old": 0.05,
        "new": 0.05, "confidence": "C", "correct": False, "row": "9.3", "build": "1.60.1.fixture"}


def test_unchanged_waylay_value_gets_a_C_key_not_an_override(ingest_env):
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    ed = editor(ingest_env)
    assert ed.apply("9a-d", [Measured("Rewards.currency.hordeFaction", 2587, "r")]) == ([], False)
    assert ed.finish() == ["tools/hand_data.json"]
    assert hand(ingest_env)["confidence"]["data"]["Rewards.currency.hordeFaction"] == "C"
    assert (ingest_env.data / "Overrides.lua").read_bytes() == ov


def test_confirm_on_an_override_rewrites_its_line(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.7", [Measured("Crates.248690.favor", 15, "measured")]) == ([], False)
    assert ed.finish() == ["Data/Overrides.lua"]
    o = load_overrides(ingest_env.data / "Overrides.lua")["Crates.248690.favor"]
    assert (o.value, o.confidence, o.reason, o.seen) == (15, "C", "measured", {"warlune": "nil", "waylay": "15"})


def test_correction_of_a_hand_value(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")]) == ([], True)
    assert ed.finish() == ["tools/hand_data.json"]
    doc = hand(ingest_env)
    assert doc["fees"]["data"]["Neutral"]["cut"] == 0.1 and doc["confidence"]["data"]["Fees.Neutral.cut"] == "C"
    assert ledger(ingest_env)["Fees.Neutral.cut"]["old"] == 0.15 and ledger(ingest_env)["Fees.Neutral.cut"]["correct"] is True


def test_hand_edit_changes_only_the_edited_lines(ingest_env):
    before = ingest_env.hand.read_text(encoding="utf-8").splitlines()
    ed = editor(ingest_env)
    ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")])
    ed.finish()
    after = ingest_env.hand.read_text(encoding="utf-8").splitlines()
    removed = [l for l in before if l not in after]
    added = [l for l in after if l not in before]
    # the cut, two source lines, and the last confidence key, which gains a comma
    assert len(removed) == 4 and any('"cut": 0.15' in l for l in removed)
    assert any(l.strip() == '"Rewards.currency.*": "L"' for l in removed)
    assert any('"cut": 0.1' in l for l in added) and any('"Fees.Neutral.cut": "C"' in l for l in added)


def test_new_override_gets_seen_from_the_build(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.11", [Measured("Rewards.Expert.pouchCopper", 7600, "measured")]) == ([], True)
    assert ed.finish() == ["Data/Overrides.lua"]
    o = load_overrides(ingest_env.data / "Overrides.lua")["Rewards.Expert.pouchCopper"]
    assert (o.value, o.confidence, o.seen) == (7600, "C", {"waylay": "7509"})
    assert build(sources_file=ingest_env.sources, cache=ingest_env.cache, data_dir=ingest_env.data,
                 hand_file=ingest_env.hand, verify_hashes=False).problems == []


def test_new_overrides_in_two_stages_all_get_seen(ingest_env):
    ed = editor(ingest_env)
    ed.apply("9.11", [Measured("Rewards.Expert.pouchCopper", 7600, "measured")])
    ed.apply("7", [Measured("Recipes.2659.yieldMax", 3, "r")])
    assert ed.finish() == ["Data/Overrides.lua"] and ed.conflicts == []
    ov = load_overrides(ingest_env.data / "Overrides.lua")
    assert ov["Rewards.Expert.pouchCopper"].seen == {"waylay": "7509"}
    assert ov["Recipes.2659.yieldMax"].seen == {"wago": "2", "warlune": "2"}
    assert build(sources_file=ingest_env.sources, cache=ingest_env.cache, data_dir=ingest_env.data,
                 hand_file=ingest_env.hand, verify_hashes=False).problems == []


def test_existing_override_keeps_seen_and_only_its_line_changes(ingest_env):
    before = (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8").splitlines()
    ed = editor(ingest_env)
    assert ed.apply("8", [Measured("Vendor.3372.price", 45, "in game")]) == ([], True)
    ed.finish()
    after = (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8").splitlines()
    diff = [(a, b) for a, b in zip(before, after) if a != b]
    assert len(before) == len(after) and len(diff) == 1
    assert "value = 45" in diff[0][1] and diff[0][0].split("seen = ")[1] == diff[0][1].split("seen = ")[1]


def test_ledger_makes_edits_idempotent_and_never_reverts(ingest_env):
    e = [Measured("Fees.Neutral.cut", 0.1, "r")]
    ed = editor(ingest_env); ed.apply("9.3", e); assert ed.finish() == ["tools/hand_data.json"]
    ed = editor(ingest_env)                     # the data now holds 0.1 with label C
    assert ed.apply("9.3", e) == ([], True)     # the ledger keeps it a correction
    assert ed.finish() == []
    ed = editor(ingest_env)
    conflicts, _ = ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.12, "r")])
    assert ed.finish() == []
    assert conflicts[0].startswith("Fees.Neutral.cut: ingest set 0.1 (C) in row 9.3, the evidence now says 0.12 (C)")


def test_second_run_changes_no_byte(ingest_env):
    edits = {"9.3": [Measured("Fees.Neutral.cut", 0.1, "r"), Measured("Fees.Horde.cut", 0.05, "r")],
             "8": [Measured("Vendor.3372.price", 45, "in game")],
             "9.11": [Measured("Rewards.Expert.pouchCopper", 7600, "count 3")]}
    ed = editor(ingest_env)
    for row, e in edits.items():
        ed.apply(row, e)
    assert ed.finish() == ["tools/hand_data.json", "Data/Overrides.lua"]
    files = [ingest_env.hand, ingest_env.data / "Overrides.lua", ingest_env.state / "applied.json"]
    snap = [p.read_bytes() for p in files]
    ed = editor(ingest_env)
    edits["9.11"] = [Measured("Rewards.Expert.pouchCopper", 7600, "count 4")]   # a reason change never re-edits
    assert [ed.apply(row, e) for row, e in edits.items()] == [([], True), ([], True), ([], True)]
    assert ed.finish() == [] and ed.conflicts == [] and [p.read_bytes() for p in files] == snap


def test_a_confirmed_value_cannot_be_revised_later(ingest_env):
    ed = editor(ingest_env); ed.apply("9.11", [Measured("Rewards.Expert.pouchCopper", 7509, "r")]); ed.finish()
    ed = editor(ingest_env)
    conflicts, _ = ed.apply("9.11", [Measured("Rewards.Expert.pouchCopper", 7600, "mean", "L")])
    assert ed.finish() == [] and conflicts[0].startswith("Rewards.Expert.pouchCopper: ingest set 7509 (C) in row 9.11")


def test_same_key_twice_in_one_run_hits_the_ledger(ingest_env):
    ed = editor(ingest_env)
    assert ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")]) == ([], True)
    assert ed.apply("9.3b", [Measured("Fees.Neutral.cut", 0.1, "r")]) == ([], True)
    conflicts, _ = ed.apply("9.3c", [Measured("Fees.Neutral.cut", 0.2, "r")])
    assert len(conflicts) == 1 and ed.conflicts == conflicts
    assert "delete the \"Fees.Neutral.cut\" entry from " in conflicts[0]


def test_delete_rekeys_and_is_ledgered(ingest_env):
    rekey = [HandValue("ahZones", ("1434",), DELETE),
             HandValue("ahZones", ("1435",), {"house": "Neutral", "zone": "Stranglethorn Vale", "subzone": "Booty Bay"})]
    ed = editor(ingest_env)
    assert ed.apply("5a", rekey) == ([], True)
    assert ed.finish() == ["tools/hand_data.json"]
    zones = hand(ingest_env)["ahZones"]["data"]
    assert "1434" not in zones and zones["1435"]["subzone"] == "Booty Bay"
    assert ledger(ingest_env)["hand:ahZones.1434"]["value"] == '{"$delete": true}'
    ed = editor(ingest_env)
    assert ed.apply("5a", rekey) == ([], True) and ed.finish() == [] and ed.conflicts == []


def test_hand_path_reads_the_working_copy(ingest_env):
    ed = editor(ingest_env)
    ed.apply("5a", [HandValue("ahZones", ("1435",), {"house": "Neutral", "zone": "Z", "subzone": "S"})])
    assert ed.apply("9.3", [Measured("AHZones.1435.house", "Neutral", "sale")]) == ([], False)
    assert ed.ledger["AHZones.1435.house"]["old"] == "Neutral"
    ed.finish()
    assert hand(ingest_env)["confidence"]["data"]["AHZones.1435.house"] == "C"


def test_unknown_override_path_is_a_conflict(ingest_env):
    e = [Measured("Recipes.999999.yieldMax", 2, "r")]
    ed = editor(ingest_env); ed.apply("7", e)
    assert ed.finish() == [] and ed.conflicts[0].startswith("Recipes.999999.yieldMax: no source has this path")
    assert ed.dropped == [("7", ed.conflicts[0])]
    ed = editor(ingest_env); ed.apply("7", e)   # the dropped path left no ledger entry
    assert ed.finish() == [] and "no source has this path" in ed.conflicts[0]


def test_new_path_behind_a_blocking_problem_is_dropped(ingest_env):
    ov = ingest_env.data / "Overrides.lua"
    ov.write_text(ov.read_text(encoding="utf-8").replace('waylay = "15"', 'waylay = "14"'),
                  encoding="utf-8", newline="\n")      # a stale seen: REVIEW Crates.248690.favor stops the build
    before = ov.read_bytes()
    ed = editor(ingest_env)
    ed.apply("7", [Measured("Recipes.2659.yieldMax", 3, "r")])
    assert ed.finish() == [] and ov.read_bytes() == before
    assert ed.conflicts == ["Recipes.2659.yieldMax: the build stopped before reaching this path "
                            "(REVIEW Crates.248690.favor seen warlune=nil waylay=14 now warlune=nil waylay=15); "
                            "edit it by hand"]
    assert ed.dropped == [("7", ed.conflicts[0])] and not (ingest_env.state / "applied.json").exists()


def test_replaced_line_runs_no_candidate_build(ingest_env):
    csv = ingest_env.cache / "wago" / "1.60.1.fixture" / "ItemSparse.csv"
    csv.rename(csv.with_suffix(".bak"))          # any build.build would raise "not in cache"
    ed = editor(ingest_env)
    assert ed.apply("8", [Measured("Vendor.3372.price", 45, "in game")]) == ([], True)
    assert ed.finish() == ["Data/Overrides.lua"] and ed.written == ["Data/Overrides.lua"]


def test_build_error_in_finish_drops_override_entries(ingest_env):
    csv = ingest_env.cache / "wago" / "1.60.1.fixture" / "ItemSparse.csv"
    csv.rename(csv.with_suffix(".bak"))
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    ed = editor(ingest_env)
    ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")])
    ed.apply("7", [Measured("Recipes.2659.yieldMax", 3, "r")])      # a new path: needs a candidate build
    with pytest.raises(GenError, match="not in cache"):
        ed.finish()
    assert ed.written == ["tools/hand_data.json"] and (ingest_env.data / "Overrides.lua").read_bytes() == ov
    assert set(ledger(ingest_env)) == {"Fees.Neutral.cut"}
    assert ed.rolled_back == [("7", "Recipes.2659.yieldMax")]


def test_build_takes_overrides_text(ingest_env):
    kw = dict(sources_file=ingest_env.sources, cache=ingest_env.cache, data_dir=ingest_env.data,
              hand_file=ingest_env.hand, verify_hashes=False)
    text = (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8")
    assert build(**kw, overrides_text=text).stamp == build(**kw).stamp
    (ingest_env.data / "Overrides.lua").unlink()
    r = build(**kw, overrides_text=text.replace('value = 15, confidence = "L"', 'value = 16, confidence = "L"'))
    assert r.problems == [] and r.stamp != "" and "favor = 16" in r.files["Crates"]
