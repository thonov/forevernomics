import re

import pytest

from gendata import overrides as ov
from gendata.compare import Problem, report, resolve, stub
from gendata.luaemit import lua_inline
from gendata.model import GenError, SourceData
from gendata.overrides import Override, parse_overrides

CRATE_FIELDS = frozenset({"name", "tier", "level", "favor", "options"})


def crate(name="Crate", tier="Expert", level=20, favor=15, options=None):
    rec = {"name": name, "tier": tier, "level": level, "favor": favor}
    if options is not None:
        rec["options"] = options
    return rec


def mk(name, crates, fields=CRATE_FIELDS):
    return SourceData(name, {"Crates": crates}, {"Crates": frozenset(fields)})


def pair(w_crates, y_crates):
    return [
        mk("warlune", w_crates),
        mk("waylay", y_crates, CRATE_FIELDS | {"quality"}),
    ]


def test_agreeing_sources_merge():
    res = resolve("Crates", pair({248690: crate()}, {248690: crate()}), {})
    assert res.problems == []
    assert res.records == {248690: crate()}
    assert res.conf == {} and res.used == set() and res.warnings == []


def test_value_mismatch():
    res = resolve("Crates", pair({248690: crate(level=20)}, {248690: crate(level=21)}), {})
    assert [p.text for p in res.problems] == ["MISMATCH Crates.248690.level warlune=20 waylay=21"]
    assert res.problems[0].kind == "MISMATCH"
    assert res.records[248690]["level"] == 20


def test_nil_vs_value_is_a_mismatch():
    res = resolve("Crates", pair({248690: crate(favor=None)}, {248690: crate(favor=15)}), {})
    assert [p.text for p in res.problems] == ["MISMATCH Crates.248690.favor warlune=nil waylay=15"]
    assert res.problems[0].first_value == 15


def test_list_order_matters():
    a = crate(options=[[1, 2], [3]])
    b = crate(options=[[3], [1, 2]])
    res = resolve("Crates", pair({248697: a}, {248697: b}), {})
    assert [p.path for p in res.problems] == ["Crates.248697.options"]


def test_ignored_name_takes_primary():
    res = resolve("Crates", pair({1: crate(name="Alpha")}, {1: crate(name="Beta")}), {})
    assert res.problems == []
    assert res.records[1]["name"] == "Alpha"


def test_single_source_field_passes_through():
    y = crate()
    y["quality"] = "common"
    res = resolve("Crates", pair({1: crate()}, {1: y}), {})
    assert res.problems == []
    assert res.records[1]["quality"] == "common"


def test_record_missing_in_one_source():
    res = resolve("Crates", pair({}, {248700: crate()}), {})
    assert [p.text for p in res.problems] == ["MISMATCH Crates.248700 warlune=absent waylay=present"]
    assert 248700 in res.records
    assert res.problems[0].first_value is True


def writs_sources(covering_keys=(264011, 264136)):
    fields = {"Writs": frozenset({"gold"})}
    rec = {k: {"gold": 1} for k in covering_keys}
    warlune = SourceData("warlune", {"Writs": dict(rec)}, fields)
    waylay = SourceData("waylay", {"Writs": dict(rec)}, fields)
    hand = SourceData(
        "hand",
        {"Writs": {264136: {"faction": "Horde"}}},
        {"Writs": frozenset({"faction"})},
        frozenset({"Writs"}),
    )
    return [warlune, waylay, hand]


def test_partial_source_adds_fields_without_presence_checks():
    res = resolve("Writs", writs_sources(), {})
    assert res.problems == []
    assert res.records[264136]["faction"] == "Horde"
    assert "faction" not in res.records[264011]


def test_partial_record_without_covering_record_is_ignored():
    res = resolve("Writs", writs_sources(covering_keys=(264011,)), {})
    assert 264136 not in res.records
    assert res.problems == []
    assert res.warnings == ["ignored hand record Writs.264136 (no record in warlune, waylay)"]


def test_partial_sources_share_a_field_name_on_different_records():
    a = SourceData(
        "a",
        {"Rewards": {"receipt": {"favor": 15}, "currency": {"hordeFaction": 2587}}},
        {"Rewards": frozenset({"favor", "hordeFaction"})},
        frozenset({"Rewards"}),
    )
    b = SourceData(
        "b",
        {"Rewards": {"currency": {"favorCurrency": 3402}, "silver": {"favor": 50}}},
        {"Rewards": frozenset({"favor", "favorCurrency"})},
        frozenset({"Rewards"}),
    )
    res = resolve("Rewards", [a, b], {})
    assert res.problems == []
    assert res.records["currency"] == {"hordeFaction": 2587, "favorCurrency": 3402}
    assert res.records["silver"] == {"favor": 50}
    assert res.records["receipt"] == {"favor": 15}


