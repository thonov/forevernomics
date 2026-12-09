import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from gendata import cli
from gendata.adapters import hand
from gendata.build import (
    GENERATED, build, compute_stamp, emit_records, verify, write_files,
)
from gendata.compare import Resolved
from gendata.luaread import read_data_file
from gendata.model import GenError, Recipe
from gendata.overrides import TEMPLATE
from gendata.sources import load_pins

REPO = Path(__file__).resolve().parents[2]
FIX = REPO / "tools" / "tests" / "fixtures"
FIX_DATA = REPO / "tests" / "fixtures" / "data"
REGEN = (
    r"py tools\gen_data.py build --sources tools\tests\fixtures\sources.json "
    r"--cache tools\tests\fixtures\cache --data tests\fixtures\data "
    r"--hand tools\tests\fixtures\hand_data.json --hotfixes tools\tests\fixtures\hotfixes.json "
    r"--no-verify-hashes"
)


def overrides_without(path_key):
    lines = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8").split("\n")
    kept = [ln for ln in lines if '["%s"]' % path_key not in ln]
    assert len(lines) - len(kept) == 1
    return "\n".join(kept)


def parse_all(files):
    return {n: read_data_file(t, n, "Data/%s.lua" % n) for n, t in files.items()}


def fixture_build(tmp_path, overrides_text=None, **kw):
    if overrides_text is None:
        shutil.copy(FIX_DATA / "Overrides.lua", tmp_path / "Overrides.lua")
    else:
        (tmp_path / "Overrides.lua").write_text(overrides_text, encoding="utf-8", newline="\n")
    args = dict(sources_file=FIX / "sources.json", cache=FIX / "cache", data_dir=tmp_path,
                hand_file=FIX / "hand_data.json", hotfix_file=FIX / "hotfixes.json", verify_hashes=False)
    args.update({"recipe_source": "none", **kw})
    result = build(**args)
    return result, parse_all(result.files)


def test_none_mode_end_to_end(tmp_path):
    result, d = fixture_build(tmp_path)
    assert result.problems == []
    assert result.warnings == [
        "ignored hand record Writs.264136 (no record in warlune, waylay)",
        "override not used in recipe source none: Vendor.3372.price"]
    assert set(result.files) == set(GENERATED)
    tr = d["Tracked"]
    assert tr[8069] == {"level": 1, "maxNeededQty": 200}
    assert tr[248697] == {"level": 0, "maxNeededQty": 1}
    assert tr[262890]["level"] == 0
    assert tr[2449] == {"level": 1, "maxNeededQty": 10}
    assert tr[11370] == {"level": 1, "maxNeededQty": 20}
    assert d["Recipes"] == {}
    assert d["Vendor"] == {}
    assert d["Meta"]["craftRoute"] is False
    assert d["Meta"]["recipeSource"] == "none"
    assert d["Crates"][248690]["conf"] == {"favor": "L"}
    assert "conf" not in d["Crates"][248682]
    assert "faction" not in d["Writs"][264011]
    assert d["Writs"][264089]["faction"] == "Alliance"
    assert d["Writs"][264089]["conf"] == {"faction": "U"}
    assert 264136 not in d["Writs"]
    assert d["Rewards"]["Artisan"] == {
        "conf": {"pouchCopper": "U", "pouchItem": "U"}, "pouchCopper": 15047,
        "pouchItem": 284586, "rep": 200, "sealedWrit": 262890}
    assert d["Rewards"]["currency"]["favorCurrency"] == 3402
    assert d["Rewards"]["silver"] == {"conf": {"perFavor": "L"}, "perFavor": 50}
    assert d["Fees"]["Neutral"] == {"conf": {"cut": "U"}, "cut": 0.15}
    assert d["AHZones"][1434] == {"conf": {"house": "U"}, "house": "Neutral",
                                  "subzone": "Booty Bay", "zone": "Stranglethorn Vale"}
    assert d["Meta"]["counts"] == {
        "crates": len(d["Crates"]), "recipes": 0, "tracked": len(d["Tracked"]),
        "vendor": 0, "writs": len(d["Writs"])}
    assert "ns.Data.clientBuild = ns.Data.Meta.clientBuild" in result.files["Meta"]
    assert result.counts == d["Meta"]["counts"]


