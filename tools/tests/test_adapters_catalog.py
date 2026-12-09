import json
import shutil
from pathlib import Path

import pytest

from gendata.adapters import warlune, waylay
from gendata.model import GenError
from gendata.sources import load_pins, require_cached

FIX = Path(__file__).resolve().parent / "fixtures"
CACHE = FIX / "cache"


def _root(name, cache=CACHE):
    _, pins = load_pins(FIX / "sources.json")
    pin = pins[name]
    require_cached(pin, cache, verify=False)
    return Path(cache) / pin.name / pin.ref


def _edited(tmp_path, name, file, edit):
    """Copy the fixture cache into tmp_path, apply edit(doc) to one file, return the root."""
    cache = tmp_path / "cache"
    shutil.copytree(CACHE, cache)
    root = _root(name, cache)
    path = root / file
    doc = json.loads(path.read_text(encoding="utf-8"))
    edit(doc)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8", newline="\n")
    return root


def _record(records, key, rid):
    return next(r for r in records if r[key] == rid)


def test_warlune_crate_record():
    data = warlune.load_catalog(_root("warlune"))
    assert data.tables["Crates"][248697] == {
        "name": "Waylaid Crate: Artisan Ore", "tier": "Artisan", "level": 35, "favor": None,
        "options": [{"item": 7911, "qty": 10}, {"item": 10620, "qty": 20}, {"item": 11370, "qty": 20}],
    }
    assert data.tables["Crates"][248690]["favor"] is None
    assert data.tables["Crates"][248682]["favor"] == 5


def test_warlune_writs():
    data = warlune.load_catalog(_root("warlune"))
    writs = data.tables["Writs"]
    assert writs[264037] == {
        "name": "Craftsman's Writ: Crafted Solid Shot", "quest": 94237, "tier": "Journeyman",
        "rep": 75, "item": 8069, "qty": 200,
    }
    assert writs[264089]["tier"] == "Expert"
    assert writs[264011]["quest"] == 94004
    assert data.meta["clientBuild"] == "1.60.1.70009"


def test_warlune_source_shape():
    data = warlune.load_catalog(_root("warlune"))
    assert data.name == "warlune"
    assert data.partial == frozenset()
    assert data.provides == {
        "Crates": frozenset({"name", "tier", "level", "favor", "options"}),
        "Writs": frozenset({"name", "quest", "tier", "item", "qty"}),
    }
    assert sorted(data.tables["Crates"]) == [248682, 248690, 248697]
    assert sorted(data.tables["Writs"]) == [264011, 264037, 264089]


def test_warlune_unknown_rep_is_rejected(tmp_path):
    def edit(doc):
        _record(doc["writs"], "id", 264037)["rep"] = 80

    root = _edited(tmp_path, "warlune", "data/catalog.json", edit)
    with pytest.raises(GenError) as e:
        warlune.load_catalog(root)
    assert str(e.value) == "warlune data/catalog.json: writ 264037: unknown rep 80"


@pytest.mark.parametrize("rep, tier", [(75, "Journeyman"), (175, "Journeyman"), (225, "Expert"),
                                       (300, "Artisan"), (200, "Artisan")])
def test_warlune_accepts_old_and_hotfixed_writ_rep(tmp_path, rep, tier):
    def edit(doc):
        _record(doc["writs"], "id", 264037)["rep"] = rep

    root = _edited(tmp_path, "warlune", "data/catalog.json", edit)
    assert warlune.load_catalog(root).tables["Writs"][264037]["tier"] == tier


def test_warlune_missing_field_is_named(tmp_path):
    def edit(doc):
        del _record(doc["writs"], "id", 264089)["targetId"]

    root = _edited(tmp_path, "warlune", "data/catalog.json", edit)
    with pytest.raises(GenError) as e:
        warlune.load_catalog(root)
    assert str(e.value) == "warlune data/catalog.json: writ 264089: missing field 'targetId'"


def test_waylay_crate_record():
    data = waylay.load(_root("waylay"))
    assert data.tables["Crates"][248690] == {
        "name": "Waylaid Crate: Earthly Expert Herbs", "tier": "Expert", "level": 20,
        "quality": "common", "favor": 15,
        "options": [{"item": 3357, "qty": 20}, {"item": 3818, "qty": 10},
                    {"item": 3821, "qty": 10}, {"item": 3358, "qty": 10}],
    }
    assert data.tables["Crates"][248697]["favor"] == 20
    assert data.tables["Crates"][248682]["favor"] == 5