FAVOR_OV = Override("Crates.248690.favor", 15, "L", "r", {"warlune": "nil", "waylay": "15"})


def favor_sources(waylay_favor=15):
    return pair({248690: crate(favor=None)}, {248690: crate(favor=waylay_favor)})


def test_override_settles_mismatch():
    res = resolve("Crates", favor_sources(), {FAVOR_OV.path: FAVOR_OV})
    assert res.problems == []
    assert res.records[248690]["favor"] == 15
    assert res.conf == {"Crates.248690.favor": "L"}
    assert res.used == {"Crates.248690.favor"}


def test_override_with_changed_sources_needs_review():
    res = resolve("Crates", favor_sources(16), {FAVOR_OV.path: FAVOR_OV})
    assert [p.text for p in res.problems] == [
        "REVIEW Crates.248690.favor seen warlune=nil waylay=15 now warlune=nil waylay=16"
    ]
    assert res.problems[0].kind == "REVIEW"
    assert FAVOR_OV.path not in res.used


def test_override_on_agreeing_path_pins_value():
    opts = [[1, 2], [3]]
    o = Override(
        "Crates.248697.options", opts, "L", "r",
        {"warlune": lua_inline(opts), "waylay": lua_inline(opts)},
    )
    srcs = pair({248697: crate(options=opts)}, {248697: crate(options=opts)})
    res = resolve("Crates", srcs, {o.path: o})
    assert res.problems == []
    assert res.conf["Crates.248697.options"] == "L"
    assert res.used == {o.path}


def test_override_for_unknown_path():
    o = Override("Crates.999999.favor", 1, "L", "r", {})
    res = resolve("Crates", pair({1: crate()}, {1: crate()}), {o.path: o})
    assert [p.text for p in res.problems] == ["UNKNOWN Crates.999999.favor (no source has this path)"]
    assert res.problems[0].kind == "UNKNOWN"


def test_override_for_other_table_is_ignored():
    o = Override("Writs.1.gold", 1, "L", "r", {})
    res = resolve("Crates", pair({1: crate()}, {1: crate()}), {o.path: o})
    assert res.problems == [] and res.used == set()


def rec_override(value, label="C"):
    return Override("Crates.248700", value, label, "r", {"warlune": "absent", "waylay": "present"})


def test_record_override_false_drops_record():
    srcs = pair({}, {248700: crate()})
    res = resolve("Crates", srcs, {"Crates.248700": rec_override(False)})
    assert 248700 not in res.records
    assert res.problems == []
    res = resolve("Crates", srcs, {"Crates.248700": rec_override(True)})
    assert 248700 in res.records
    assert res.problems == []
    assert res.used == {"Crates.248700"}


@pytest.mark.parametrize("bad", [0, "false", 1])
def test_record_override_value_must_be_bool(bad):
    srcs = pair({}, {248700: crate()})
    with pytest.raises(GenError) as e:
        resolve("Crates", srcs, {"Crates.248700": rec_override(bad)})
    assert str(e.value) == (
        "Data/Overrides.lua: Crates.248700: record override value must be true or false"
    )


def test_record_override_label_is_recorded():
    srcs = pair({}, {248700: crate()})
    res = resolve("Crates", srcs, {"Crates.248700": rec_override(True, "L")})
    assert res.conf == {"Crates.248700": "L"}


def test_conf_for_applies_without_override():
    res = resolve(
        "Writs", writs_sources(), {}, conf_for=lambda p: "U" if p == "Writs.264136.faction" else "C"
    )
    assert res.conf == {"Writs.264136.faction": "U"}


def test_unresolved_record_mismatch_keeps_record():
    res = resolve("Crates", pair({2: crate()}, {1: crate()}), {})
    assert sorted(res.records) == [1, 2]
    assert len(res.problems) == 2


def mismatch_problem():
    res = resolve("Crates", favor_sources(), {})
    (p,) = res.problems
    return p


def test_stub_text():
    assert stub(mismatch_problem()) == (
        '  ["Crates.248690.favor"] = { value = 15, confidence = "?", reason = "TODO", '
        'seen = { warlune = "nil", waylay = "15" } },'
    )


def string_problem():
    res = resolve("Crates", pair({248690: crate(tier="Expert")}, {248690: crate(tier="Artisan")}), {})
    (p,) = res.problems
    return p