def test_unresolved_mismatch_is_reported(tmp_path):
    result, d = fixture_build(tmp_path, overrides_text=overrides_without("Crates.248690.favor"))
    assert [p.text for p in result.problems] == ["MISMATCH Crates.248690.favor warlune=nil waylay=15"]
    assert result.files == {}
    assert d == {}


def test_mismatch_on_a_field_tracked_reads_does_not_raise(tmp_path, monkeypatch):
    from gendata import build as build_mod
    from gendata.adapters import warlune

    real = warlune.load_catalog

    def nil_options(root):
        data = real(root)
        data.tables["Crates"][248682]["options"] = None
        return data

    monkeypatch.setattr(build_mod.warlune, "load_catalog", nil_options)
    result, d = fixture_build(tmp_path)
    assert [p.text.split(" ")[:2] for p in result.problems] == [["MISMATCH", "Crates.248682.options"]]
    assert result.files == {}
    assert d == {}


def test_build_failure_writes_nothing(tmp_path, capsys):
    def snapshot():
        return {p: p.read_bytes() for root in (FIX, FIX_DATA.parent) for p in root.rglob("*")
                if p.is_file()}

    before = snapshot()
    shutil.copytree(FIX / "cache", tmp_path / "cache")
    data = tmp_path / "data"
    data.mkdir()
    (data / "Overrides.lua").write_text(overrides_without("Crates.248690.favor"),
                                        encoding="utf-8", newline="\n")
    (data / "Crates.lua").write_bytes(b"known bytes\n")
    code = cli.main(["build", "--sources", str(FIX / "sources.json"), "--cache", str(tmp_path / "cache"),
                     "--data", str(data), "--hand", str(FIX / "hand_data.json"),
                     "--recipes", "none", "--no-verify-hashes"])
    out = capsys.readouterr().out
    assert code == 1
    assert "MISMATCH Crates.248690.favor warlune=nil waylay=15" in out
    assert "1 problems; stubs for new mismatches in" in out
    assert (data / "Crates.lua").read_bytes() == b"known bytes\n"
    assert sorted(p.name for p in data.iterdir()) == ["Crates.lua", "Overrides.lua"]
    todo = (tmp_path / "cache" / "overrides-todo.txt").read_text(encoding="utf-8")
    assert re.findall(r'\["([^"]+)"\]', todo) == ["Crates.248690.favor"]
    assert snapshot() == before


def test_cli_build_success_then_verify(tmp_path, capsys):
    shutil.copy(FIX_DATA / "Overrides.lua", tmp_path / "Overrides.lua")
    code = cli.main(["build", "--sources", str(FIX / "sources.json"), "--cache", str(FIX / "cache"),
                     "--data", str(tmp_path), "--hand", str(FIX / "hand_data.json"),
                     "--recipes", "none", "--no-verify-hashes"])
    out = capsys.readouterr().out.splitlines()
    assert code == 0
    assert out[0] == "warning: ignored hand record Writs.264136 (no record in warlune, waylay)"
    assert out[1] == "warning: override not used in recipe source none: Vendor.3372.price"
    assert re.fullmatch(r"wrote 9 files to .+ \(stamp [0-9a-f]{12}, recipes none, tracked \d+\)", out[2])
    assert cli.main(["verify", "--sources", str(FIX / "sources.json"), "--data", str(tmp_path),
                     "--hand", str(FIX / "hand_data.json")]) == 0
    assert re.fullmatch(r"verify: ok \(stamp [0-9a-f]{12}\)", capsys.readouterr().out.strip())


