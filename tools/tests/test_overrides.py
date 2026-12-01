import pytest

from gendata.model import GenError
from gendata.overrides import TEMPLATE, Override, load_overrides, parse_overrides


def _wrap(entry):
    return TEMPLATE.replace("ns.Data.Overrides = {\n", "ns.Data.Overrides = {\n" + entry + "\n")


GOOD = (
    '["Crates.248690.favor"] = { value = 15, confidence = "L", reason = "Waylay estimate",'
    ' seen = { warlune = "nil", waylay = "15" } },'
)


def test_template_parses_empty():
    assert parse_overrides(TEMPLATE) == {}


def test_valid_override():
    got = parse_overrides(_wrap(GOOD))
    assert got == {
        "Crates.248690.favor": Override(
            "Crates.248690.favor", 15, "L", "Waylay estimate", {"warlune": "nil", "waylay": "15"}
        )
    }


def test_record_presence_override():
    entry = '["Crates.1"] = { value = false, confidence = "C", reason = "r", seen = { a = "absent" } },'
    assert parse_overrides(_wrap(entry))["Crates.1"].value is False


@pytest.mark.parametrize(
    "entry,msg",
    [
        (
            '["Crates.1\\n"] = { value = 1, confidence = "C", reason = "r", seen = {} },',
            "Crates.1\n: path must look like Table.key or Table.key.field "
            "(Table one of Crates, Writs, Rewards, Recipes, Vendor)",
        ),
        (
            '["Bogus.1"] = { value = 1, confidence = "C", reason = "r", seen = {} },',
            "Bogus.1: path must look like Table.key or Table.key.field "
            "(Table one of Crates, Writs, Rewards, Recipes, Vendor)",
        ),
        ('["Crates.1"] = { confidence = "C", reason = "r", seen = {} },', "Crates.1: missing value"),
        (
            '["Crates.1"] = { value = 1, confidence = "X", reason = "r", seen = {} },',
            "Crates.1: confidence must be C, L or U",
        ),
        ('["Crates.1"] = { value = 1, confidence = "C", reason = "", seen = {} },', "Crates.1: missing reason"),
        ('["Crates.1"] = { value = 1, confidence = "C", seen = {} },', "Crates.1: missing reason"),
        (
            '["Crates.1"] = { value = 1, confidence = "L", reason = " todo ", seen = {} },',
            "Crates.1: reason still TODO",
        ),
        (
            '["Crates.1"] = { value = 1, confidence = "C", reason = "r", seen = { a = 1 } },',
            "Crates.1: seen must map source names to strings",
        ),
        (
            '["Crates.1"] = { value = 1, confidence = "C", reason = "r" },',
            "Crates.1: seen must map source names to strings",
        ),
    ],
)
def test_validation_errors(entry, msg):
    with pytest.raises(GenError) as e:
        parse_overrides(_wrap(entry), "O.lua")
    assert str(e.value) == "O.lua: " + msg


def test_load_missing_file(tmp_path):
    with pytest.raises(GenError) as e:
        load_overrides(tmp_path / "nope.lua")
    assert str(e.value) == (
        "Data/Overrides.lua not found; create it with the template in tools/gendata/overrides.py"
    )


def test_load_reads_file(tmp_path):
    p = tmp_path / "Overrides.lua"
    p.write_text(_wrap(GOOD), encoding="utf-8", newline="\n")
    assert list(load_overrides(p)) == ["Crates.248690.favor"]


def test_stub_reason_is_rejected():
    stub = '["Crates.1"] = { value = 1, confidence = "L", reason = "TODO", seen = { a = "1" } },'
    with pytest.raises(GenError) as e:
        parse_overrides(_wrap(stub))
    assert str(e.value) == "Data/Overrides.lua: Crates.1: reason still TODO"


def test_load_rejects_non_utf8(tmp_path):
    p = tmp_path / "Overrides.lua"
    p.write_bytes(b"-- caf\xe9 (cp1252)\n" + _wrap(GOOD).encode("utf-8"))
    with pytest.raises(GenError) as e:
        load_overrides(p)
    assert str(e.value) == f"{p}: not UTF-8 (byte 6); save it as UTF-8 without BOM"


def test_load_rejects_utf8_bom(tmp_path):
    p = tmp_path / "Overrides.lua"
    p.write_bytes(b"\xef\xbb\xbf" + _wrap(GOOD).encode("utf-8"))
    with pytest.raises(GenError) as e:
        load_overrides(p)
    assert str(e.value) == f"{p}: starts with a UTF-8 BOM; save it as UTF-8 without BOM"