def test_stub_string_values_are_escaped_literals():
    p = string_problem()
    assert p.path == "Crates.248690.tier"
    assert 'seen = { warlune = "\\"Expert\\"", waylay = "\\"Artisan\\"" }' in stub(p)
    assert 'value = "Expert"' in stub(p)


def test_stub_round_trips_through_parse_overrides():
    p = string_problem()
    line = stub(p).replace('"?"', '"L"')

    def wrap(entry):
        return ov.TEMPLATE.replace("ns.Data.Overrides = {\n", "ns.Data.Overrides = {\n" + entry + "\n")

    with pytest.raises(GenError, match=re.escape("%s: reason still TODO" % p.path)):
        parse_overrides(wrap(line))
    got = parse_overrides(wrap(line.replace('"TODO"', '"checked in game"')))
    assert got[p.path].seen == p.seen
    assert got[p.path].value == "Expert"


def test_stub_with_no_value_writes_nil():
    p = Problem("UNKNOWN", "Crates.1.favor", "UNKNOWN Crates.1.favor (no source has this path)", {}, None)
    assert "value = nil" in stub(p)


def test_report_sorted_by_path():
    a = Problem("MISMATCH", "Crates.2.level", "MISMATCH Crates.2.level a=1 b=2", {}, 1)
    b = Problem("MISMATCH", "Crates.1.level", "MISMATCH Crates.1.level a=1 b=2", {}, 1)
    assert report([a, b]) == "MISMATCH Crates.1.level a=1 b=2\nMISMATCH Crates.2.level a=1 b=2"


# --- hotfix layer ---

def hotlog(*sets, id_="hf1", at=100, affects=()):
    from gendata.hotfixes import Hotfix, HotfixLog, HotfixSet

    return HotfixLog((Hotfix(id_, at, "notes url", "", tuple(HotfixSet(*s) for s in sets),
                             tuple(affects)),), "text")


def rewards_sources(rep=75):
    waylay = SourceData(
        "waylay",
        {"Rewards": {"Journeyman": {"rep": rep, "pouchCopper": 3486}}},
        {"Rewards": frozenset({"rep", "pouchCopper"})},
        frozenset({"Rewards"}),
    )
    hand = SourceData(
        "hand",
        {"Rewards": {"Journeyman": {"pouchItem": 1}}},
        {"Rewards": frozenset({"pouchItem"})},
        frozenset({"Rewards"}),
    )
    return [waylay, hand]


def test_hotfix_value_wins_over_agreeing_sources():
    log = hotlog(("Crates.248690.level", 25, "L", "20"))
    res = resolve("Crates", pair({248690: crate()}, {248690: crate()}), {}, hotfixes=log)
    assert res.problems == [] and res.warnings == []
    assert res.records[248690]["level"] == 25
    assert res.conf == {"Crates.248690.level": "L"}


def test_hotfix_settles_a_mismatch_on_its_path():
    log = hotlog(("Crates.248690.favor", 30, "U", None))
    res = resolve("Crates", favor_sources(), {}, hotfixes=log)
    assert res.problems == []
    assert res.records[248690]["favor"] == 30
    assert res.conf == {"Crates.248690.favor": "U"}


def test_hotfix_conf_label_comes_from_the_entry():
    log = hotlog(("Rewards.Journeyman.rep", 175, "C", "75"))
    res = resolve("Rewards", rewards_sources(), {}, conf_for=lambda p: "U", hotfixes=log)
    assert res.records["Journeyman"]["rep"] == 175
    assert "Rewards.Journeyman.rep" not in res.conf
    assert res.conf["Rewards.Journeyman.pouchCopper"] == "U"


def test_hotfix_creates_a_new_field():
    log = hotlog(("Rewards.Expert.minLevel", 20, "L", None), ("Crates.248690.minLevel", 3, "L", None))
    res = resolve("Rewards", rewards_sources() + [SourceData(
        "w2", {"Rewards": {"Expert": {"rep": 125}}}, {"Rewards": frozenset({"rep"})},
        frozenset({"Rewards"}))], {}, hotfixes=log)
    assert res.problems == []
    assert res.records["Expert"] == {"rep": 125, "minLevel": 20}
    assert res.conf == {"Rewards.Expert.minLevel": "L"}
    res = resolve("Crates", pair({248690: crate()}, {248690: crate()}), {}, hotfixes=log)
    assert res.records[248690]["minLevel"] == 3


