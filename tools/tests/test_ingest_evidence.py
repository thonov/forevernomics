from pathlib import Path

import pytest

from gendata.ingest.evidence import Archive, collect, fn_fields, str_keys
from gendata.model import GenError

FIX = Path(__file__).parent / "fixtures"


def test_fn_fields():
    assert fn_fields('FN P04 map=1434 real="Stranglethorn Vale" sub="Booty Bay" npc=nil') == (
        "P04", {"map": "1434", "real": "Stranglethorn Vale", "sub": "Booty Bay", "npc": "nil"})


def test_str_keys():
    assert str_keys({1: {2587: [{3: 4}]}, "a": [1]}) == {"1": {"2587": [{"3": 4}]}, "a": [1]}


def test_collect_reads_both_files():
    recs = collect(FIX / "devwatch" / "WTF")
    kinds = sorted(r["kind"] for r in recs)
    assert kinds == ["answer", "change", "error", "probe", "probe", "session"]
    probe = next(r for r in recs if r["kind"] == "probe")
    assert (probe["char"], probe["realm"], probe["build"], probe["faction"]) == ("Thon", "Realm", "1.60.1.71139", "Horde")
    assert probe["id"] is None and probe["session"] is None
    ans = next(r for r in recs if r["kind"] == "answer")
    assert ans["key"] == "Thon-Realm|1796100000-3" and ans["session"] == 1796100000 and ans["build"] == "1.60.1.71139"
    assert ans["data"] == {"row": "6", "subject": "264136", "choice": "can"}
    err = next(r for r in recs if r["kind"] == "error")
    assert err["key"] == "err|1796100000-e1" and err["session"] == 1796100000 and err["char"] is None
    assert err["data"]["msg"].endswith("fixture error") and err["data"]["count"] == 1


def test_archive_merge_is_append_only(tmp_path):
    a = Archive.load(tmp_path / "evidence.json")
    recs = collect(FIX / "devwatch" / "WTF")
    assert len(a.merge(recs)) == 6
    a.save()
    b = Archive.load(tmp_path / "evidence.json")
    assert b.merge(recs) == []
    changed = dict(recs[0], data={"other": 1})
    assert b.merge([changed]) == [] and b.records[0]["data"] != {"other": 1}


def test_unreadable_file_is_named(tmp_path):
    p = tmp_path / "WTF/Account/A/SavedVariables/!ForevernomicsDev.lua"
    p.parent.mkdir(parents=True)
    p.write_text("ForevernomicsDevDB = f()", encoding="utf-8")
    with pytest.raises(GenError, match=r"!ForevernomicsDev\.lua:1: "):
        collect(tmp_path / "WTF")
