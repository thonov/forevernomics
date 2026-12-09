import json
from pathlib import Path

import pytest

from gendata.hotfixes import Hotfix, HotfixLog, HotfixSet, load_hotfixes, matches
from gendata.model import GenError

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixtures" / "hotfixes.json"

TABLES = "(Table one of Crates, Writs, Rewards, Recipes, Vendor)"
# 2026-12-09T01:09:00Z and 2026-12-20T12:00:00Z as epoch seconds
AT1 = 1796778540
AT2 = 1797768000


def entry(**kw):
    e = {
        "id": "2026-12-08",
        "at": "2026-12-09T01:09:00Z",
        "source": "https://example.invalid/notes",
        "notes": "writ changes",
        "set": [
            {"path": "Rewards.Journeyman.rep", "was": "75", "value": 175, "confidence": "L"},
            {"path": "Rewards.Expert.minLevel", "value": 20, "confidence": "L"},
        ],
        "affects": ["Crates.248688.favor", "Crates.*.options"],
    }
    e.update(kw)
    return e


def write(tmp_path, doc, name="hotfixes.json"):
    p = tmp_path / name
    p.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return p


def load_one(tmp_path, **kw):
    return load_hotfixes(write(tmp_path, {"hotfixes": [entry(**kw)]}))


def test_good_file(tmp_path):
    p = write(tmp_path, {"hotfixes": [entry()]})
    log = load_hotfixes(p)
    assert log.text == p.read_text(encoding="utf-8")
    assert log.entries == (Hotfix(
        id="2026-12-08", at=AT1, source="https://example.invalid/notes", notes="writ changes",
        set=(HotfixSet("Rewards.Journeyman.rep", 175, "L", "75"),
             HotfixSet("Rewards.Expert.minLevel", 20, "L", None)),
        affects=("Crates.248688.favor", "Crates.*.options")),)


def test_missing_file_is_an_empty_log(tmp_path):
    log = load_hotfixes(tmp_path / "hotfixes.json")
    assert log == HotfixLog((), "")
    assert log.since("Rewards.Journeyman.rep") is None
    assert log.values("Rewards") == {}


def test_fixture_is_an_empty_log():
    log = load_hotfixes(FIXTURE)
    assert log.entries == ()
    assert log.text != ""


def test_notes_set_and_affects_are_optional(tmp_path):
    e = entry()
    del e["notes"], e["affects"]
    log = load_hotfixes(write(tmp_path, {"hotfixes": [e]}))
    assert log.entries[0].notes == "" and log.entries[0].affects == ()
    e = entry()
    del e["set"]
    assert load_hotfixes(write(tmp_path, {"hotfixes": [e]})).entries[0].set == ()


def test_values_may_be_lists_and_strings(tmp_path):
    log = load_one(tmp_path, set=[
        {"path": "Rewards.specialDeliveries.choice", "value": [262888, 262889], "confidence": "L"},
        {"path": "Rewards.writs.rule", "value": "once", "confidence": "C"},
    ])
    assert [s.value for s in log.entries[0].set] == [[262888, 262889], "once"]


@pytest.mark.parametrize("doc, problem", [
    ("[]", "hotfixes.json: expected a JSON object"),
    ("{", "hotfixes.json: cannot read: "),
    ({}, "hotfixes.json: hotfixes: missing"),
    ({"hotfixes": [], "x": 1}, "hotfixes.json: x: unknown key"),
    ({"hotfixes": {}}, "hotfixes.json: hotfixes: must be a list"),
    ({"hotfixes": [1]}, "hotfixes.json: hotfixes[0]: expected an object"),
])
def test_file_errors(tmp_path, doc, problem):
    with pytest.raises(GenError) as e:
        load_hotfixes(write(tmp_path, doc))
    assert str(e.value).startswith(problem)


def test_duplicate_keys_are_refused(tmp_path):
    text = ('{"hotfixes": [{"id": "a", "id": "b", "at": "2026-12-09T01:09:00Z", "source": "s", '
            '"affects": ["Crates.1.favor"]}]}')
    with pytest.raises(GenError) as e:
        load_hotfixes(write(tmp_path, text))
    assert str(e.value) == "hotfixes.json: hotfixes[0].id: duplicate key"