def test_cli_verify_without_data(tmp_path, capsys):
    (tmp_path / "Overrides.lua").write_text(TEMPLATE, encoding="utf-8", newline="\n")
    assert cli.main(["verify", "--sources", str(FIX / "sources.json"), "--data", str(tmp_path),
                     "--hand", str(FIX / "hand_data.json")]) == 0
    assert capsys.readouterr().out.strip() == "verify: ok (no generated data yet)"


@pytest.mark.parametrize("prefix,problem", [
    (b"-- caf\xe9\n", "not UTF-8 (byte 6)"),
    (b"\xef\xbb\xbf", "starts with a UTF-8 BOM"),
])
def test_cli_build_names_a_badly_encoded_overrides_file(tmp_path, capsys, prefix, problem):
    ov = tmp_path / "Overrides.lua"
    ov.write_bytes(prefix + (FIX_DATA / "Overrides.lua").read_bytes())
    code = cli.main(["build", "--sources", str(FIX / "sources.json"), "--cache", str(FIX / "cache"),
                     "--data", str(tmp_path), "--hand", str(FIX / "hand_data.json"),
                     "--recipes", "none", "--no-verify-hashes"])
    assert code == 1
    assert capsys.readouterr().out.strip() == f"error: {ov}: {problem}; save it as UTF-8 without BOM"


def test_build_is_deterministic(tmp_path):
    a, _ = fixture_build(tmp_path)
    b, _ = fixture_build(tmp_path)
    assert a.files == b.files


def test_override_for_unresolved_table_warns(tmp_path):
    text = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8").replace(
        "ns.Data.Overrides = {\n",
        'ns.Data.Overrides = {\n  ["Recipes.2659"] = { value = false, confidence = "L", '
        'reason = "x", seen = {} },\n')
    result, _ = fixture_build(tmp_path, overrides_text=text)
    assert result.problems == []
    assert result.warnings == [
        "ignored hand record Writs.264136 (no record in warlune, waylay)",
        "override not used in recipe source none: Recipes.2659",
        "override not used in recipe source none: Vendor.3372.price"]


def test_emit_records_conf_for_kept_and_dropped_records():
    res = Resolved(
        records={1: {"favor": 5, "name": "a"}, 3: {"name": "c"}},
        conf={"Crates.1": "L", "Crates.2": "U", "Crates.1.favor": "L", "Crates.1.level": "U",
              "Crates.3.name": "L"})
    assert emit_records("Crates", res) == {
        1: {"conf": {"favor": "L", "record": "L"}, "favor": 5, "name": "a"},
        3: {"conf": {"name": "L"}, "name": "c"}}


def test_emit_records_omits_empty_conf():
    res = Resolved(records={1: {"a": 1}}, conf={"Crates.2": "U", "Crates.1.zzz": "L"})
    assert emit_records("Crates", res) == {1: {"a": 1}}


def test_stamp_ignores_line_endings():
    doc, _ = load_pins(FIX / "sources.json")
    hand_text = (FIX / "hand_data.json").read_text(encoding="utf-8")
    ov = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8")
    lf = compute_stamp(doc, hand_text, ov, "none")
    assert re.fullmatch(r"[0-9a-f]{12}", lf)
    assert compute_stamp(doc, hand_text.replace("\n", "\r\n"), ov.replace("\n", "\r\n"), "none") == lf


def test_stamp_is_encoding_stable(tmp_path):
    doc, _ = load_pins(FIX / "sources.json")
    p = tmp_path / "hand_data.json"
    text = (FIX / "hand_data.json").read_text(encoding="utf-8")
    text = text.replace("decision D2", "decision D2 §")
    p.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    ov = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8")
    a = compute_stamp(doc, hand.load(p).text, ov, "none")
    b = compute_stamp(doc, p.read_bytes().decode("utf-8"), ov, "none")
    assert a == b


def test_verify_ok_then_stale(tmp_path):
    result, _ = fixture_build(tmp_path)
    write_files(result, tmp_path)
    assert verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json") == []
    with (tmp_path / "Overrides.lua").open("a", encoding="utf-8", newline="\n") as f:
        f.write("-- a comment\n")
    errors = verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json")
    assert len(errors) == 1
    assert errors[0].startswith("stale data: Data/Meta.lua stamp")


