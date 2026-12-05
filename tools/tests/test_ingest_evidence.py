import re
import shutil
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
    assert b.merge([changed]) == []
    kept = {r["key"]: r for r in b.records}[recs[0]["key"]]
    assert kept["data"] == recs[0]["data"]
    b.save()
    kept = {r["key"]: r for r in Archive.load(tmp_path / "evidence.json").records}[recs[0]["key"]]
    assert kept["data"] == recs[0]["data"]


def test_unreadable_file_is_named(tmp_path):
    p = tmp_path / "WTF/Account/A/SavedVariables/!ForevernomicsDev.lua"
    p.parent.mkdir(parents=True)
    p.write_text("ForevernomicsDevDB = f()", encoding="utf-8")
    with pytest.raises(GenError, match=r"!ForevernomicsDev\.lua:1: "):
        collect(tmp_path / "WTF")


HELPER = "WTF/Account/ACC/SavedVariables/!ForevernomicsDev.lua"

CHANGE = (
    'ForevernomicsDevDB = {\n\t["records"] = {\n\t\t{\n\t\t\t["id"] = "1-1",\n\t\t\t["session"] = 1,\n'
    '\t\t\t["kind"] = "change",\n\t\t\t["t"] = 5,\n\t\t\t["char"] = "Thon",\n\t\t\t["realm"] = "Realm",\n'
    '\t\t\t["faction"] = "Horde",\n\t\t\t["build"] = "b",\n\t\t\t["data"] = {\n'
    '\t\t\t\t["items"] = {\n\t\t\t\t\t[2840] = 3,\n\t\t\t\t},\n\t\t\t},\n\t\t}, -- [1]\n\t},\n}\n'
)
BARE_ERROR = (
    'ForevernomicsDevDB = {\n\t["errors"] = {\n\t\t{\n\t\t\t["id"] = "1-e1",\n\t\t\t["session"] = 1,\n'
    '\t\t\t["t"] = 2,\n\t\t\t["build"] = "b",\n\t\t\t["msg"] = "m",\n\t\t},\n\t},\n}\n'
)


def _wtf_with(tmp_path, helper_text):
    shutil.copytree(FIX / "devwatch" / "WTF", tmp_path / "WTF")
    (tmp_path / HELPER).write_text(helper_text, encoding="utf-8", newline="\n")
    return tmp_path / "WTF"


def test_fresh_records_equal_archived_copy(tmp_path):
    recs = collect(_wtf_with(tmp_path, CHANGE))
    ch = next(r for r in recs if r["kind"] == "change")
    assert ch["data"] == {"items": {"2840": 3}}
    a = Archive.load(tmp_path / "e.json")
    a.merge(recs)
    a.save()
    saved = {r["key"]: r for r in Archive.load(tmp_path / "e.json").records}
    assert all(saved[r["key"]] == r for r in recs)


def test_error_defaults(tmp_path):
    err = next(r for r in collect(_wtf_with(tmp_path, BARE_ERROR)) if r["kind"] == "error")
    assert err["data"] == {"msg": "m", "stack": "", "count": 1}


def test_probe_key_and_line_count():
    probes = [r for r in collect(FIX / "devwatch" / "WTF") if r["kind"] == "probe"]
    assert all(re.fullmatch(r"probe\|Thon-Realm\|\d+\|[0-9a-f]{8}", r["key"]) for r in probes)
    assert [len(r["data"]["lines"]) for r in probes] == [14, 14]


def test_probe_run_without_t_sorts_last(tmp_path):
    wtf = tmp_path / "WTF"
    shutil.copytree(FIX / "devwatch" / "WTF", wtf)
    f = next(wtf.glob("Account/*/*/*/SavedVariables/Forevernomics.lua"))
    text = f.read_text(encoding="utf-8").replace('["t"] = 1796078294,\n', "")
    f.write_text(text, encoding="utf-8", newline="\n")
    recs = collect(wtf)
    assert any(r["t"] is None for r in recs)
    a = Archive.load(tmp_path / "e.json")
    a.merge(recs)
    assert a.records[-1]["t"] is None


def test_save_is_atomic_and_reloads_equal(tmp_path):
    a = Archive.load(tmp_path / "sub" / "evidence.json")
    a.merge(collect(FIX / "devwatch" / "WTF"))
    a.save()
    assert sorted(p.name for p in (tmp_path / "sub").iterdir()) == ["evidence.json"]
    assert Archive.load(tmp_path / "sub" / "evidence.json").records == a.records
