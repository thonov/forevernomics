import pytest

from gendata.luaemit import HEADER, emit_file, lua_inline
from gendata.model import GenError

BS = chr(92)


def test_scalars():
    assert lua_inline(True) == "true"
    assert lua_inline(False) == "false"
    assert lua_inline(15) == "15"
    assert lua_inline(0.05) == "0.05"
    assert lua_inline(4.5) == "4.5"


def test_escapes():
    out = lua_inline("Ogre's \"x\" " + BS + " \n é")
    expected = (
        '"Ogre\'s ' + BS + '"x' + BS + '" ' + BS + BS + " " + BS + "n " + BS + "195" + BS + "169" + '"'
    )
    assert out == expected
    assert out.isascii()


def test_key_order_and_quoting():
    got = lua_inline({"b": 1, "a": 2, 10: 3, 2: 4, "end": 5, "x-y": 6})
    assert got == '{ [2] = 4, [10] = 3, a = 2, b = 1, ["end"] = 5, ["x-y"] = 6 }'


def test_lists_keep_order():
    got = lua_inline([{"item": 7911, "qty": 10}, {"item": 10620, "qty": 20}])
    assert got == "{ { item = 7911, qty = 10 }, { item = 10620, qty = 20 } }"


def test_empty_and_none():
    assert lua_inline({}) == "{}"
    assert lua_inline([]) == "{}"
    assert lua_inline({"a": None, "b": 1}) == "{ b = 1 }"
    with pytest.raises(GenError):
        lua_inline([None])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), {True: 1}, {1.5: 1}])
def test_rejects_nan_inf_and_bad_keys(bad):
    with pytest.raises(GenError):
        lua_inline(bad)


def test_emit_file_layout():
    got = emit_file(
        "Tracked",
        {8069: {"maxNeededQty": 200, "level": 1}, 2840: {"level": 2, "maxNeededQty": 1}},
        "abc123def456",
    )
    lines = [
        HEADER,
        "-- Stamp: abc123def456",
        "local _, ns = ...",
        "ns.Data = ns.Data or {}",
        "ns.Data.Tracked = {",
        "  [2840] = { level = 2, maxNeededQty = 1 },",
        "  [8069] = { level = 1, maxNeededQty = 200 },",
        "}",
    ]
    assert got == "".join(line + "\n" for line in lines)


def test_emit_meta_sets_client_build():
    assert emit_file("Meta", {"clientBuild": "1.60.1.70009"}, "s").endswith(
        "}\nns.Data.clientBuild = ns.Data.Meta.clientBuild\n"
    )
    assert emit_file("Fees", {}, "s").endswith("}\n")


def test_emit_file_is_deterministic():
    a = {"x": {1: 1, 2: 2}, "y": {"b": 1, "a": 2}}
    b = {"y": {"a": 2, "b": 1}, "x": {2: 2, 1: 1}}
    assert emit_file("T", a, "s") == emit_file("T", b, "s")


def test_constant_limit():
    with pytest.raises(GenError, match="too many constants"):
        emit_file("T", {"a": [1, 2, 3, 4]}, "s", max_constants=3)


def test_constant_limit_counts_keys():
    with pytest.raises(GenError, match="too many constants"):
        emit_file("T", {1: {}, 2: {}, 3: {}, 4: {}}, "s", max_constants=3)
    with pytest.raises(GenError, match="too many constants"):
        emit_file("T", {"a": {"b": 1}}, "s", max_constants=2)
    emit_file("T", {"a": {"b": 1}}, "s", max_constants=3)


def test_key_with_trailing_newline_is_quoted():
    assert lua_inline({"a" + chr(10): 1}) == '{ ["a' + BS + 'n"] = 1 }'
