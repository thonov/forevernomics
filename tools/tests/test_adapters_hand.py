import json
from pathlib import Path

import pytest

from gendata.adapters import hand
from gendata.model import GenError

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "hand_data.json"
REAL = HERE.parent / "hand_data.json"


def test_rewards_and_faction_writs():
    s = hand.load(FIXTURE).source
    assert s.name == "hand"
    assert s.tables["Rewards"]["Artisan"] == {"pouchItem": 284586, "sealedWrit": 262890}
    assert s.tables["Rewards"]["currency"] == {"favorCurrency": 3402}
    assert s.tables["Rewards"]["silver"] == {"perFavor": 50}
    assert s.tables["Writs"] == {264089: {"faction": "Alliance"}, 264136: {"faction": "Horde"}}
    assert s.partial == {"Rewards", "Writs"}
    assert s.provides["Writs"] == {"faction"}
    assert s.provides["Rewards"] == {"favorCurrency", "perFavor", "pouchItem", "sealedWrit"}


def test_zones_and_fees():
    d = hand.load(FIXTURE)
    assert d.ah_zones == {
        1434: {"house": "Neutral", "zone": "Stranglethorn Vale", "subzone": "Booty Bay"},
        1446: {"house": "Neutral", "zone": "Tanaris", "subzone": "Gadgetzan"},
        1452: {"house": "Neutral", "zone": "Winterspring", "subzone": "Everlook"},
    }
    assert d.fees["Neutral"] == {"cut": 0.15}
    assert d.fees["Alliance"] == {"cut": 0.05}


def test_vendor_items_and_exclusions():
    d = hand.load(FIXTURE)
    assert len(d.vendor_items) == 28
    assert 3372 in d.vendor_items
    assert 3356 not in d.vendor_items
    assert set(d.excluded_spells) == {2881, 20648, 20649, 20650, 22331}
    assert d.text == FIXTURE.read_text(encoding="utf-8")


def test_ids_are_ints():
    s = hand.load(FIXTURE).source
    for k in ("favorCurrency", "perFavor"):
        assert all(type(v) is int for t in s.tables["Rewards"].values() for kk, v in t.items() if kk == k)


def test_confidence_for():
    p = hand.load(FIXTURE).confidence
    assert hand.confidence_for("AHZones.1434.house", p) == "U"
    assert hand.confidence_for("Rewards.Artisan.pouchCopper", p) == "U"
    assert hand.confidence_for("Rewards.Journeyman.pouchCopper", p) == "L"
    assert hand.confidence_for("Rewards.receipt.rep", p) == "L"
    assert hand.confidence_for("Crates.248682.favor", p) == "C"


@pytest.mark.parametrize("patterns,expected", [
    ({"A.*.c": "U", "A.b.c": "L"}, "L"),
    ({"A.*.*": "U", "A.*.c": "L"}, "L"),
    ({"A.b.*": "U", "A.*.c": "L"}, "L"),
    ({"A.*": "U"}, "C"),
])
def test_confidence_precedence(patterns, expected):
    assert hand.confidence_for("A.b.c", patterns) == expected


def test_real_hand_data_loads():
    d = hand.load(REAL)
    rewards = d.source.tables["Rewards"]
    assert {"Journeyman", "Expert", "Artisan"} <= set(rewards)
    assert d.ah_zones
    for z in d.ah_zones.values():
        assert z["house"] == "Neutral"
        assert isinstance(z["zone"], str) and isinstance(z["subzone"], str)
    assert d.source.tables["Writs"]
    assert all(264011 <= k <= 264160 for k in d.source.tables["Writs"])


def _write(tmp_path, mutate):
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    mutate(doc)
    p = tmp_path / "hand_data.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def test_rejects_bad_values(tmp_path):
    p = _write(tmp_path, lambda d: d["ahZones"]["data"]["1434"].update(house="Horde"))
    with pytest.raises(GenError) as e:
        hand.load(p)
    assert str(e.value) == "hand_data.json: ahZones: 1434: house must be Neutral"
    p = _write(tmp_path, lambda d: d["confidence"]["data"].update({"AHZones.*.house": "X"}))
    with pytest.raises(GenError) as e:
        hand.load(p)
    assert str(e.value) == "hand_data.json: confidence: AHZones.*.house: must be C, L or U"


def test_rejects_missing_section_and_bad_faction(tmp_path):
    p = _write(tmp_path, lambda d: d.pop("fees"))
    with pytest.raises(GenError, match="^hand_data.json: fees: missing section$"):
        hand.load(p)
    p = _write(tmp_path, lambda d: d["factionWrits"]["data"].update({"264089": "Neutral"}))
    with pytest.raises(GenError, match="^hand_data.json: factionWrits: 264089: faction must be Alliance or Horde$"):
        hand.load(p)


def _raw(tmp_path, text):
    p = tmp_path / "hand_data.json"
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


def _fixture_text():
    return FIXTURE.read_text(encoding="utf-8")


def test_rejects_duplicate_keys(tmp_path):
    t = _fixture_text().replace('"264136": "Horde"', '"264136": "Horde", "264136": "Alliance"', 1)
    with pytest.raises(GenError) as e:
        hand.load(_raw(tmp_path, t))
    assert str(e.value) == "hand_data.json: factionWrits: 264136: duplicate"
    t = _fixture_text().replace('"Fees.*.cut": "U"', '"Fees.*.cut": "U", "Fees.*.cut": "L"', 1)
    with pytest.raises(GenError) as e:
        hand.load(_raw(tmp_path, t))
    assert str(e.value) == "hand_data.json: confidence: Fees.*.cut: duplicate"
    t = _fixture_text().rstrip().rstrip("}") + ', "fees": {"source": "x", "data": {}}}'
    with pytest.raises(GenError) as e:
        hand.load(_raw(tmp_path, t))
    assert str(e.value) == "hand_data.json: fees: duplicate"


@pytest.mark.parametrize("key", ["264_089", " 264089 ", "+264089", "0264089", "-1"])
def test_rejects_non_canonical_keys(tmp_path, key):
    p = _write(tmp_path, lambda d: d["factionWrits"]["data"].update({key: "Horde"}))
    with pytest.raises(GenError) as e:
        hand.load(p)
    assert str(e.value) == f"hand_data.json: factionWrits: {key}: key must be an integer"
