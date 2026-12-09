import json
import re
from pathlib import Path

import pytest
from devwatch_util import make_wtf, record, write_hotfixes

from gendata import build as build_mod
from gendata import cli
from gendata.build import BuildResult
from gendata.compare import Problem
from gendata.ingest import run as run_mod
from gendata.ingest import checklist_lua
from gendata.ingest.model import Action, Choice, Question, Row, Verdict
from gendata.ingest.run import run_ingest
from gendata.luaread import parse_literal
from gendata.model import GenError

REPO = Path(__file__).resolve().parents[2]


def files(env, lua=False):
    ps = [env.hand, env.checklist_md, *sorted(env.data.glob("*.lua"))] + ([env.checklist_lua] if lua else [])
    return {p: p.read_bytes() for p in ps}


def test_end_to_end_ore_answer(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("session", {"fnLoaded": True, "firstLoaded": True}),
                                     record("answer", {"row": "4", "subject": "248697", "choice": "only-11370"}, n=2)])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0
    assert re.search(r"^PASS +4 +Ore fill", report, re.M)
    line = next(l for l in (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8").splitlines()
                if '"Crates.248697.options"' in l)
    assert 'confidence = "C"' in line
    assert 'id = "4"' in ingest_env.checklist_lua.read_text(encoding="utf-8")
    assert "BUILD ok" in report and "VERIFY ok" in report


def test_ingest_twice_changes_nothing(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("answer", {"row": "4", "subject": "248697", "choice": "both"})])
    run_ingest(ingest_env, "m1")
    before = files(ingest_env, lua=True)
    arch = (ingest_env.state / "evidence.json").read_bytes()
    code, report = run_ingest(ingest_env, "m1")
    assert files(ingest_env, lua=True) == before and (ingest_env.state / "evidence.json").read_bytes() == arch
    assert "CHANGED nothing" in report and re.search(r"^DIFFERS +4 ", report, re.M)


def test_correction_survives_second_run(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("merchant", {"items": [{"item": 3372, "price": 250, "stack": 5}]})])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and re.search(r"^DIFFERS +8 ", report, re.M)
    before = files(ingest_env, lua=True)
    arch = (ingest_env.state / "evidence.json").read_bytes()
    code, report = run_ingest(ingest_env, "m1")
    assert files(ingest_env, lua=True) == before and (ingest_env.state / "evidence.json").read_bytes() == arch
    assert "CHANGED nothing" in report and re.search(r"^DIFFERS +8 ", report, re.M)
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert re.search(r"^\| 8 \|.*\| \[C\] 1\.60\.1\.fixture \(corrected, see Findings\) \|$", md, re.M)
    assert "- [C] 1.60.1.fixture Vendor.3372.price: 40 -> 50 (row 8)" in md


def test_other_build_is_reported_not_applied(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("answer", {"row": "4", "subject": "248697", "choice": "both"},
                                            build="1.60.1.71309")])
    before = files(ingest_env)
    code, report = run_ingest(ingest_env, "m1")
    assert "1 from build 1.60.1.71309, reported only" in report
    assert re.search(r"^OPEN +4 ", report, re.M)
    assert {k: v for k, v in files(ingest_env).items() if k != ingest_env.checklist_md} == \
           {k: v for k, v in before.items() if k != ingest_env.checklist_md}


def test_new_lua_error_exits_3(ingest_env):
    make_wtf(ingest_env.wtf.parent, [], errors=[{
        "id": "1000-e1", "session": 1000, "t": 1000, "build": "1.60.1.fixture",
        "msg": "Interface/AddOns/Forevernomics/Core/Probe.lua:3: boom",
        "stack": "\nInterface/AddOns/Forevernomics/Core/Probe.lua:3: in main chunk", "count": 1}])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "NEW LUA ERRORS (1)" in report
    assert ("  Interface/AddOns/Forevernomics/Core/Probe.lua:3: boom | "
            "Interface/AddOns/Forevernomics/Core/Probe.lua:3: in main chunk") in report
    assert run_ingest(ingest_env, "m1")[0] == 0   # not new the second time


