import pytest

from devwatch_util import error, record, write_hotfixes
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
    assert [r["id"] for r in ctx.of("answer", "probe")] == [recs[0]["id"]]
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
    recs = [record("answer", {"row": "1", "x": None}, n=1), record("session", {}, n=2)]
    errs = [{"id": "1-e1", "session": 1, "t": 1, "build": "b", "msg": "m", "stack": "s"}]
    got = collect(make_wtf(tmp_path, recs, errs))
    helper = [{k: v for k, v in r.items() if k != "key"} for r in got if r["kind"] != "error"]
    assert sorted(helper, key=lambda r: r["id"]) == recs
    (e,) = [r for r in got if r["kind"] == "error"]
    assert e["data"] == {"msg": "m", "stack": "s", "count": 1}


def test_char_prefers_timed_session(ingest_env):
    s = record("session", {}, t=5)
    a = dict(record("answer", {}, t=9, n=2), char="Other", faction="Alliance")
    undated = dict(record("session", {}, t=1, n=3), t=None, char="Nil", faction="Alliance")
    recs = [s, a, undated]
    for r in recs: r["key"] = r["id"]
    ctx = Context.load(recs, ingest_env.data, ingest_env.hand)
    assert ctx.char() == {"char": "Thon", "realm": "Realm", "faction": "Horde"}
    s2 = dict(record("session", {}, t=7, n=4), char="Late")
    s2["key"] = s2["id"]
    ctx = Context.load(recs + [s2], ingest_env.data, ingest_env.hand)
    assert ctx.char()["char"] == "Late"


def test_hand_doc_must_have_confidence(ingest_env):
    ingest_env.hand.write_text('{"fees": {}}', encoding="utf-8")
    with pytest.raises(GenError, match="missing confidence.data"):
        Context.load([], ingest_env.data, ingest_env.hand)


def test_as_list_rejects_non_lists():
    for bad in ({"1": "a", "3": "c"}, {"a": 1}, 5, "x"):
        with pytest.raises(GenError, match="as_list: not a list"):
            as_list(bad)


def test_combine_rejects_unknown_status():
    with pytest.raises(GenError):
        combine(["pass", "bogus"])


@pytest.mark.parametrize("name", ["__init__", "M1", "m1.x", "", "../m1"])
def test_bad_milestone_names(name):
    with pytest.raises(GenError, match="no checks for milestone"):
        checks.load(name)


EQ = "1.60.1.70999"   # listed as equivalent in the fixture wago pin


def test_context_accepts_equivalent_builds(ingest_env):
    recs = [record("answer", {}, n=1), record("answer", {}, n=2, build=EQ),
            record("answer", {}, n=3, build="1.60.1.71309")]
    for r in recs: r["key"] = r["id"]
    ctx = Context.load(recs, ingest_env.data, ingest_env.hand)
    assert ctx.build == "1.60.1.fixture"
    assert ctx.builds == frozenset({"1.60.1.fixture", EQ})
    assert [r["id"] for r in ctx.of("answer")] == [recs[0]["id"], recs[1]["id"]]
    assert [r["id"] for r in ctx.foreign()] == [recs[2]["id"]]


def test_context_without_equivalent_builds(ingest_env):
    meta = ingest_env.data / "Meta.lua"
    text = meta.read_text(encoding="utf-8")
    kept = "\n".join(ln for ln in text.split("\n") if "equivalentBuilds" not in ln)
    assert kept != text
    meta.write_text(kept, encoding="utf-8", newline="\n")
    recs = [record("answer", {}, n=1), record("answer", {}, n=2, build=EQ)]
    for r in recs: r["key"] = r["id"]
    ctx = Context.load(recs, ingest_env.data, ingest_env.hand)
    assert ctx.builds == frozenset({"1.60.1.fixture"})
    assert [r["id"] for r in ctx.foreign()] == [recs[1]["id"]]


# -- hotfix cut-offs ------------------------------------------------------------------------------------------

def test_context_fresh_and_since(ingest_env):
    write_hotfixes(ingest_env.hotfixes,
                   ("old", 500, [], ["Rewards.Expert.pouchCopper"]),
                   ("new", 1000, [("Rewards.Expert.rep", 225)], ["Crates.*.favor"]))
    ctx = Context.load([], ingest_env.data, ingest_env.hand, hotfix_file=ingest_env.hotfixes)
    assert ctx.hotfixes.latest_id("Rewards.Expert.rep") == "new"
    assert (ctx.since("Rewards.Expert.rep"), ctx.since("Rewards.Expert.pouchCopper"),
            ctx.since("Crates.248690.favor"), ctx.since("Rewards.Expert.pouchItem")) == (1000, 500, 1000, None)
    path = "Rewards.Expert.rep"
    assert not ctx.fresh(record("change", {}, t=None), path)      # no time: pre-hotfix
    assert not ctx.fresh(record("change", {}, t=999), path)
    assert ctx.fresh(record("change", {}, t=1000), path)           # exactly at the cut-off: fresh
    assert ctx.fresh(record("change", {}, t=1001), path)
    untouched = "Rewards.Expert.pouchItem"
    assert ctx.fresh(record("change", {}, t=1), untouched)
    assert not ctx.fresh(record("change", {}, t=None), untouched)  # the rule as specified: no time is never fresh
    assert ctx.stale(record("change", {}, t=999), path) and not ctx.stale(record("change", {}, t=None), untouched)


def test_context_without_hotfix_file_has_an_empty_log(ingest_env):
    ctx = Context.load([], ingest_env.data, ingest_env.hand)
    assert ctx.hotfixes.entries == () and ctx.since("Rewards.Expert.rep") is None
    ctx = Context.load([], ingest_env.data, ingest_env.hand, hotfix_file=ingest_env.data / "none.json")
    assert ctx.hotfixes.entries == ()