def test_waylay_writ_matches_warlune():
    wl = warlune.load_catalog(_root("warlune"))
    wy = waylay.load(_root("waylay"))
    assert wy.tables["Writs"][264037] == wl.tables["Writs"][264037]
    assert sorted(wy.tables["Writs"]) == [264011, 264037, 264089]


def test_waylay_writ_with_two_requirements_is_rejected(tmp_path):
    def edit(doc):
        w = _record(doc["writs"], "itemId", 264037)
        w["requires"].append({"itemId": 8068, "name": "Crafted Light Shot", "qty": 200})

    root = _edited(tmp_path, "waylay", "data/writs.json", edit)
    with pytest.raises(GenError) as e:
        waylay.load(root)
    assert str(e.value) == "waylay data/writs.json: writ 264037: expected 1 required item, found 2"


def test_waylay_writ_rep_must_match_its_tier(tmp_path):
    def edit(doc):
        _record(doc["writs"], "itemId", 264089)["rep"] = 225

    root = _edited(tmp_path, "waylay", "data/writs.json", edit)
    with pytest.raises(GenError) as e:
        waylay.load(root)
    assert str(e.value) == ("waylay data/writs.json: writ 264089: rep 225 differs from "
                            "writRepByTier.Expert 125")


def test_waylay_writ_tier_must_be_known(tmp_path):
    def edit(doc):
        _record(doc["writs"], "itemId", 264089)["tier"] = "Master"

    root = _edited(tmp_path, "waylay", "data/writs.json", edit)
    with pytest.raises(GenError) as e:
        waylay.load(root)
    assert str(e.value) == "waylay data/writs.json: writ 264089: unknown tier Master"


def test_waylay_rewards():
    data = waylay.load(_root("waylay"))
    rewards = data.tables["Rewards"]
    assert rewards["Artisan"] == {"rep": 200, "pouchCopper": 15047}
    assert rewards["Journeyman"] == {"rep": 75, "pouchCopper": 3486}
    assert rewards["Expert"] == {"rep": 125, "pouchCopper": 7509}
    assert rewards["receipt"] == {"item": 262902, "favor": 15, "rep": 50, "minStanding": "Friendly"}
    assert rewards["firstCrate"] == {"rep": 2000, "favor": 50}
    assert rewards["currency"] == {"allianceFaction": 2586, "hordeFaction": 2587}


def test_waylay_source_shape():
    data = waylay.load(_root("waylay"))
    assert data.name == "waylay"
    assert data.partial == frozenset({"Rewards"})
    assert data.provides == {
        "Crates": frozenset({"name", "tier", "level", "quality", "favor", "options"}),
        "Writs": frozenset({"name", "quest", "tier", "item", "qty"}),
        "Rewards": frozenset({"rep", "pouchCopper", "item", "favor", "minStanding",
                              "allianceFaction", "hordeFaction"}),
    }


def test_missing_field_is_named(tmp_path):
    def edit(doc):
        del _record(doc["crates"], "itemId", 248690)["options"]

    root = _edited(tmp_path, "waylay", "data/crates.json", edit)
    with pytest.raises(GenError) as e:
        waylay.load(root)
    assert str(e.value) == "waylay data/crates.json: crate 248690: missing field 'options'"


def test_waylay_missing_reward_field_is_named(tmp_path):
    def edit(doc):
        del doc["coinPouchCopper"]["Expert"]

    root = _edited(tmp_path, "waylay", "data/faction.json", edit)
    with pytest.raises(GenError) as e:
        waylay.load(root)
    assert str(e.value) == "waylay data/faction.json: coinPouchCopper: missing field 'Expert'"


def test_integral_float_is_coerced_to_int(tmp_path):
    def edit(doc):
        _record(doc["crates"], "itemId", 248690)["options"][0]["qty"] = 20.0

    root = _edited(tmp_path, "waylay", "data/crates.json", edit)
    qty = waylay.load(root).tables["Crates"][248690]["options"][0]["qty"]
    assert qty == 20 and type(qty) is int


@pytest.mark.parametrize("bad", ["20", 20.5, True])
def test_non_integer_is_rejected(tmp_path, bad):
    def edit(doc):
        _record(doc["crates"], "id", 248697)["level"] = bad

    root = _edited(tmp_path, "warlune", "data/catalog.json", edit)
    with pytest.raises(GenError) as e:
        warlune.load_catalog(root)
    assert str(e.value) == f"warlune data/catalog.json: crate 248697: field 'level' is not an integer: {bad!r}"
