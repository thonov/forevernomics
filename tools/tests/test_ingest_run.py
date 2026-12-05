import json
import re
from pathlib import Path

from devwatch_util import make_wtf, record

from gendata import cli
from gendata.ingest import checklist_lua
from gendata.ingest.model import Action, Choice, Question, Row, Verdict
from gendata.ingest.run import run_ingest
from gendata.luaread import parse_literal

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
            "--checklist-lua", str(ingest_env.checklist_lua), "--no-verify-hashes"]
    assert cli.main(args) == 0 and "ingest m1:" in capsys.readouterr().out
