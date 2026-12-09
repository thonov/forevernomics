import difflib
import json
import os
from pathlib import Path

import pytest

from gendata import build as build_mod
from gendata.build import build
from gendata.ingest import edits as edits_mod
from gendata.ingest.context import Context
from gendata.ingest.edits import (
    DELETE, Editor, HandValue, Measured, current, hand_target, render_override,
)
from gendata.model import GenError
from gendata.overrides import TEMPLATE, load_overrides, parse_overrides

from devwatch_util import write_hotfixes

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
        "new": 0.05, "confidence": "C", "correct": False, "row": "9.3", "build": "1.60.1.fixture",
        "hotfix": None}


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
    ops = [o for o in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes() if o[0] != "equal"]
    # fees source, the Neutral cut, confidence source, and the last confidence key (gains a comma) + the new key
    assert ops == [("replace", 22, 23, 22, 23), ("replace", 31, 32, 31, 32), ("replace", 109, 110, 109, 110),
                   ("replace", 121, 122, 121, 123)]
    assert before[31].strip() == '"cut": 0.15' and after[31].strip() == '"cut": 0.1'
    assert before[121].strip() == '"Rewards.currency.*": "L"'
    assert after[121:123] == [before[121] + ",", '      "Fees.Neutral.cut": "C"']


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


def test_measured_on_a_missing_hand_entry_is_a_conflict(ingest_env):
    ed = editor(ingest_env)
    conflicts, correct = ed.apply("9.3", [Measured("AHZones.1435.house", "Neutral", "sale")])
    assert (conflicts, correct) == (["AHZones.1435.house: no hand entry ahZones.1435; edit it by hand"], False)
    assert ed.conflicts == conflicts and ed.ledger == {} and ed.finish() == []


def test_hand_value_in_an_unknown_section_is_a_gen_error(ingest_env):
    with pytest.raises(GenError, match="hand:nope.1"):
        editor(ingest_env).apply("5a", [HandValue("nope", ("1",), 1)])


def test_tuple_values_equal_the_stored_lists(ingest_env):
    reagents = (dict(item=2840, qty=1), dict(item=3576, qty=1))
    ed = editor(ingest_env)
    assert ed.apply("7", [Measured("Recipes.2659.reagents", reagents, "r")]) == ([], False)   # label C, same value
    ed = editor(ingest_env)
    zone = HandValue("ahZones", ("1434",), {"house": "Neutral", "zone": "Stranglethorn Vale", "subzone": "Booty Bay"})
    assert ed.apply("5a", [zone]) == ([], False) and ed.finish() == []
    ed = editor(ingest_env)
    assert ed.apply("7", [Measured("Recipes.2659.reagents", reagents, "r", "L")]) == ([], False)
    assert ed.ledger["Recipes.2659.reagents"]["new"] == [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]


def test_build_stopped_fallback_uses_the_build_warning(ingest_env):
    doc = json.loads(ingest_env.sources.read_text(encoding="utf-8"))
    doc["recipeSource"] = "none"                    # Recipes overrides are not resolved: no problem names the path
    ingest_env.sources.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    ed = editor(ingest_env)
    ed.apply("7", [Measured("Recipes.2659.yieldMax", 3, "r")])
    assert ed.finish() == [] and (ingest_env.data / "Overrides.lua").read_bytes() == ov
    assert ed.conflicts == ["Recipes.2659.yieldMax: the build stopped before reaching this path "
                            "(override not used in recipe source none: Recipes.2659.yieldMax); edit it by hand"]


def test_duplicate_override_line_rolls_back(ingest_env):
    ov = ingest_env.data / "Overrides.lua"
    ed = editor(ingest_env)                         # loaded before the file gets a duplicate line
    line = next(l for l in ov.read_text(encoding="utf-8").splitlines() if l.startswith('  ["Vendor.3372.price"]'))
    ov.write_text(ov.read_text(encoding="utf-8").replace(line, line + "\n" + line), encoding="utf-8", newline="\n")
    before = ov.read_bytes()
    ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")])
    ed.apply("8", [Measured("Vendor.3372.price", 45, "in game")])
    with pytest.raises(GenError, match="Vendor.3372.price: expected one line, found 2"):
        ed.finish()
    assert ed.written == ["tools/hand_data.json"] and ov.read_bytes() == before
    assert ed.rolled_back == [("8", "Vendor.3372.price")] and set(ledger(ingest_env)) == {"Fees.Neutral.cut"}