def test_verify_reports_missing_and_mismatched_files(tmp_path):
    result, _ = fixture_build(tmp_path)
    write_files(result, tmp_path)
    (tmp_path / "Fees.lua").unlink()
    crates = tmp_path / "Crates.lua"
    crates.write_text(crates.read_text(encoding="utf-8").replace("-- Stamp: ", "-- Stamp: 0"),
                      encoding="utf-8", newline="\n")
    errors = verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json")
    assert "missing generated file: Data/Fees.lua" in errors
    assert any(e.startswith("stamp mismatch: Data/Crates.lua has 0") for e in errors)


def test_meta_records_a_digest_of_every_other_generated_file(tmp_path):
    result, d = fixture_build(tmp_path)
    digests = d["Meta"]["files"]
    assert sorted(digests) == sorted(n for n in GENERATED if n != "Meta")
    for name, digest in digests.items():
        assert re.fullmatch(r"[0-9a-f]{12}", digest)
        assert digest == hashlib.sha256(result.files[name].encode("utf-8")).hexdigest()[:12]


def test_verify_reports_an_edited_generated_file(tmp_path):
    result, _ = fixture_build(tmp_path)
    write_files(result, tmp_path)
    fees = tmp_path / "Fees.lua"
    text = fees.read_text(encoding="utf-8")
    assert "cut = 0.15" in text
    fees.write_text(text.replace("cut = 0.15", "cut = 0.99", 1), encoding="utf-8", newline="\n")
    assert verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json") == [
        "edited generated file: Data/Fees.lua; put the change in Data/Overrides.lua or "
        "tools/hand_data.json and rerun gen_data.py build"]


def test_cli_verify_reports_an_edited_generated_file(tmp_path, capsys):
    result, _ = fixture_build(tmp_path)
    write_files(result, tmp_path)
    crates = tmp_path / "Crates.lua"
    crates.write_text(crates.read_text(encoding="utf-8").replace("favor = 15", "favor = 16", 1),
                      encoding="utf-8", newline="\n")
    assert cli.main(["verify", "--sources", str(FIX / "sources.json"), "--data", str(tmp_path),
                     "--hand", str(FIX / "hand_data.json"), "--hotfixes", str(FIX / "hotfixes.json")]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "edited generated file: Data/Crates.lua; put the change in Data/Overrides.lua or "
        "tools/hand_data.json and rerun gen_data.py build"]


