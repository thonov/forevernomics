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


def test_keyed_nil_is_left_out():
    assert read_saved_variables('A = { ["a"] = nil, ["b"] = 1 }', "f") == {"A": {"b": 1}}


def test_duplicate_top_level_name():
    with pytest.raises(GenError, match=r"^f:2: duplicate key"):
        read_saved_variables("A = 1\nA = 2", "f")


def test_keyed_nil_counts_for_duplicates_and_mixing():
    with pytest.raises(GenError, match="duplicate key"):
        read_saved_variables('A = { ["a"] = nil, ["a"] = 1 }', "f")
    with pytest.raises(GenError, match="mixes positional and keyed"):
        read_saved_variables('A = { "x", ["k"] = nil }', "f")


def test_sparse_list():
    got = read_saved_variables('A = { "a", "b", [5] = "e" }', "f")
    assert got == {"A": ["a", "b", None, None, "e"]}


def test_integer_keys_only_stay_a_dict():
    assert read_saved_variables("A = { [2587] = 50 }", "f") == {"A": {2587: 50}}


@pytest.mark.parametrize("text", ['A = { "a", [1] = "x" }', 'A = { "a", ["k"] = 1 }', 'A = { "a", [0] = 1 }'])
def test_other_mixes_still_rejected(text):
    with pytest.raises(GenError, match="mixes positional and keyed"):
        read_saved_variables(text, "f")


def test_data_files_do_not_get_sparse_lists():
    with pytest.raises(GenError, match="mixes positional and keyed"):
        parse_literal('{ "a", "b", [5] = "e" }')