def test_os_error_on_the_overrides_write_keeps_the_hand_ledger(ingest_env, monkeypatch):
    real = os.replace

    def replace(src, dst):
        if Path(dst).name == "Overrides.lua":
            raise PermissionError(13, "file in use")
        return real(src, dst)

    monkeypatch.setattr(edits_mod.os, "replace", replace)
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    ed = editor(ingest_env)
    ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")])
    ed.apply("8", [Measured("Vendor.3372.price", 45, "in game")])
    with pytest.raises(GenError, match="Data/Overrides.lua: cannot write"):
        ed.finish()
    assert ed.written == ["tools/hand_data.json"] and (ingest_env.data / "Overrides.lua").read_bytes() == ov
    assert not (ingest_env.data / "Overrides.lua.part").exists()
    assert ed.rolled_back == [("8", "Vendor.3372.price")] and set(ledger(ingest_env)) == {"Fees.Neutral.cut"}
    assert hand(ingest_env)["fees"]["data"]["Neutral"]["cut"] == 0.1


# -- final-review fixes: L refinements, hand write failure --------------------------------------------------

def test_an_L_mean_refines_its_own_entry(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "mean of 2", "L")]); ed.finish()
    ed = editor(ingest_env)
    assert ed.apply("9.11", [Measured(path, 7650, "mean of 3", "L")]) == ([], True)
    assert ed.finish() == ["Data/Overrides.lua"] and ed.conflicts == []
    e = ledger(ingest_env)[path]
    assert (e["old"], e["new"], e["confidence"], e["correct"]) == (7509, 7650, "L", True)
    o = load_overrides(ingest_env.data / "Overrides.lua")[path]
    assert (o.value, o.confidence, o.reason) == (7650, "L", "mean of 3")
    ed = editor(ingest_env)                     # the mean became certain: also a refinement
    assert ed.apply("9.11", [Measured(path, 7509, "all 7509", "C")]) == ([], False)
    ed.finish()
    e = ledger(ingest_env)[path]
    assert (e["old"], e["new"], e["confidence"], e["correct"]) == (7509, 7509, "C", False)
    assert load_overrides(ingest_env.data / "Overrides.lua")[path].confidence == "C"


def test_an_L_entry_of_another_row_is_still_a_conflict(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "mean", "L")]); ed.finish()
    ed = editor(ingest_env)
    conflicts, _ = ed.apply("9.x", [Measured(path, 7650, "mean", "L")])
    assert len(conflicts) == 1


def test_refinement_is_restored_when_the_overrides_write_fails(ingest_env, monkeypatch):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "mean of 2", "L")]); ed.finish()
    saved = ledger(ingest_env)
    real = os.replace

    def replace(src, dst):
        if Path(dst).name == "Overrides.lua":
            raise PermissionError(13, "file in use")
        return real(src, dst)

    monkeypatch.setattr(edits_mod.os, "replace", replace)
    ed = editor(ingest_env)
    ed.apply("9.11", [Measured(path, 7650, "mean of 3", "L")])
    with pytest.raises(GenError):
        ed.finish()
    assert ed.rolled_back == [("9.11", path)] and ed.ledger == saved and ledger(ingest_env) == saved


def test_hand_write_failure_rolls_back_every_entry_of_the_run(ingest_env, monkeypatch):
    real = os.replace

    def replace(src, dst):
        if Path(dst).name == "hand_data.json":
            raise PermissionError(13, "read-only")
        return real(src, dst)

    monkeypatch.setattr(edits_mod.os, "replace", replace)
    hand_before = ingest_env.hand.read_bytes()
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    ed = editor(ingest_env)
    ed.apply("9.3", [Measured("Fees.Neutral.cut", 0.1, "r")])
    ed.apply("8", [Measured("Vendor.3372.price", 45, "in game")])
    with pytest.raises(GenError, match="tools/hand_data.json: cannot write"):
        ed.finish()
    assert ed.written == [] and ed.ledger == {} and not (ingest_env.state / "applied.json").exists()
    assert ed.rolled_back == [("9.3", "Fees.Neutral.cut"), ("8", "Vendor.3372.price")]
    assert ingest_env.hand.read_bytes() == hand_before and (ingest_env.data / "Overrides.lua").read_bytes() == ov


def test_an_L_mean_never_refines_over_a_hand_edit(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "mean of 2", "L")]); ed.finish()
    ov = ingest_env.data / "Overrides.lua"
    line = next(l for l in ov.read_text(encoding="utf-8").splitlines() if l.startswith(f'  ["{path}"]'))
    hand_line = line.replace("value = 7600", "value = 7000").replace('confidence = "L"', 'confidence = "C"')
    ov.write_text(ov.read_text(encoding="utf-8").replace(line, hand_line), encoding="utf-8", newline="\n")
    before = ov.read_bytes()
    ed = editor(ingest_env)
    conflicts, _ = ed.apply("9.11", [Measured(path, 7650, "mean of 3", "L")])
    assert len(conflicts) == 1 and conflicts[0].startswith(f"{path}: ingest set 7600 (L) in row 9.11")
    assert ed.finish() == [] and ov.read_bytes() == before
    assert ledger(ingest_env)[path]["new"] == 7600