@pytest.mark.parametrize("change, problem", [
    ({"id": ""}, "hotfixes[0].id: must be a non-empty string"),
    ({"id": 3}, "hotfixes[0].id: must be a non-empty string"),
    ({"at": "2026-12-09 01:09:00"}, "hotfixes[0].at: must be YYYY-MM-DDTHH:MM:SSZ (UTC)"),
    ({"at": "2026-13-09T01:09:00Z"}, "hotfixes[0].at: must be YYYY-MM-DDTHH:MM:SSZ (UTC)"),
    ({"at": 1796778540}, "hotfixes[0].at: must be YYYY-MM-DDTHH:MM:SSZ (UTC)"),
    ({"source": ""}, "hotfixes[0].source: must be a non-empty string"),
    ({"notes": 1}, "hotfixes[0].notes: must be a string"),
    ({"extra": 1}, "hotfixes[0].extra: unknown key"),
    ({"set": [], "affects": []}, "hotfixes[0]: needs set or affects"),
    ({"set": {}}, "hotfixes[0].set: must be a list"),
    ({"set": [1]}, "hotfixes[0].set[0]: expected an object"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": 1}]},
     "hotfixes[0].set[0].confidence: must be C, L or U"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": 1, "confidence": "?"}]},
     "hotfixes[0].set[0].confidence: must be C, L or U"),
    ({"set": [{"path": "Rewards.Expert.rep", "confidence": "L"}]},
     "hotfixes[0].set[0].value: missing"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": None, "confidence": "L"}]},
     "hotfixes[0].set[0].value: missing"),
    ({"set": [{"path": "Fees.Neutral.cut", "value": 1, "confidence": "L"}]},
     "hotfixes[0].set[0].path: must name a field, Table.key.field; record-level paths are not allowed " + TABLES),
    ({"set": [{"path": "Rewards.Expert", "value": True, "confidence": "L"}]},
     "hotfixes[0].set[0].path: must name a field, Table.key.field; record-level paths are not allowed " + TABLES),
    ({"set": [{"path": "Writs.1.rep", "value": 1, "confidence": "L"}]},
     "hotfixes[0].set[0].path: writ rep is derived from its tier; set Rewards.<tier>.rep instead"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": 1, "confidence": "L", "was": 75}]},
     "hotfixes[0].set[0].was: must be a string"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": 1, "confidence": "L", "why": "x"}]},
     "hotfixes[0].set[0].why: unknown key"),
    ({"set": [{"path": "Rewards.Expert.rep", "value": 1, "confidence": "L"},
              {"path": "Rewards.Expert.rep", "value": 2, "confidence": "L"}]},
     "hotfixes[0].set[1].path: duplicate in this entry"),
    ({"affects": "Crates.*.favor"}, "hotfixes[0].affects: must be a list"),
    ({"affects": ["Crates..favor"]}, "hotfixes[0].affects[0]: must be dot-separated names or *"),
    ({"affects": ["Crates"]}, "hotfixes[0].affects[0]: must be dot-separated names or *"),
    ({"affects": [3]}, "hotfixes[0].affects[0]: must be dot-separated names or *"),
])
def test_entry_errors(tmp_path, change, problem):
    with pytest.raises(GenError) as e:
        load_one(tmp_path, **change)
    assert str(e.value) == "hotfixes.json: " + problem


@pytest.mark.parametrize("value", [{"a": 1}, [{"a": 1}]])
def test_set_value_with_duplicate_keys_is_refused(tmp_path, value):
    inner = json.dumps(value).replace('"a": 1', '"a": 1, "a": 2')
    text = ('{"hotfixes": [{"id": "a", "at": "2026-12-09T01:09:00Z", "source": "s", "set": '
            '[{"path": "Rewards.x.y", "confidence": "L", "value": %s}]}]}' % inner)
    with pytest.raises(GenError) as e:
        load_hotfixes(write(tmp_path, text))
    assert str(e.value) == "hotfixes.json: hotfixes[0].set[0].value: duplicate key"


def test_ids_are_unique(tmp_path):
    with pytest.raises(GenError) as e:
        load_hotfixes(write(tmp_path, {"hotfixes": [entry(), entry()]}))
    assert str(e.value) == "hotfixes.json: hotfixes[1].id: duplicate id 2026-12-08"


