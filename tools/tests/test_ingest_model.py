import pytest

from devwatch_util import error, record
from gendata import checks
from gendata.ingest.context import Context
from gendata.ingest.model import as_list, combine
from gendata.model import GenError


def test_combine_precedence():
    assert combine([]) == "open"
    assert combine(["open", "pass", "unattributed"]) == "pass"
    assert combine(["pass", "differs"]) == "differs"
    assert combine(["differs", "needs you"]) == "needs you"
    assert combine(["open", "unattributed"]) == "unattributed"


def test_as_list():
    assert as_list({}) == [] and as_list(None) == [] and as_list([1]) == [1]
    assert as_list({"2": "b", "1": "a"}) == ["a", "b"]
    assert as_list({2: "b", 1: "a"}) == ["a", "b"]


def test_record_helpers_match_the_collected_shape():
    r = record("answer", {"currencies": {3402: "x"}}, t=5, n=2)
    assert (r["id"], r["session"], r["data"]) == ("5-2", 5, {"currencies": {"3402": "x"}})
    e = error("boom", session=5, n=1)
    assert (e["key"], e["kind"], e["faction"], e["data"]) == ("err|5-e1", "error", None, {"msg": "boom", "stack": "", "count": 1})


def test_context_splits_builds(ingest_env):
    recs = [record("answer", {}, n=1), record("answer", {}, n=2, build="1.60.1.71309"),
            dict(record("probe", {}, n=3), build=None)]
    for r in recs: r["key"] = r["id"]
    ctx = Context.load(recs, ingest_env.data, ingest_env.hand)
    assert ctx.build == "1.60.1.fixture"
    assert [r["id"] for r in ctx.of("answer", "probe")] == [recs[0]["id"], recs[2]["id"]]
    assert [r["id"] for r in ctx.foreign()] == [recs[1]["id"]]
    assert len(ctx.all("answer")) == 2
    assert ctx.char() == {"char": "Thon", "realm": "Realm", "faction": "Horde"}


def test_context_label(ingest_env):
    ctx = Context.load([], ingest_env.data, ingest_env.hand)
    assert ctx.label("Crates.248697.options") == "L"      # fixture override, confidence L
    assert ctx.label("Fees.Horde.cut") == "U"             # hand pattern Fees.*.cut
    assert ctx.label("Crates.248682.favor") == "C"        # no override, no pattern
    assert ctx.char() is None


def test_unknown_milestone():
    with pytest.raises(GenError, match="no checks for milestone m9"):
        checks.load("m9")


def test_make_wtf_round_trips_through_collect(tmp_path):
    from devwatch_util import make_wtf
    from gendata.ingest.evidence import collect
    recs = [record("answer", {"row": "1"}, n=1), record("session", {}, n=2)]
    wtf = make_wtf(tmp_path, recs, errors=[{"id": "1-e1", "session": 1, "t": 1, "build": "b", "msg": "m", "stack": "s"}])
    got = collect(wtf)
    assert sorted(r["kind"] for r in got) == ["answer", "error", "session"]
    assert {r["id"] for r in got if r["kind"] != "error"} == {"1000-1", "1000-2"}