def test_ingest_keeps_crlf_checklist(ingest_env):
    md = ingest_env.checklist_md
    md.write_bytes(md.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    make_wtf(ingest_env.wtf.parent, [record("answer", {"row": "4", "subject": "248697", "choice": "only-11370"})])
    run_ingest(ingest_env, "m1")
    data = md.read_bytes()
    assert b"[C] 1.60.1.fixture" in data and b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")


def test_failed_build_is_retried(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("merchant", {"items": [{"item": 3372, "price": 250, "stack": 5}]})])
    csv = ingest_env.cache / "wago" / "1.60.1.fixture" / "ItemSparse.csv"
    csv.rename(csv.with_suffix(".bak"))
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed" in report
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed" in report   # stale data: rebuilt again, not "BUILD not needed"
    csv.with_suffix(".bak").rename(csv)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and "BUILD ok" in report and "VERIFY ok" in report
    assert "value = 50" in next(l for l in (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8").splitlines()
                                if '"Vendor.3372.price"' in l)


RECIPE = {"profession": "Mining", "recipes": [{"spell": 2659, "item": 2841, "yieldMin": 1, "yieldMax": 1,
          "reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}]}]}


def test_failed_build_in_finish_is_reported(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("recipes", RECIPE)])   # new override paths: finish runs a candidate build
    csv = ingest_env.cache / "wago" / "1.60.1.fixture" / "ItemSparse.csv"
    csv.rename(csv.with_suffix(".bak"))
    ov = (ingest_env.data / "Overrides.lua").read_bytes()
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed: not in cache" in report and "VERIFY" in report
    assert (ingest_env.data / "Overrides.lua").read_bytes() == ov
    assert re.search(r"^NEEDS YOU +7 ", report, re.M)            # its edits were rolled back: not PASS/DIFFERS
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert re.search(r"^\| 7 \|.*\| not yet \(needs you\) \|$", md, re.M) and "(row 7)" not in md   # no Findings line
    csv.with_suffix(".bak").rename(csv)
    code, report = run_ingest(ingest_env, "m1")          # the dropped entries are staged again
    assert code == 0 and "BUILD ok" in report and "VERIFY ok" in report
    assert '"Recipes.2659.yieldMax"' in (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8")


def test_ah_rekey_survives_second_run(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("ah", {"map": 1435, "mapName": "Stranglethorn Vale",
                                                   "zone": "Stranglethorn Vale", "realZone": "Stranglethorn Vale",
                                                   "subZone": "Booty Bay"})])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and re.search(r"^DIFFERS +5a ", report, re.M)
    assert "1435" in json.loads(ingest_env.hand.read_text(encoding="utf-8"))["ahZones"]["data"]
    before = files(ingest_env, lua=True)
    code, report = run_ingest(ingest_env, "m1")
    assert files(ingest_env, lua=True) == before and "CHANGED nothing" in report
    assert re.search(r"^DIFFERS +5a ", report, re.M)


def sale(item, name, price, cut, n):
    return [record("listing", {"item": item, "name": name, "qty": 1, "unitPrice": price, "map": 1454,
                               "subZone": "Orgrimmar"}, t=1000 + n, n=n),
            record("invoice", {"invoiceType": "seller", "itemName": name, "bid": price, "buyout": price, "deposit": 0,
                               "consignment": cut, "count": 1}, t=2000 + n, n=10 + n)]


def test_cut_correction_twice_changes_nothing(ingest_env):
    make_wtf(ingest_env.wtf.parent, sale(2840, "Copper Bar", 10000, 1000, 1) + sale(2589, "Linen Cloth", 500, 50, 2))
    code, report = run_ingest(ingest_env, "m1")
    assert re.search(r"^DIFFERS +9\.3 ", report, re.M) and "sell for 10s or more" not in report
    before = files(ingest_env, lua=True)
    code, report = run_ingest(ingest_env, "m1")
    assert files(ingest_env, lua=True) == before and "CHANGED nothing" in report
    assert re.search(r"^DIFFERS +9\.3 ", report, re.M)


def test_parent_cell_open_until_every_child_done(ingest_env):
    make_wtf(ingest_env.wtf.parent, sale(2840, "Copper Bar", 10000, 500, 1))   # 9.3 pass; 9.7 and 9.11 open
    code, report = run_ingest(ingest_env, "m1")
    assert re.search(r"^PASS +9\.3 ", report, re.M)
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert re.search(r"^\| 9 \|.*\| not yet \|$", md, re.M)
    assert re.search(r"^\| 9\.3 \|.*\| \[C\] 1\.60\.1\.fixture \|$", md, re.M)


def test_checklist_lua_is_valid_lua_data(ingest_env):
    make_wtf(ingest_env.wtf.parent, [])
    run_ingest(ingest_env, "m1")
    body = ingest_env.checklist_lua.read_text(encoding="utf-8").split("ns.Checklist = ", 1)[1]
    t = parse_literal(body)
    assert [r["id"] for r in t["rows"]][:3] == ["1", "2", "3"] and 3402 in t["watch"]["currencies"]
    assert t["watch"]["writs"] == [264136, 264139, 264156, 264159]


def test_checklist_lua_golden():
    q = (Question("264136", "Writ 264136", (Choice("can", "Can accept"), Choice("cannot", "Cannot accept"))),
         Question("264139", "Writ 264139", (Choice("can", "Can accept"), Choice("cannot", "Cannot accept"))))
    rows = [Row("2", "Version", "Press Run", "A", Action("slash", args="version"), None),
            Row("9a-d", "Names", "Press Read", "E", Action("read", reads=(("currency", 3402), ("faction", 2587))), None),
            Row("6", "Faction writs", "Click the result", "C", Action("answer", questions=q), None),
            Row("7", "Recipes", "Open each profession window", "D", Action("passive"), None)]
    verdicts = {"2": Verdict("pass", "ok"), "9a-d": Verdict("open", ""), "6": Verdict("needs you", "Writ 264136"),
                "7": Verdict("open", "compared 0, other recipes 0")}
    watch = {"items": [248767], "currencies": [3402], "factions": [2587], "spells": [1225485], "writs": [264136]}
    got = checklist_lua.render("m1", rows, verdicts, watch, "1.60.1.fixture")
    assert got.encode("utf-8") == (REPO / "tests/fixtures/dev/Checklist.lua").read_bytes()


def test_cli_ingest(ingest_env, capsys):
    make_wtf(ingest_env.wtf.parent, [])
    args = ["ingest", "--wtf", str(ingest_env.wtf), "--sources", str(ingest_env.sources), "--cache",
            str(ingest_env.cache), "--data", str(ingest_env.data), "--hand", str(ingest_env.hand),
            "--state", str(ingest_env.state), "--checklist-md", str(ingest_env.checklist_md),
            "--checklist-lua", str(ingest_env.checklist_lua), "--hotfixes", str(ingest_env.hotfixes),
            "--no-verify-hashes"]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "ingest m1:" in out and "BUILD not needed" in out


def test_ingest_paths_default_hotfixes(tmp_path):
    assert run_mod.IngestPaths.defaults(tmp_path, "m1").hotfixes == REPO / "tools" / "hotfixes.json"


def test_ingest_rebuilds_with_the_hotfix_log(ingest_env):
    ingest_env.hotfixes.write_text(json.dumps({"hotfixes": [{
        "id": "hf1", "at": "2026-12-09T01:09:00Z", "source": "notes",
        "set": [{"path": "Rewards.Journeyman.rep", "value": 175, "confidence": "L", "was": "75"}]}]}),
        encoding="utf-8")
    make_wtf(ingest_env.wtf.parent, VIAL)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and "BUILD ok" in report and "VERIFY ok" in report
    assert "rep = 175" in (ingest_env.data / "Rewards.lua").read_text(encoding="utf-8")
    assert '"Vendor.3372.price"' in (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8")


VIAL = [record("merchant", {"items": [{"item": 3372, "price": 250, "stack": 5}]})]


def generated(env):
    return {n: (env.data / f"{n}.lua").read_bytes() for n in build_mod.GENERATED}


def test_bom_checklist_fails_before_writing(ingest_env):
    make_wtf(ingest_env.wtf.parent, VIAL)
    md = ingest_env.checklist_md
    md.write_bytes(b"\xef\xbb\xbf" + md.read_bytes())
    before = files(ingest_env)
    with pytest.raises(GenError, match="starts with a UTF-8 BOM"):
        run_ingest(ingest_env, "m1")
    assert files(ingest_env) == before and not ingest_env.state.exists() and not ingest_env.checklist_lua.exists()


def test_missing_checklist_fails_before_writing(ingest_env):
    make_wtf(ingest_env.wtf.parent, VIAL)
    ingest_env.checklist_md.unlink()
    before = {p: p.read_bytes() for p in [ingest_env.hand, *ingest_env.data.glob("*.lua")]}
    with pytest.raises(GenError, match="cannot read"):
        run_ingest(ingest_env, "m1")
    assert {p: p.read_bytes() for p in [ingest_env.hand, *ingest_env.data.glob("*.lua")]} == before
    assert not ingest_env.state.exists()


def test_md_error_is_reported_after_writing_the_rest(ingest_env):
    make_wtf(ingest_env.wtf.parent, VIAL)
    md = ingest_env.checklist_md
    md.write_bytes(md.read_bytes().replace(b"<!-- /devwatch:evidence-B -->", b""))
    before = md.read_bytes()
    code, report = run_ingest(ingest_env, "m1")
    lines = report.splitlines()
    assert code == 3 and lines[-1].startswith("MD failed: checklist: ") and lines[-2] == "VERIFY ok"
    assert md.read_bytes() == before and 'id = "8"' in ingest_env.checklist_lua.read_text(encoding="utf-8")
    assert (ingest_env.state / "last-report.txt").read_text(encoding="utf-8") == report + "\n"


def test_dropped_edit_after_finish_error_needs_you(ingest_env, monkeypatch):
    make_wtf(ingest_env.wtf.parent, VIAL)

    def finish(self):
        self.dropped.append(("8", "Vendor.3372.price: dropped for the test"))
        raise GenError("boom")

    monkeypatch.setattr(run_mod.Editor, "finish", finish)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed: boom" in report
    assert re.search(r"^NEEDS YOU +8 +Leaded Vial: .*Vendor\.3372\.price: dropped for the test$", report, re.M)
    # the report shows item IDs, not the helper's item markers
    assert re.search(r"^NEEDS YOU +8 +Leaded Vial: 3372: ", report, re.M) and "{item:" not in report


def test_rebuild_with_problems_writes_no_data(ingest_env, monkeypatch):
    make_wtf(ingest_env.wtf.parent, VIAL)   # an existing override line: no candidate build in finish
    gen = generated(ingest_env)
    problem = Problem("MISMATCH", "Vendor.3372.price", "MISMATCH Vendor.3372.price: test problem", {}, None)
    monkeypatch.setattr(run_mod.build_mod, "build", lambda **kw: BuildResult({}, [problem], [], "x", {}, "wago"))
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed: MISMATCH Vendor.3372.price: test problem" in report
    assert generated(ingest_env) == gen and "VERIFY failed: stale data:" in report


def test_verify_error_becomes_one_line(ingest_env, monkeypatch):
    make_wtf(ingest_env.wtf.parent, [])

    def verify(*a):
        raise GenError("Data/Overrides.lua: bad line")

    monkeypatch.setattr(run_mod.build_mod, "verify", verify)
    assert run_mod._verify(ingest_env) == ["Data/Overrides.lua: bad line"]
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD not needed" in report and "VERIFY failed: Data/Overrides.lua: bad line" in report


def test_signoff_is_not_a_follow_up(ingest_env):
    make_wtf(ingest_env.wtf.parent, [])
    run_ingest(ingest_env, "m1")
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert "- M1 follow-up: row 9a-a Pouch IDs (open)" in md and "row 10 Sign-off" not in md
    # a row with its own carried lines gets no generic line
    assert "- M1 follow-up (needs a fresh character): first-crate bonus, row 9a-c" in md
    assert "row 9a-c First crate (open)" not in md and "row 6 Faction writs" not in md


# -- final-review fixes ------------------------------------------------------------------------------------

def test_new_records_stay_new_after_a_failed_run(ingest_env):
    make_wtf(ingest_env.wtf.parent, [], errors=[{
        "id": "1000-e1", "session": 1000, "t": 1000, "build": "1.60.1.fixture",
        "msg": "Interface/AddOns/Forevernomics/Core/Probe.lua:3: boom", "stack": "", "count": 1}])
    good = ingest_env.hand.read_bytes()
    ingest_env.hand.write_bytes(b"{ not json")
    with pytest.raises(GenError):
        run_ingest(ingest_env, "m1")
    ingest_env.hand.write_bytes(good)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and report.startswith("ingest m1: 1 new records") and "NEW LUA ERRORS (1)" in report


def _pouch_change(money, t):
    return record("change", {"money": money, "favor": 0, "rep": {}, "items": {"284585": -1}, "merchant": False,
                             "diplomat": False}, t=t)


def test_a_moving_pouch_mean_is_refined_not_a_conflict(ingest_env):
    writ = record("change", {"money": 0, "favor": 0, "rep": {"2587": 125}, "items": {"284585": 1, "10498": -1},
                             "merchant": False, "diplomat": False, "quests": [94289]}, t=900)
    recs = [writ, _pouch_change(7400, 1000), _pouch_change(7600, 1010)]
    make_wtf(ingest_env.wtf.parent, recs)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and re.search(r"^DIFFERS +9\.11 ", report, re.M)
    make_wtf(ingest_env.wtf.parent, recs + [_pouch_change(7700, 1020)])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and re.search(r"^DIFFERS +9\.11 +Coin Pouch value: Expert: 7567 copper", report, re.M)
    assert "ingest set" not in report
    line = next(l for l in (ingest_env.data / "Overrides.lua").read_text(encoding="utf-8").splitlines()
                if '"Rewards.Expert.pouchCopper"' in l)
    assert "value = 7567" in line and 'confidence = "L"' in line
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert "- [L] 1.60.1.fixture Rewards.Expert.pouchCopper: 7509 -> 7567 (row 9.11)" in md


def test_hand_write_failure_marks_its_rows_needs_you(ingest_env, monkeypatch):
    make_wtf(ingest_env.wtf.parent, [record("answer", {"row": "4", "subject": "248697", "choice": "both"}),
                                     record("read", {"currencies": {"3402": "Commerce Favor"},
                                                     "factions": {"2587": "Durotar Supply and Logistics"}}, n=2)])
    real = run_mod.Editor._write_hand

    def write_hand(self):
        if self._hand_edits:
            raise GenError("tools/hand_data.json: cannot write: read-only")
        return real(self)

    monkeypatch.setattr(run_mod.Editor, "_write_hand", write_hand)
    before = files(ingest_env)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 3 and "BUILD failed: tools/hand_data.json: cannot write" in report
    assert re.search(r"^NEEDS YOU +9a-d ", report, re.M) and re.search(r"^NEEDS YOU +4 ", report, re.M)
    assert not (ingest_env.state / "applied.json").exists()
    md = ingest_env.checklist_md.read_text(encoding="utf-8")
    assert "(row 9a-d)" not in md and "(row 4)" not in md
    assert {k: v for k, v in files(ingest_env).items() if k != ingest_env.checklist_md} == \
           {k: v for k, v in before.items() if k != ingest_env.checklist_md}


def test_ore_answer_changed_after_an_ingest_says_how_to_redo(ingest_env):
    both = record("answer", {"row": "4", "subject": "248697", "choice": "both"})
    make_wtf(ingest_env.wtf.parent, [both])
    run_ingest(ingest_env, "m1")
    make_wtf(ingest_env.wtf.parent, [both, record("answer", {"row": "4", "subject": "248697", "choice": "only-11370"},
                                                  t=2000)])
    code, report = run_ingest(ingest_env, "m1")
    assert re.search(r"^NEEDS YOU +4 +Ore fill: .*revert the Crates\.248697\.options line in Data/Overrides\.lua "
                     r"and delete its entry from applied\.json$", report, re.M)


def test_markers_never_reach_the_checklist_markdown():
    from types import SimpleNamespace
    rows = (Row("9a-c", "First crate", "x", "E", Action("passive"), None),)
    v = Verdict("open", "{item:1}", evidence=["sealed {item:248767} -1, {currency:3402}"],
                findings=["{faction:2587} found"], carried=["M1 follow-up: {item:280179}"])
    blocks = run_mod._blocks(SimpleNamespace(ROWS=rows), {"9a-c": v}, {})
    text = "\n".join(line for lines in blocks.values() for line in lines)
    assert "9a-c: sealed 248767 -1, 3402" in text and "- 2587 found" in text and "- M1 follow-up: 280179" in text
    assert "{item:" not in text and "{currency:" not in text and "{faction:" not in text


def test_equivalent_build_is_applied_not_reported(ingest_env):
    make_wtf(ingest_env.wtf.parent, [record("answer", {"row": "4", "subject": "248697", "choice": "only-11370"},
                                            build="1.60.1.70999")])
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0
    assert "reported only" not in report
    assert re.search(r"^PASS +4 +Ore fill", report, re.M)


def test_a_hotfix_lets_ingest_measure_a_path_again(ingest_env):
    writ = record("change", {"money": 0, "favor": 0, "rep": {"2587": 125}, "items": {"284585": 1, "10498": -1},
                             "merchant": False, "diplomat": False, "quests": [94289]}, t=900)
    old = [writ, _pouch_change(7600, 1000), _pouch_change(7600, 1010)]
    make_wtf(ingest_env.wtf.parent, old)
    code, _ = run_ingest(ingest_env, "m1")
    assert code == 0
    ledger = json.loads((ingest_env.state / "applied.json").read_text(encoding="utf-8"))["entries"]
    assert ledger["Rewards.Expert.pouchCopper"]["hotfix"] is None
    new = [_pouch_change(18000, 2000), _pouch_change(18000, 2010)]
    write_hotfixes(ingest_env.hotfixes, ("hf1", 2000, [], ["Rewards.Expert.pouchCopper"]))
    make_wtf(ingest_env.wtf.parent, old + new)
    code, report = run_ingest(ingest_env, "m1")
    assert code == 0 and "ingest set" not in report
    assert re.search(r"^DIFFERS +9\.11 +Coin Pouch value: Expert: 18000 copper", report, re.M)
    assert "9.11: 2 openings before hotfix hf1 ignored" in ingest_env.checklist_md.read_text(encoding="utf-8")
    ledger = json.loads((ingest_env.state / "applied.json").read_text(encoding="utf-8"))["entries"]
    assert (ledger["Rewards.Expert.pouchCopper"]["new"], ledger["Rewards.Expert.pouchCopper"]["hotfix"]) == (18000, "hf1")
