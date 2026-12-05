import pytest

from gendata.luaread import parse_literal, read_saved_variables
from gendata.model import GenError

GAME = (
    'ForevernomicsDevDB = {\n'
    '\t["schema"] = 1,\n'
    '\t["records"] = {\n'
    '\t\t{\n'
    '\t\t\t["kind"] = "change",\n'
    '\t\t\t["data"] = {\n'
    '\t\t\t\t["rep"] = {\n\t\t\t\t\t[2587] = 50,\n\t\t\t\t},\n'
    '\t\t\t\t["items"] = {\n\t\t\t\t},\n'
    '\t\t\t},\n'
    '\t\t\t["note"] = "a \\"b\\" \\\\ c\\nd",\n'
    '\t\t}, -- [1]\n'
    '\t\t"x", -- [2]\n'
    '\t\tnil, -- [3]\n'
    '\t},\n'
    '}\n'
    'OtherDB = nil\n'
)


def test_reads_game_format():
    got = read_saved_variables(GAME, "f.lua")
    assert list(got) == ["ForevernomicsDevDB", "OtherDB"]
    rec = got["ForevernomicsDevDB"]["records"]
    assert rec[0]["data"]["rep"] == {2587: 50}
    assert rec[0]["data"]["items"] == {}
    assert rec[0]["note"] == 'a "b" \\ c\nd'
    assert rec[1:] == ["x", None]
    assert got["OtherDB"] is None


def test_reads_crlf_and_empty_file():
    assert read_saved_variables("A = {\r\n\t[\"k\"] = true,\r\n}\r\n", "f") == {"A": {"k": True}}
    assert read_saved_variables("", "f") == {}


@pytest.mark.parametrize("text", ["A = f()", "A = { x = y }", "A = 1 + 2", "local A = 1", "A = {} B"])
def test_saved_variables_reject_code(text):
    with pytest.raises(GenError, match=r"^f:1: "):
        read_saved_variables(text, "f")


def test_nil_still_rejected_in_data_files():
    with pytest.raises(GenError):
        parse_literal("{ a = nil }")