def test_hotfix_creates_a_new_rewards_record():
    log = hotlog(("Rewards.youreHired.rep", 3000, "L", None),
                 ("Rewards.youreHired.favor", 25, "L", None))
    res = resolve("Rewards", rewards_sources(), {}, hotfixes=log)
    assert res.problems == []
    assert res.records["youreHired"] == {"rep": 3000, "favor": 25}
    assert res.conf == {"Rewards.youreHired.rep": "L", "Rewards.youreHired.favor": "L"}
    assert list(res.records) == ["Journeyman", "youreHired"]


def test_hotfix_cannot_add_a_record_to_a_covered_table():
    log = hotlog(("Crates.999.favor", 3, "L", None))
    res = resolve("Crates", pair({1: crate()}, {1: crate()}), {}, hotfixes=log)
    assert [(p.kind, p.text) for p in res.problems] == [(
        "HOTFIX", "HOTFIX Crates.999.favor: hotfix hf1 sets a field of record Crates.999, "
                  "which warlune, waylay do not have")]
    assert 999 not in res.records


def test_hotfix_was_guard_all_sources_show_was():
    log = hotlog(("Rewards.Journeyman.rep", 175, "L", "75"))
    res = resolve("Rewards", rewards_sources(75), {}, hotfixes=log)
    assert res.problems == [] and res.warnings == []
    assert res.records["Journeyman"]["rep"] == 175


def test_hotfix_was_guard_source_caught_up_warns():
    log = hotlog(("Rewards.Journeyman.rep", 175, "L", "75"))
    res = resolve("Rewards", rewards_sources(175), {}, hotfixes=log)
    assert res.problems == []
    assert res.warnings == ["hotfix hf1 Rewards.Journeyman.rep: value now in waylay; move the path from set to affects"]
    assert res.records["Journeyman"]["rep"] == 175


def test_hotfix_was_guard_other_value_is_a_problem():
    log = hotlog(("Rewards.Journeyman.rep", 175, "L", "75"))
    res = resolve("Rewards", rewards_sources(80), {}, hotfixes=log)
    assert [(p.kind, p.path, p.text) for p in res.problems] == [(
        "HOTFIX", "Rewards.Journeyman.rep",
        "HOTFIX Rewards.Journeyman.rep: hotfix hf1 expects was=75 or 175 but sources show waylay=80")]
    assert res.problems[0].seen == {"waylay": "80"}


def test_hotfix_was_guard_counts_a_missing_field_as_nil():
    log = hotlog(("Crates.248690.favor", 30, "U", "15"))
    res = resolve("Crates", favor_sources(), {}, hotfixes=log)
    assert [p.text for p in res.problems] == [
        "HOTFIX Crates.248690.favor: hotfix hf1 expects was=15 or 30 but sources show warlune=nil"]


def test_hotfix_without_was_has_no_guard():
    log = hotlog(("Rewards.Journeyman.rep", 175, "L", None))
    res = resolve("Rewards", rewards_sources(175), {}, hotfixes=log)
    assert res.problems == [] and res.warnings == []


def test_override_on_hotfixed_path_needs_review_until_seen_has_hotfix():
    log = hotlog(("Crates.248690.favor", 30, "U", None))
    res = resolve("Crates", favor_sources(), {FAVOR_OV.path: FAVOR_OV}, hotfixes=log)
    assert [(p.kind, p.text) for p in res.problems] == [(
        "REVIEW",
        "REVIEW Crates.248690.favor seen warlune=nil waylay=15 now warlune=nil waylay=15 hotfix=30")]
    assert res.problems[0].seen == {"warlune": "nil", "waylay": "15", "hotfix": "30"}
    o = Override(FAVOR_OV.path, 25, "C", "measured",
                 {"warlune": "nil", "waylay": "15", "hotfix": "30"})
    res = resolve("Crates", favor_sources(), {o.path: o}, hotfixes=log)
    assert res.problems == []
    assert res.records[248690]["favor"] == 25
    assert res.conf == {}
    assert res.used == {o.path}


def test_override_on_a_hotfix_created_field_needs_review_then_applies():
    log = hotlog(("Rewards.youreHired.rep", 3000, "L", None))
    o = Override("Rewards.youreHired.rep", 3100, "C", "measured", {"hotfix": "3000"})
    res = resolve("Rewards", rewards_sources(), {o.path: o}, hotfixes=log)
    assert res.problems == []
    assert res.records["youreHired"]["rep"] == 3100


def test_hotfix_for_another_table_is_ignored():
    log = hotlog(("Rewards.Journeyman.rep", 175, "L", "75"))
    res = resolve("Crates", pair({1: crate()}, {1: crate()}), {}, hotfixes=log)
    assert res.problems == [] and res.records == {1: crate()}