def test_verify_reports_missing_meta_next_to_other_generated_files(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    result, _ = fixture_build(work)
    data = tmp_path / "data"
    data.mkdir()
    (data / "Overrides.lua").write_text(TEMPLATE, encoding="utf-8", newline="\n")
    (data / "Crates.lua").write_text(result.files["Crates"], encoding="utf-8", newline="\n")
    errors = verify(data, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json")
    assert errors[0] == "missing generated file: Data/Meta.lua"
    assert errors == ["missing generated file: Data/%s.lua" % n for n in GENERATED if n != "Crates"]


def test_write_files_leaves_overrides_and_no_part_files(tmp_path):
    result, _ = fixture_build(tmp_path)
    before = (tmp_path / "Overrides.lua").read_bytes()
    write_files(result, tmp_path)
    assert (tmp_path / "Overrides.lua").read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [n + ".lua" for n in GENERATED] + ["Overrides.lua"])
    assert b"\r" not in (tmp_path / "Meta.lua").read_bytes()


def test_verify_without_generated_data(tmp_path):
    (tmp_path / "Overrides.lua").write_text(TEMPLATE, encoding="utf-8", newline="\n")
    assert verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json") == []


def test_verify_accepts_crlf_checkout(tmp_path):
    result, _ = fixture_build(tmp_path)
    write_files(result, tmp_path)
    for p in tmp_path.glob("*.lua"):
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
    assert verify(tmp_path, FIX / "sources.json", FIX / "hand_data.json", FIX / "hotfixes.json") == []


@pytest.mark.parametrize("name", ["wowhead", "x"])
def test_unknown_recipe_sources_are_refused(tmp_path, name):
    with pytest.raises(GenError, match=re.escape("unknown recipe source %s; use none or wago" % name)):
        fixture_build(tmp_path, recipe_source=name)


def test_wago_mode_end_to_end(tmp_path):
    result, d = fixture_build(tmp_path, recipe_source="wago")
    assert result.problems == []
    assert result.warnings == ["ignored hand record Writs.264136 (no record in warlune, waylay)"]
    assert d["Recipes"][2841] == [{
        "profession": "Mining", "reagents": [{"item": 2840, "qty": 1}, {"item": 3576, "qty": 1}],
        "spell": 2659, "yield": 2, "yieldMax": 2}]
    assert d["Recipes"][8069][0]["reagents"] == [{"item": 2841, "qty": 1}, {"item": 4377, "qty": 1}]
    assert d["Vendor"] == {3372: {"price": 40}}
    assert d["Tracked"][3372] == {"level": 2, "maxNeededQty": 1}
    assert d["Tracked"][3859] == {"level": 2, "maxNeededQty": 4}
    assert d["Tracked"][2770] == {"level": 4, "maxNeededQty": 1}
    assert d["Meta"]["craftRoute"] is True
    assert d["Meta"]["clientBuild"] == "1.60.1.fixture"
    assert d["Meta"]["recipeSource"] == "wago"
    assert d["Meta"]["sources"]["wago"] == "1.60.1.fixture"
    assert d["Meta"]["counts"]["recipes"] == len(d["Recipes"]) == 7
    assert d["Meta"]["counts"]["vendor"] == 1
    assert 11480 not in {v["spell"] for vs in d["Recipes"].values() for v in vs}
    assert set(d["Recipes"]) <= {i for i, t in d["Tracked"].items() if 1 <= t["level"] <= 4}
    assert all(t["level"] <= 5 for t in d["Tracked"].values())


def test_wago_mode_is_deterministic(tmp_path):
    a, _ = fixture_build(tmp_path, recipe_source="wago")
    b, _ = fixture_build(tmp_path, recipe_source="wago")
    assert a.files == b.files


def test_wago_mode_reports_vial_mismatch(tmp_path):
    result, d = fixture_build(tmp_path, recipe_source="wago",
                              overrides_text=overrides_without("Vendor.3372.price"))
    assert [p.text for p in result.problems] == ["MISMATCH Vendor.3372.price wago=40 warlune=200"]
    assert result.files == {}
    assert d == {}


def with_override(line):
    return (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8").replace(
        "ns.Data.Overrides = {\n", "ns.Data.Overrides = {\n" + line + "\n")


def test_wago_mode_recipe_field_label_goes_into_variant_conf(tmp_path):
    text = with_override('  ["Recipes.2659.yieldMin"] = { value = 2, confidence = "L", reason = "x", '
                         'seen = { wago = "2", warlune = "2" } },')
    result, d = fixture_build(tmp_path, recipe_source="wago", overrides_text=text)
    assert result.problems == []
    assert d["Recipes"][2841][0]["conf"] == {"yield": "L"}
    assert "conf" not in d["Recipes"][8069][0]


def test_wago_mode_recipe_record_label_becomes_conf_record(tmp_path):
    text = with_override('  ["Recipes.2659"] = { value = true, confidence = "U", reason = "x", '
                         'seen = { wago = "present", warlune = "present" } },')
    result, d = fixture_build(tmp_path, recipe_source="wago", overrides_text=text)
    assert result.problems == []
    assert d["Recipes"][2841][0]["conf"] == {"record": "U"}


def test_wago_mode_recipe_mismatch_gates_everything(tmp_path, monkeypatch):
    from gendata import build as build_mod

    real = build_mod.warlune.load_recipes

    def skewed(root, excluded):
        recipes, vendor = real(root, excluded)
        return [Recipe(2659, 2841, "Mining", 3, 3, r.reagents) if r.spell == 2659 else r
                for r in recipes], vendor

    monkeypatch.setattr(build_mod.warlune, "load_recipes", skewed)
    result, d = fixture_build(tmp_path, recipe_source="wago",
                              overrides_text=overrides_without("Vendor.3372.price"))
    assert sorted(p.text for p in result.problems) == [
        "MISMATCH Recipes.2659.yieldMax wago=2 warlune=3",
        "MISMATCH Recipes.2659.yieldMin wago=2 warlune=3"]
    assert result.files == {}
    assert d == {}


def test_wago_mode_refuses_a_classic_pin(tmp_path):
    src = tmp_path / "sources.json"
    doc = json.loads((FIX / "sources.json").read_text(encoding="utf-8"))
    doc["sources"]["wago"]["product"] = "wow_classic_era"
    src.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    with pytest.raises(GenError, match="not a Forever build"):
        fixture_build(tmp_path, recipe_source="wago", sources_file=src)


def test_wago_mode_route_cap_propagates(tmp_path, monkeypatch):
    from gendata import tracked

    monkeypatch.setattr(tracked, "MAX_ROUTES", 0)
    with pytest.raises(GenError, match="recipe routes exceed"):
        fixture_build(tmp_path, recipe_source="wago")


def assert_fixture_current(expected_dir, tmp_path):
    result, _ = fixture_build(tmp_path, recipe_source=None)
    for name in GENERATED:
        have = (Path(expected_dir) / (name + ".lua")).read_bytes().decode("utf-8").replace("\r\n", "\n")
        assert result.files[name] == have, (
            "tests/fixtures/data/%s.lua is stale; regenerate with: %s" % (name, REGEN))


@pytest.mark.parametrize("eol", ["lf", "crlf"])
def test_fixture_data_is_current(eol, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    if eol == "lf":
        assert_fixture_current(FIX_DATA, work)
        return
    copies = tmp_path / "crlf"
    copies.mkdir()
    for name in GENERATED:
        text = (FIX_DATA / (name + ".lua")).read_bytes().decode("utf-8").replace("\r\n", "\n")
        (copies / (name + ".lua")).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        assert b"\r\n" in (copies / (name + ".lua")).read_bytes()
    assert_fixture_current(copies, work)


# --- hotfix log ---

def hotfix_doc(*sets, affects=()):
    return {"hotfixes": [{
        "id": "hf1", "at": "2026-12-09T01:09:00Z", "source": "notes url", "notes": "",
        "set": [dict(zip(("path", "value", "confidence", "was"), s)) for s in sets],
        "affects": list(affects)}]}


def write_hotfixes(path, doc):
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def test_stamp_with_no_hotfix_text_is_unchanged():
    doc, _ = load_pins(FIX / "sources.json")
    hand_text = (FIX / "hand_data.json").read_text(encoding="utf-8")
    ov = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8")
    plain = compute_stamp(doc, hand_text, ov, "none")
    assert compute_stamp(doc, hand_text, ov, "none", hotfix_text="") == plain
    with_log = compute_stamp(doc, hand_text, ov, "none", hotfix_text='{"hotfixes": []}\n')
    assert with_log != plain
    assert compute_stamp(doc, hand_text, ov, "none", hotfix_text='{"hotfixes": []}\r\n') == with_log


def test_absent_hotfix_file_keeps_the_stamp(tmp_path):
    a, da = fixture_build(tmp_path, hotfix_file=None)
    b, db = fixture_build(tmp_path, hotfix_file=tmp_path / "no-such-hotfixes.json")
    c, dc = fixture_build(tmp_path)
    assert a.stamp == b.stamp != c.stamp
    assert "hotfixes" not in da["Meta"]["sources"] and "hotfixes" not in db["Meta"]["sources"]
    text = (FIX / "hotfixes.json").read_text(encoding="utf-8")
    assert dc["Meta"]["sources"]["hotfixes"] == hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def test_verify_reports_stale_data_when_hotfixes_change(tmp_path):
    hf = shutil.copy(FIX / "hotfixes.json", tmp_path / "hotfixes.json")
    data = tmp_path / "data"
    data.mkdir()
    result, _ = fixture_build(data, hotfix_file=hf)
    write_files(result, data)
    assert verify(data, FIX / "sources.json", FIX / "hand_data.json", hf) == []
    write_hotfixes(hf, hotfix_doc(("Rewards.Expert.minLevel", 20, "L")))
    errors = verify(data, FIX / "sources.json", FIX / "hand_data.json", hf)
    assert len(errors) == 1
    assert errors[0].startswith("stale data: Data/Meta.lua stamp")
    assert "hotfixes" in errors[0]
    (tmp_path / "hotfixes.json").unlink()
    assert len(verify(data, FIX / "sources.json", FIX / "hand_data.json", hf)) == 1


def test_writ_rep_is_the_tier_rep(tmp_path):
    _, d = fixture_build(tmp_path)
    assert d["Writs"]
    for wid, w in d["Writs"].items():
        assert w["rep"] == d["Rewards"][w["tier"]]["rep"], wid
        assert "rep" not in w.get("conf", {})


def test_hotfix_on_tier_rep_sets_every_writ_of_the_tier(tmp_path):
    hf = write_hotfixes(tmp_path / "hotfixes.json", hotfix_doc(
        ("Rewards.Journeyman.rep", 175, "L", "75"), ("Rewards.Expert.minLevel", 20, "L"),
        ("Rewards.youreHired.favor", 25, "L")))
    result, d = fixture_build(tmp_path, hotfix_file=hf)
    assert result.problems == []
    assert d["Rewards"]["Journeyman"]["rep"] == 175
    assert d["Rewards"]["Journeyman"]["conf"]["rep"] == "L"
    assert d["Rewards"]["Expert"]["minLevel"] == 20
    assert d["Rewards"]["youreHired"] == {"conf": {"favor": "L"}, "favor": 25}
    jw = [w for w in d["Writs"].values() if w["tier"] == "Journeyman"]
    assert jw and all(w["rep"] == 175 and w["conf"]["rep"] == "L" for w in jw)
    assert all(w["rep"] == 125 and "rep" not in w.get("conf", {})
               for w in d["Writs"].values() if w["tier"] == "Expert")


def test_hotfix_problem_fails_the_build(tmp_path):
    hf = write_hotfixes(tmp_path / "hotfixes.json", hotfix_doc(("Rewards.Journeyman.rep", 175, "L", "70")))
    result, d = fixture_build(tmp_path, hotfix_file=hf)
    assert [p.text for p in result.problems] == [
        "HOTFIX Rewards.Journeyman.rep: hotfix hf1 expects was=70 or 175 but sources show waylay=75"]
    assert result.files == {}


def test_hotfix_caught_up_upstream_warns(tmp_path, monkeypatch):
    from gendata import build as build_mod
    from gendata.adapters import waylay

    real = waylay.load

    def caught_up(root):
        data = real(root)
        data.tables["Rewards"]["Journeyman"]["rep"] = 175
        return data

    monkeypatch.setattr(build_mod.waylay, "load", caught_up)
    hf = write_hotfixes(tmp_path / "hotfixes.json", hotfix_doc(("Rewards.Journeyman.rep", 175, "L", "75")))
    result, _ = fixture_build(tmp_path, hotfix_file=hf)
    assert result.problems == []
    assert "hotfix hf1 Rewards.Journeyman.rep: value now in waylay; move the path from set to affects" in result.warnings


def test_override_on_hotfixed_path_stops_the_build(tmp_path):
    hf = write_hotfixes(tmp_path / "hotfixes.json", hotfix_doc(("Crates.248690.favor", 30, "U", None)))
    result, _ = fixture_build(tmp_path, hotfix_file=hf)
    assert [p.kind for p in result.problems] == ["REVIEW"]
    assert result.problems[0].path == "Crates.248690.favor"


def test_hotfix_for_a_table_not_resolved_warns(tmp_path):
    hf = write_hotfixes(tmp_path / "hotfixes.json", hotfix_doc(("Vendor.3372.price", 41, "L", None)))
    result, _ = fixture_build(tmp_path, hotfix_file=hf)
    assert result.problems == []
    assert "hotfix hf1 not used in recipe source none: Vendor.3372.price" in result.warnings


def test_cli_build_and_verify_take_hotfixes(tmp_path, capsys):
    shutil.copy(FIX_DATA / "Overrides.lua", tmp_path / "Overrides.lua")
    hf = write_hotfixes(tmp_path / "hf.json", hotfix_doc(("Rewards.Expert.minLevel", 20, "L")))
    common = ["--sources", str(FIX / "sources.json"), "--data", str(tmp_path),
              "--hand", str(FIX / "hand_data.json"), "--hotfixes", str(hf)]
    assert cli.main(["build", "--cache", str(FIX / "cache"), "--recipes", "none",
                     "--no-verify-hashes"] + common) == 0
    assert "minLevel = 20" in (tmp_path / "Rewards.lua").read_text(encoding="utf-8")
    assert cli.main(["verify"] + common) == 0
    capsys.readouterr()
    assert cli.main(["verify"] + common[:-2]) == 1
    assert "stale data" in capsys.readouterr().out


def test_default_hotfixes_path():
    assert cli.default_paths()["hotfixes"] == REPO / "tools" / "hotfixes.json"


# --- equivalent client builds ---

def sources_with_equivalent(tmp_path, equivalent):
    doc = json.loads((FIX / "sources.json").read_text(encoding="utf-8"))
    if equivalent is None:
        doc["sources"]["wago"].pop("equivalent", None)
    else:
        doc["sources"]["wago"]["equivalent"] = equivalent
    src = tmp_path / "sources.json"
    src.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    return src


def test_meta_lists_equivalent_builds_in_wago_mode(tmp_path):
    result, d = fixture_build(tmp_path, recipe_source="wago")
    assert result.problems == []
    assert d["Meta"]["equivalentBuilds"] == ["1.60.1.70999"]


def test_meta_omits_equivalent_builds_in_none_mode(tmp_path):
    _, d = fixture_build(tmp_path)
    assert "equivalentBuilds" not in d["Meta"]


def test_meta_omits_an_empty_equivalent_list(tmp_path):
    for eq in (None, []):
        _, d = fixture_build(tmp_path, recipe_source="wago", sources_file=sources_with_equivalent(tmp_path, eq))
        assert "equivalentBuilds" not in d["Meta"]


def test_equivalent_builds_are_part_of_the_stamp(tmp_path):
    a, _ = fixture_build(tmp_path, recipe_source="wago")
    b, _ = fixture_build(tmp_path, recipe_source="wago",
                         sources_file=sources_with_equivalent(tmp_path, ["1.60.1.70999", "1.60.1.70998"]))
    assert a.stamp != b.stamp


def test_stamp_without_equivalent_builds_is_unchanged():
    doc, _ = load_pins(FIX / "sources.json")
    hand_text = (FIX / "hand_data.json").read_text(encoding="utf-8")
    ov = (FIX_DATA / "Overrides.lua").read_text(encoding="utf-8")
    with_list = compute_stamp(doc, hand_text, ov, "wago")
    doc["sources"]["wago"]["equivalent"] = []
    empty = compute_stamp(doc, hand_text, ov, "wago")
    del doc["sources"]["wago"]["equivalent"]
    assert compute_stamp(doc, hand_text, ov, "wago") == empty != with_list
    none = compute_stamp(doc, hand_text, ov, "none")   # none mode does not use the wago pin
    doc["sources"]["wago"]["equivalent"] = ["1.60.1.70999"]
    assert compute_stamp(doc, hand_text, ov, "none") == none