@pytest.mark.parametrize("pattern, path, hit", [
    ("Crates.248688.favor", "Crates.248688.favor", True),
    ("Crates.*.favor", "Crates.248688.favor", True),
    ("Crates.*.favor", "Crates.248688.level", False),
    ("Crates.*", "Crates.248688.favor", False),
    ("Crates.*.favor", "Crates.248688", False),
    ("*.*.*", "Rewards.Expert.rep", True),
])
def test_matches(pattern, path, hit):
    assert matches(pattern, path) is hit


def two_entries(tmp_path):
    later = entry(id="later", at="2026-12-20T12:00:00Z", notes="",
                  set=[{"path": "Rewards.Journeyman.rep", "value": 200, "confidence": "C"}],
                  affects=[])
    # file order is not time order
    return load_hotfixes(write(tmp_path, {"hotfixes": [later, entry()]}))


def test_touching_since_and_latest_id(tmp_path):
    log = two_entries(tmp_path)
    assert [h.id for h in log.touching("Rewards.Journeyman.rep")] == ["later", "2026-12-08"]
    assert log.since("Rewards.Journeyman.rep") == AT2
    assert log.latest_id("Rewards.Journeyman.rep") == "later"
    assert log.since("Rewards.Expert.minLevel") == AT1
    assert log.since("Crates.248688.favor") == AT1
    assert log.latest_id("Crates.9.options") == "2026-12-08"
    assert log.since("Crates.9.favor") is None
    assert log.latest_id("Crates.9.favor") is None
    assert log.touching("Crates.9.favor") == []


def test_values_latest_entry_wins(tmp_path):
    log = two_entries(tmp_path)
    assert log.values("Rewards") == {
        "Rewards.Journeyman.rep": HotfixSet("Rewards.Journeyman.rep", 200, "C", None),
        "Rewards.Expert.minLevel": HotfixSet("Rewards.Expert.minLevel", 20, "L", None),
    }
    assert log.values("Crates") == {}
    assert log.setting("Rewards")["Rewards.Journeyman.rep"][0].id == "later"


def test_same_instant_later_in_file_wins(tmp_path):
    a = entry(id="a", set=[{"path": "Rewards.Expert.rep", "value": 1, "confidence": "L"}], affects=[])
    b = entry(id="b", set=[{"path": "Rewards.Expert.rep", "value": 2, "confidence": "L"}], affects=[])
    log = load_hotfixes(write(tmp_path, {"hotfixes": [a, b]}))
    assert log.values("Rewards")["Rewards.Expert.rep"].value == 2
    assert log.latest_id("Rewards.Expert.rep") == "b"


REPO_LOG = HERE.parents[1] / "tools" / "hotfixes.json"


def test_repo_log_has_the_2026_12_08_entry():
    log = load_hotfixes(REPO_LOG)
    h = next(h for h in log.entries if h.id == "2026-12-08")
    assert h.at == AT1
    assert h.source.startswith("https://news.blizzard.com/")
    got = {s.path: (s.value, s.confidence, s.was) for s in h.set}
    assert got == {
        "Rewards.Journeyman.rep": (175, "L", "75"),
        "Rewards.Expert.rep": (225, "L", "125"),
        "Rewards.Artisan.rep": (300, "L", "200"),
        "Rewards.Journeyman.pouchCopper": (6972, "U", "3486"),
        "Rewards.Expert.pouchCopper": (18773, "U", "7509"),
        "Rewards.Artisan.pouchCopper": (45141, "U", "15047"),
        "Rewards.Expert.minLevel": (20, "L", None),
        "Rewards.Artisan.minLevel": (35, "L", None),
        "Rewards.writs.rule": ("once", "L", None),
        "Rewards.youreHired.rep": (3000, "L", None),
        "Rewards.youreHired.favor": (25, "L", None),
        "Rewards.youreHired.crates": (3, "L", None),
        "Rewards.youreHired.item": (262888, "L", None),
        "Rewards.specialDeliveries.rep": (4000, "L", None),
        "Rewards.specialDeliveries.favor": (30, "L", None),
        "Rewards.specialDeliveries.writs": (3, "L", None),
        "Rewards.specialDeliveries.choice": ([262888, 262889, 262890], "L", None),
    }
    assert set(h.affects) == {"Crates.248688.favor", "Crates.248693.favor", "Crates.248698.favor",
                              "Crates.248707.favor"}