# -- hotfix cut-offs in the ledger ----------------------------------------------------------------------------

def hot_editor(env):
    return Editor(Context.load([], env.data, env.hand, hotfix_file=env.hotfixes), env, env.state / "applied.json")


def test_a_ledger_entry_from_before_a_hotfix_no_longer_conflicts(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "all 7600")]); ed.finish()
    assert ledger(ingest_env)[path]["hotfix"] is None
    ed = hot_editor(ingest_env)                  # no hotfix yet: still a conflict
    conflicts, _ = ed.apply("9.11", [Measured(path, 18000, "all 18000")])
    assert len(conflicts) == 1
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], [path]))
    ed = hot_editor(ingest_env)
    assert ed.apply("9.11", [Measured(path, 18000, "all 18000")]) == ([], True)
    assert ed.finish() == ["Data/Overrides.lua"] and ed.conflicts == []
    e = ledger(ingest_env)[path]
    assert (e["new"], e["hotfix"], e["row"]) == (18000, "hf1", "9.11")
    assert load_overrides(ingest_env.data / "Overrides.lua")[path].value == 18000
    ed = hot_editor(ingest_env)                  # written under hf1: binding again
    conflicts, _ = ed.apply("9.11", [Measured(path, 19000, "all 19000")])
    assert len(conflicts) == 1
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], [path]), ("hf2", 3000, [], ["Rewards.*.pouchCopper"]))
    ed = hot_editor(ingest_env)                  # a later hotfix touching the path voids it again
    assert ed.apply("9.11", [Measured(path, 19000, "all 19000")]) == ([], True)
    ed.finish()
    assert ledger(ingest_env)[path]["hotfix"] == "hf2"


def test_a_hotfix_on_another_path_keeps_the_entry_binding(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    ed = editor(ingest_env); ed.apply("9.11", [Measured(path, 7600, "all 7600")]); ed.finish()
    led = ingest_env.state / "applied.json"   # an entry saved before ledgers had a hotfix key
    doc = json.loads(led.read_text(encoding="utf-8"))
    del doc["entries"][path]["hotfix"]
    led.write_text(json.dumps(doc), encoding="utf-8")
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], ["Rewards.Artisan.pouchCopper"]))
    ed = hot_editor(ingest_env)
    conflicts, _ = ed.apply("9.11", [Measured(path, 18000, "all 18000")])
    assert len(conflicts) == 1


def rebuild(env):
    res = build(sources_file=env.sources, cache=env.cache, data_dir=env.data, hand_file=env.hand,
                verify_hashes=False, hotfix_file=env.hotfixes)
    assert res.problems == [], [p.text for p in res.problems]
    build_mod.write_files(res, env.data)
    return res


def test_a_hotfix_value_confirmed_in_game_is_labelled_C(ingest_env):
    path = "Rewards.Expert.rep"
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [(path, 225)], []))
    rebuild(ingest_env)
    ctx = Context.load([], ingest_env.data, ingest_env.hand, hotfix_file=ingest_env.hotfixes)
    assert current(ctx, path) == 225 and ctx.label(path) == "L"
    assert 'rep = "L"' in (ingest_env.data / "Rewards.lua").read_text(encoding="utf-8").split("Expert = ")[1].split("\n")[0]
    ed = hot_editor(ingest_env)
    assert ed.apply("9a-e", [Measured(path, 225, "measured")]) == ([], False)
    assert ed.finish() == ["Data/Overrides.lua"] and ed.conflicts == []
    o = load_overrides(ingest_env.data / "Overrides.lua")[path]
    assert (o.value, o.confidence, o.seen) == (225, "C", {"hotfix": "225", "waylay": "125"})
    assert ledger(ingest_env)[path]["hotfix"] == "hf1"
    rebuild(ingest_env)
    expert = (ingest_env.data / "Rewards.lua").read_text(encoding="utf-8").split("Expert = ")[1].split("\n")[0]
    assert "rep = 225" in expert and 'rep = "' not in expert
    ed = hot_editor(ingest_env)                  # confirmed: a second run changes nothing
    assert ed.apply("9a-e", [Measured(path, 225, "measured")]) == ([], False)
    assert ed.finish() == []


def test_a_hotfix_value_measured_at_L_gets_an_override_too(ingest_env):
    path = "Rewards.Expert.pouchCopper"
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [(path, 18000)], []))
    ctx = Context.load([], ingest_env.data, ingest_env.hand, hotfix_file=ingest_env.hotfixes)
    assert ctx.label(path) == "L"            # write_hotfixes labels every set value L
    ed = hot_editor(ingest_env)
    assert ed.apply("9.11", [Measured(path, 18000, "mean", "C")])[0] == []
    ed.finish()
    assert load_overrides(ingest_env.data / "Overrides.lua")[path].seen["hotfix"] == "18000"
