import pytest

from gendata.luaemit import emit_file, lua_inline
from gendata.luaread import parse_literal, read_data_file
from gendata.model import GenError


def test_round_trips_emitter_output():
    v = {
        248697: {
            "favor": 20,
            "name": "Ogre's \"x\" é",
            "options": [{"item": 11370, "qty": 20}],
            "ok": True,
            "cut": 0.15,
            "neg": -3,
            "tiny": 1e-05,
            "big": 1e16,
        }
    }
    got = parse_literal(lua_inline(v))
    assert got == v
    assert type(got[248697]["big"]) is float
    assert type(got[248697]["neg"]) is int
    assert parse_literal("{ a = 1, b = 1.0 }") == {"a": 1, "b": 1.0}
    assert type(parse_literal("{ b = 1.0 }")["b"]) is float
    assert type(parse_literal("{ b = 1e3 }")["b"]) is float


def test_comments_separators_and_crlf():
    text = '{ -- c\r\n a = 1; --[[ b ]] ["b c"] = \'x\\065\', }'
    assert parse_literal(text) == {"a": 1, "b c": "xA"}
    assert parse_literal("{}") == {}
    assert parse_literal("{ 1, 2; 3, }") == [1, 2, 3]


@pytest.mark.parametrize(
    "text",
    ["{ a = foo }", "{ a = f() }", "{ a = 1 + 2 }", '{ a = "x" .. "y" }', "{ a = nil }"],
)
def test_rejects_code(text):
    with pytest.raises(GenError, match=r"^<lua>:1: unexpected"):
        parse_literal(text)


def test_rejects_mixed_tables():
    with pytest.raises(GenError):
        parse_literal("{ 1, a = 2 }")


def test_reports_line_number():
    with pytest.raises(GenError, match=r"^f:3: unexpected"):
        parse_literal("{\n a = 1,\n b = foo }", "f")


def test_rejects_trailing_and_duplicates():
    with pytest.raises(GenError):
        parse_literal("{} print(1)")
    with pytest.raises(GenError):
        parse_literal("{ a = 1, a = 2 }")


def test_read_data_file():
    text = emit_file("Fees", {"Neutral": {"cut": 0.15}}, "s")
    assert read_data_file(text, "Fees", "f") == {"Neutral": {"cut": 0.15}}
    assert read_data_file(text.replace("\n", "\r\n"), "Fees", "f") == {"Neutral": {"cut": 0.15}}
    meta = emit_file("Meta", {"clientBuild": "x"}, "s")
    assert read_data_file(meta, "Meta", "f") == {"clientBuild": "x"}
    with pytest.raises(GenError):
        read_data_file(text, "Crates", "f")
    with pytest.raises(GenError):
        read_data_file(text + "print(1)\n", "Fees", "f")
    with pytest.raises(GenError):
        read_data_file(text + "ns.Data.clientBuild = ns.Data.Meta.clientBuild\n", "Fees", "f")


def test_keyword_keys_round_trip():
    v = {"end": 1, "goto": 2, "and": 3, "plain": 4}
    assert parse_literal(lua_inline(v)) == v
    assert read_data_file(emit_file("Fees", v, "s"), "Fees", "f") == v


def test_bare_keyword_key_rejected():
    with pytest.raises(GenError, match=r"^<lua>:1: unexpected end"):
        parse_literal("{ end = 1 }")
