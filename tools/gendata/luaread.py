"""Restricted reader for Lua table literals (data only, never executed).

Why a hand-written reader: Data/Overrides.lua is hand-edited, and the generator must read it
(and its own output) back. CI's python job and pytest have no Lua, and the generator must not
shell out to an external interpreter: that would execute a hand-edited file instead of rejecting
code in it. `lupa` is a compiled dependency, against the "stdlib only" rule for tools/.

Accepted: tables, strings, numbers, booleans, comments. Anything else fails with a line number.
"""
from __future__ import annotations

import re
from typing import Any

from .luaemit import IDENT_PATTERN, LUA_KEYWORDS
from .model import GenError

_IDENT = re.compile(IDENT_PATTERN)
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?")
_DEC_ESCAPE = re.compile(r"[0-9]{1,3}")
_LONG_OPEN = re.compile(r"\[(=*)\[")
_PUNCT = "{}[]=,;"
_SIMPLE = {"\\": 92, '"': 34, "'": 39, "n": 10, "r": 13, "t": 9}

Token = tuple[str, Any, int]


class _Reader:
    def __init__(self, text: str, filename: str, pos: int = 0, allow_nil: bool = False):
        self.allow_nil = allow_nil
        self.text = text
        self.filename = filename
        self.pos = pos
        self._tok: Token | None = None

    def err(self, msg: str, pos: int | None = None) -> GenError:
        p = self.pos if pos is None else pos
        return GenError("%s:%d: %s" % (self.filename, self.text.count("\n", 0, p) + 1, msg))

    def skip(self) -> None:
        """Skip whitespace and comments."""
        t = self.text
        n = len(t)
        while self.pos < n:
            if t[self.pos] in " \t\r\n":
                self.pos += 1
            elif t.startswith("--", self.pos):
                m = _LONG_OPEN.match(t, self.pos + 2)
                if m:
                    close = "]" + m.group(1) + "]"
                    end = t.find(close, m.end())
                    if end < 0:
                        raise self.err("unfinished block comment", self.pos)
                    self.pos = end + len(close)
                else:
                    end = t.find("\n", self.pos)
                    self.pos = n if end < 0 else end
            else:
                break

    def _string(self, start: int) -> str:
        t = self.text
        q = t[start]
        i = start + 1
        out = bytearray()
        while True:
            if i >= len(t) or t[i] in "\r\n":
                raise self.err("unfinished string", start)
            c = t[i]
            if c == q:
                i += 1
                break
            if c == "\\":
                i += 1
                d = t[i] if i < len(t) else ""
                if d in _SIMPLE:
                    out.append(_SIMPLE[d])
                    i += 1
                else:
                    m = _DEC_ESCAPE.match(t, i)
                    if not m:
                        raise self.err("unexpected escape \\%s" % d, i)
                    if int(m.group()) > 255:
                        raise self.err("decimal escape too large", i)
                    out.append(int(m.group()))
                    i = m.end()
            else:
                out.extend(c.encode("utf-8"))
                i += 1
        self.pos = i
        try:
            return out.decode("utf-8")
        except UnicodeDecodeError:
            raise self.err("string is not valid UTF-8", start) from None

    def next(self) -> Token:
        """Return (kind, value, pos); kinds: a punctuation char, str, num, ident, eof."""
        if self._tok is not None:
            tok, self._tok = self._tok, None
            return tok
        self.skip()
        t = self.text
        p = self.pos
        if p >= len(t):
            return ("eof", None, p)
        c = t[p]
        if c in _PUNCT:
            self.pos += 1
            return (c, c, p)
        if c in "\"'":
            return ("str", self._string(p), p)
        m = _NUMBER.match(t, p)
        if m:
            tail = t[m.end():m.end() + 1]
            if tail and (tail.isalnum() or tail in "._"):
                raise self.err("unexpected %s" % t[p:m.end() + 1], p)
            self.pos = m.end()
            is_float = bool(m.group(1) or m.group(2))
            return ("num", float(m.group()) if is_float else int(m.group()), p)
        m = _IDENT.match(t, p)
        if m:
            self.pos = m.end()
            return ("ident", m.group(), p)
        raise self.err("unexpected %r" % c, p)

    def peek(self) -> Token:
        if self._tok is None:
            self._tok = self.next()
        return self._tok

    def unexpected(self, tok: Token) -> GenError:
        kind, val, p = tok
        if kind == "eof":
            what = "end of input"
        elif kind == "str":
            what = "string"
        else:
            what = str(val)
        return self.err("unexpected %s" % what, p)

    def value(self) -> Any:
        tok = self.next()
        kind, val, _ = tok
        if kind in ("str", "num"):
            return val
        if kind == "ident" and val in ("true", "false"):
            return val == "true"
        if kind == "ident" and val == "nil" and self.allow_nil:
            return None
        if kind == "{":
            return self.table()
        raise self.unexpected(tok)

    def _named_key_follows(self, ident: Token) -> bool:
        """The peeked token is an identifier; is it followed by '='?"""
        probe = _Reader(self.text, self.filename, ident[2] + len(ident[1]))
        probe.skip()
        return probe.text.startswith("=", probe.pos)

    def table(self) -> Any:
        """Parse a table body; the opening brace has been consumed."""
        items: list[Any] = []
        keyed: dict[Any, Any] = {}
        seen: set[Any] = set()
        open_pos = self.pos - 1
        while True:
            tok = self.peek()
            kind, val, p = tok
            if kind == "}":
                self.next()
                break
            if kind == "[":
                self.next()
                ktok = self.next()
                if ktok[0] == "str" or (ktok[0] == "num" and isinstance(ktok[1], int)):
                    key = ktok[1]
                else:
                    raise self.unexpected(ktok)
                close = self.next()
                if close[0] != "]":
                    raise self.unexpected(close)
                self._expect_eq()
                self._store(keyed, seen, key, self.value(), p)
            elif kind == "ident" and self._named_key_follows(tok):
                if val in LUA_KEYWORDS:
                    raise self.unexpected(tok)
                self.next()
                self._expect_eq()
                self._store(keyed, seen, val, self.value(), p)
            else:
                items.append(self.value())
            sep = self.peek()
            if sep[0] in ",;":
                self.next()
            elif sep[0] != "}":
                raise self.unexpected(sep)
        if items and seen:
            if self.allow_nil and all(
                isinstance(k, int) and not isinstance(k, bool) and k > len(items) for k in seen
            ):
                # The game writes the high integer keys of an array as [n] = v after the items.
                top = max(keyed, default=0)
                out = items + [None] * (top - len(items))
                for k, v in keyed.items():
                    out[k - 1] = v
                return out
            raise self.err("table mixes positional and keyed items", open_pos)
        return items if items else keyed

    def _expect_eq(self) -> None:
        tok = self.next()
        if tok[0] != "=":
            raise self.unexpected(tok)

    def _store(self, d: dict, seen: set, key: Any, value: Any, pos: int) -> None:
        """Store a keyed value; a keyed nil (SavedVariables mode) is left out but its key still counts."""
        if key in seen:
            raise self.err("duplicate key %r" % (key,), pos)
        seen.add(key)
        if value is not None:
            d[key] = value


