"""The hand-edited hotfix log (`tools/hotfixes.json`): dated server-side changes from patch notes.

File shape:
    {"hotfixes": [{"id": "2026-12-08", "at": "2026-12-09T01:09:00Z", "source": "<notes URL>",
                   "notes": "<optional>",
                   "set": [{"path": "Rewards.Journeyman.rep", "value": 175, "confidence": "L",
                            "was": "75"}],
                   "affects": ["Crates.248688.favor", "Crates.*.favor"]}]}

- `at` is the latest UTC instant the change can have gone live; it becomes an epoch int.
- `set` values are applied by the generator on top of the sources (`compare.resolve`). `was` (optional) is
  the Lua text every upstream source is expected to show until it catches up; then the build warns, and the path
  moves from `set` to `affects` so the entry keeps its cut-off.
- `affects` names further paths (`*` = one dot-separated segment) whose in-game evidence before `at` is void.
- Set paths name a field. `Writs.<id>.rep` is refused: the build derives it from `Rewards.<tier>.rep`.
- An entry *touches* a path when one of its `set` paths equals it or one of its `affects` patterns matches it.

A missing file is an empty log with `text == ""`. Errors read `<file>: hotfixes[i].<field>: <problem>`.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .model import GenError
from .overrides import PATH

LABELS = ("C", "L", "U")
ENTRY_KEYS = frozenset({"id", "at", "source", "notes", "set", "affects"})
SET_KEYS = frozenset({"path", "value", "confidence", "was"})
_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_PATTERN = re.compile(r"^(\*|[A-Za-z0-9_]+)(\.(\*|[A-Za-z0-9_]+))+$")


@dataclass(frozen=True)
class HotfixSet:
    path: str
    value: Any
    confidence: str
    was: str | None


@dataclass(frozen=True)
class Hotfix:
    id: str
    at: int
    source: str
    notes: str
    set: tuple[HotfixSet, ...]
    affects: tuple[str, ...]

    def touches(self, path: str) -> bool:
        return any(s.path == path for s in self.set) or any(matches(p, path) for p in self.affects)


def matches(pattern: str, path: str) -> bool:
    """`*` matches exactly one dot-separated segment."""
    p, s = pattern.split("."), path.split(".")
    return len(p) == len(s) and all(a == "*" or a == b for a, b in zip(p, s))


@dataclass(frozen=True)
class HotfixLog:
    entries: tuple[Hotfix, ...]
    text: str

    def _by_time(self) -> list[Hotfix]:
        """Entries oldest first; at the same instant, file order."""
        return [h for _i, h in sorted(enumerate(self.entries), key=lambda ih: (ih[1].at, ih[0]))]

    def touching(self, path: str) -> list[Hotfix]:
        """Entries touching `path`, latest first."""
        return [h for h in reversed(self._by_time()) if h.touches(path)]

    def since(self, path: str) -> int | None:
        """The latest `at` of the entries touching `path`."""
        hits = self.touching(path)
        return hits[0].at if hits else None

    def latest_id(self, path: str) -> str | None:
        hits = self.touching(path)
        return hits[0].id if hits else None

    def setting(self, table: str) -> dict[str, tuple[Hotfix, HotfixSet]]:
        """`{path: (entry, set)}` for the set paths of `table`; the latest entry wins."""
        out: dict[str, tuple[Hotfix, HotfixSet]] = {}
        for h in self._by_time():
            for s in h.set:
                if s.path.split(".", 1)[0] == table:
                    out[s.path] = (h, s)
        return out

    def values(self, table: str) -> dict[str, HotfixSet]:
        return {path: s for path, (_h, s) in self.setting(table).items()}


EMPTY = HotfixLog((), "")


class _Obj(dict):
    dups: list[str]


def _object_hook(pairs: list[tuple[str, Any]]) -> _Obj:
    obj = _Obj()
    obj.dups = []
    for k, v in pairs:
        if k in obj:
            obj.dups.append(k)
        obj[k] = v
    return obj


def _has_dups(v: Any) -> bool:
    if isinstance(v, dict):
        return bool(getattr(v, "dups", None)) or any(_has_dups(x) for x in v.values())
    if isinstance(v, list):
        return any(_has_dups(x) for x in v)
    return False


def _epoch(text: Any) -> int | None:
    if not isinstance(text, str) or not _AT.fullmatch(text):
        return None
    try:
        when = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(when.timestamp())


def load_hotfixes(path: Path | None) -> HotfixLog:
    if path is None:
        return EMPTY
    path = Path(path)
    if not path.is_file():
        return EMPTY
    name = path.name

    def fail(where: str, problem: str) -> GenError:
        return GenError(f"{name}: {where}: {problem}")

    try:
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text, object_pairs_hook=_object_hook)
    except (OSError, ValueError) as e:
        raise GenError(f"{name}: cannot read: {e}") from e
    if not isinstance(doc, dict):
        raise GenError(f"{name}: expected a JSON object")

    def check_keys(obj: _Obj, where: str, allowed: frozenset[str]) -> None:
        if obj.dups:
            raise fail(f"{where}.{obj.dups[0]}" if where else obj.dups[0], "duplicate key")
        for k in obj:
            if k not in allowed:
                raise fail(f"{where}.{k}" if where else k, "unknown key")

    check_keys(doc, "", frozenset({"hotfixes"}))
    if "hotfixes" not in doc:
        raise fail("hotfixes", "missing")
    if not isinstance(doc["hotfixes"], list):
        raise fail("hotfixes", "must be a list")

    entries: list[Hotfix] = []
    ids: set[str] = set()
    for i, e in enumerate(doc["hotfixes"]):
        at = f"hotfixes[{i}]"
        if not isinstance(e, dict):
            raise fail(at, "expected an object")
        check_keys(e, at, ENTRY_KEYS)
        hid = e.get("id")
        if not isinstance(hid, str) or not hid:
            raise fail(f"{at}.id", "must be a non-empty string")
        if hid in ids:
            raise fail(f"{at}.id", f"duplicate id {hid}")
        ids.add(hid)
        when = _epoch(e.get("at"))
        if when is None:
            raise fail(f"{at}.at", "must be YYYY-MM-DDTHH:MM:SSZ (UTC)")
        source = e.get("source")
        if not isinstance(source, str) or not source:
            raise fail(f"{at}.source", "must be a non-empty string")
        notes = e.get("notes", "")
        if not isinstance(notes, str):
            raise fail(f"{at}.notes", "must be a string")

        raw_sets = e.get("set", [])
        if not isinstance(raw_sets, list):
            raise fail(f"{at}.set", "must be a list")
        sets: list[HotfixSet] = []
        for j, s in enumerate(raw_sets):
            sat = f"{at}.set[{j}]"
            if not isinstance(s, dict):
                raise fail(sat, "expected an object")
            check_keys(s, sat, SET_KEYS)
            p = s.get("path")
            if not isinstance(p, str) or not PATH.fullmatch(p) or p.count(".") != 2:
                raise fail(f"{sat}.path", "must name a field, Table.key.field; record-level paths are "
                                          "not allowed (Table one of Crates, Writs, Rewards, Recipes, Vendor)")
            if matches("Writs.*.rep", p):
                raise fail(f"{sat}.path", "writ rep is derived from its tier; set Rewards.<tier>.rep instead")
            if any(x.path == p for x in sets):
                raise fail(f"{sat}.path", "duplicate in this entry")
            if s.get("value") is None:
                raise fail(f"{sat}.value", "missing")
            if _has_dups(s["value"]):
                raise fail(f"{sat}.value", "duplicate key")
            if s.get("confidence") not in LABELS:
                raise fail(f"{sat}.confidence", "must be C, L or U")
            was = s.get("was")
            if was is not None and not isinstance(was, str):
                raise fail(f"{sat}.was", "must be a string")
            sets.append(HotfixSet(p, s["value"], s["confidence"], was))

        raw_affects = e.get("affects", [])
        if not isinstance(raw_affects, list):
            raise fail(f"{at}.affects", "must be a list")
        for j, pat in enumerate(raw_affects):
            if not isinstance(pat, str) or not _PATTERN.fullmatch(pat):
                raise fail(f"{at}.affects[{j}]", "must be dot-separated names or *")
        if not sets and not raw_affects:
            raise fail(at, "needs set or affects")
        entries.append(Hotfix(hid, when, source, notes, tuple(sets), tuple(raw_affects)))
    return HotfixLog(tuple(entries), text)