def _parse_table_at(r: _Reader) -> Any:
    tok = r.next()
    if tok[0] != "{":
        raise r.unexpected(tok)
    return r.table()


def parse_literal(text: str, filename: str = "<lua>") -> Any:
    """Parse exactly one table constructor."""
    r = _Reader(text, filename)
    value = _parse_table_at(r)
    tail = r.next()
    if tail[0] != "eof":
        raise r.unexpected(tail)
    return value


def read_saved_variables(text: str, filename: str) -> dict[str, Any]:
    """Read a game SavedVariables file: top-level `Name = <value>` assignments, in file order.

    Never executes code. `nil` is accepted here only: a positional nil becomes None, a keyed nil
    is left out.
    """
    r = _Reader(text, filename, allow_nil=True)
    out: dict[str, Any] = {}
    while True:
        tok = r.next()
        if tok[0] == "eof":
            return out
        if tok[0] != "ident" or tok[1] in LUA_KEYWORDS:
            raise r.unexpected(tok)
        r._expect_eq()
        if tok[1] in out:
            raise r.err("duplicate key %r" % (tok[1],), tok[2])
        out[tok[1]] = r.value()


_LINE_END = re.compile(r"[ \t]*(--[^\n]*)?\r?(\n|\Z)")
_CLIENT_BUILD = "ns.Data.clientBuild = ns.Data.Meta.clientBuild"


def read_data_file(text: str, name: str, filename: str) -> Any:
    """Read `Data/<name>.lua`: the fixed preamble, one table, and for Meta the clientBuild line."""
    r = _Reader(text, filename)

    def statement(expected: str) -> None:
        r.skip()
        if not text.startswith(expected, r.pos):
            raise r.err("expected %r" % expected)
        end = r.pos + len(expected)
        if not _LINE_END.match(text, end):
            raise r.err("unexpected text after %r" % expected, end)
        r.pos = end

    statement("local _, ns = ...")
    statement("ns.Data = ns.Data or {}")
    head = "ns.Data.%s =" % name
    r.skip()
    if not text.startswith(head, r.pos):
        raise r.err("expected %r" % (head + " {"))
    r.pos += len(head)
    value = _parse_table_at(r)
    if name == "Meta":
        statement(_CLIENT_BUILD)
    r.skip()
    if r.pos < len(text):
        raise r.err("unexpected text after the table")
    return value
