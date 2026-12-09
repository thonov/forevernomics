"""Surgical, ledgered data edits for ingest.

Judges report measurements (`Measured`: "the game shows `value` at data path `path`") and the row 5 rekey
(`HandValue`). The `Editor` compares them with the current data and its ledger, decides what to write,
writes `tools/hand_data.json` and `Data/Overrides.lua` surgically, and keeps one ledger entry per data path so a
second run over the same evidence changes nothing and never revises an edit it made.

Each ledger entry records the id of the latest hotfix (`tools/hotfixes.json`) touching its path when it was
written (`"hotfix"`; a missing key counts as none). When a later hotfix touches the path, the ids differ and
the entry is ignored, as if absent: the value may be measured again and the entry is rewritten.
"""
from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gendata import build as build_mod
from gendata.luaemit import lua_inline
from gendata.model import GenError
from gendata.sources import read_text

from .context import Context

HAND_LABEL = "tools/hand_data.json"
OVERRIDES_LABEL = "Data/Overrides.lua"
DELETE_TEXT = '{"$delete": true}'
MAX_PASSES = 3

_TIERS = ("Journeyman", "Expert", "Artisan")
_HOUSES = ("Alliance", "Horde", "Neutral")


class _Delete:
    def __repr__(self) -> str:
        return "DELETE"


DELETE = _Delete()


@dataclass(frozen=True)
class Measured:
    path: str
    value: Any
    reason: str
    confidence: str = "C"


@dataclass(frozen=True)
class HandValue:
    section: str
    keys: tuple[str, ...]
    value: Any


@dataclass(frozen=True)
class SourceNote:
    section: str
    text: str


def hand_target(path: str) -> tuple[str, tuple[str, ...]] | None:
    """The `tools/hand_data.json` section and keys of a data path, or None when hand data does not hold it."""
    parts = path.split(".")
    if len(parts) != 3:
        return None
    table, key, f = parts
    if table == "Fees" and key in _HOUSES and f == "cut":
        return ("fees", (key, "cut"))
    if table == "AHZones" and key.isascii() and key.isdigit() and f in ("house", "zone", "subzone"):
        return ("ahZones", (key, f))
    if table == "Rewards":
        if (key in _TIERS and f in ("pouchItem", "sealedWrit")) or (key, f) in (
                ("currency", "favorCurrency"), ("silver", "perFavor")):
            return ("rewards", (key, f))
        return None
    if table == "Writs" and key.isascii() and key.isdigit() and f == "faction":
        return ("factionWrits", (key,))
    return None


def _hand_get(doc: dict, section: str, keys: tuple[str, ...]) -> Any:
    sec = doc.get(section)
    node = sec.get("data") if isinstance(sec, dict) else None
    for k in keys:
        if not isinstance(node, dict) or k not in node:
            return None
        node = node[k]
    return node


def _hand_set(doc: dict, section: str, keys: tuple[str, ...], value: Any) -> None:
    node = doc[section]["data"]
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    if value is DELETE:
        node.pop(keys[-1], None)
    else:
        node[keys[-1]] = copy.deepcopy(value)


def _norm(value: Any) -> Any:
    """A value as JSON would hold it (tuples become lists, int keys become str), so `==` matches stored data."""
    return value if value is DELETE else json.loads(json.dumps(value))


def _apply_hand_edit(doc: dict, edit: tuple | SourceNote) -> None:
    """One staged hand edit: ("set", section, keys, value), ("conf", path, label) or a SourceNote."""
    if isinstance(edit, SourceNote):
        sec = doc[edit.section]
        sec["source"] = sec["source"] + " " + edit.text
    elif edit[0] == "set":
        _hand_set(doc, edit[1], edit[2], edit[3])
    else:
        doc["confidence"]["data"][edit[1]] = edit[2]


def _table_key(k: str) -> Any:
    return int(k) if k.isascii() and k.isdigit() else k


def _current(ctx: Context, path: str, hand_doc: dict) -> Any:
    target = hand_target(path)
    if target is not None:
        return _hand_get(hand_doc, *target)
    parts = path.split(".")
    if len(parts) == 3 and parts[0] == "Recipes" and parts[2] in ("yieldMin", "yieldMax", "reagents"):
        spell = _table_key(parts[1])
        name = "yield" if parts[2] == "yieldMin" else parts[2]
        for variants in ctx.tables.get("Recipes", {}).values():
            for v in variants if isinstance(variants, list) else ():
                if isinstance(v, dict) and v.get("spell") == spell:
                    return v.get(name)
        return None
    node: Any = ctx.tables.get(parts[0])
    for k in parts[1:]:
        if not isinstance(node, dict):
            return None
        node = node.get(_table_key(k))
    return node


def current(ctx: Context, path: str) -> Any:
    """The current value at a data path (`None` when absent): hand data for hand paths, else the data tables."""
    return _current(ctx, path, ctx.hand)


def ledger_key(e: Measured | HandValue) -> str:
    if isinstance(e, Measured):
        return e.path
    return "hand:%s.%s" % (e.section, ".".join(e.keys))


def canonical(e: Measured | HandValue) -> str:
    if isinstance(e, Measured):
        return json.dumps({"confidence": e.confidence, "value": e.value}, sort_keys=True)
    if e.value is DELETE:
        return DELETE_TEXT
    return json.dumps(e.value, sort_keys=True)


def render_override(path: str, value: Any, confidence: str, reason: str, seen: dict[str, str]) -> str:
    return '  ["%s"] = { value = %s, confidence = "%s", reason = %s, seen = %s },' % (
        path, lua_inline(value), confidence, lua_inline(reason), lua_inline(seen))


def _shown(value: Any, deleted: bool) -> str:
    return "removed" if deleted else json.dumps(value, sort_keys=True)


def _write(path: Path, text: str, label: str) -> None:
    part = path.with_name(path.name + ".part")
    try:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with part.open("w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            os.replace(part, path)
        finally:
            if part.exists():
                part.unlink()
    except OSError as e:
        raise GenError(f"{label}: cannot write: {e}") from e


def _read(path: Path, label: str) -> str:
    try:
        return read_text(path)
    except OSError as e:
        raise GenError(f"{label}: cannot read: {e}") from e


@dataclass
class _Override:
    row: str
    key: str
    path: str
    value: Any
    confidence: str
    reason: str
    seen: dict[str, str] | None   # None: a new line, its seen still to be filled


class Editor:
    def __init__(self, ctx: Context, paths: Any, ledger_path: Path):
        self.ctx = ctx
        self.paths = paths
        self.ledger_path = Path(ledger_path)
        self.build = ctx.build
        self.conflicts: list[str] = []
        self.dropped: list[tuple[str, str]] = []
        self.written: list[str] = []
        self.rolled_back: list[tuple[str, str]] = []
        self.ledger: dict[str, dict] = {}
        if self.ledger_path.is_file():
            try:
                doc = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise GenError(f"{self.ledger_path.name}: cannot read: {e}") from e
            if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("entries"), dict):
                raise GenError(f"{self.ledger_path.name}: not an ingest ledger (version 1)")
            self.ledger = doc["entries"]
        self._saved = copy.deepcopy(self.ledger)
        self._hand = copy.deepcopy(ctx.hand)      # ctx.hand with every staged hand edit applied
        self._hand_edits: list[tuple] = []        # ("set", section, keys, value) | ("conf", path, c) | SourceNote
        self._overrides: list[_Override] = []
        self._touched: dict[str, str] = {}        # ledger key -> row, for every entry this run added or refined

    # -- staging -------------------------------------------------------------------------------------------

    def _stage_hand(self, edit: tuple | SourceNote) -> None:
        self._hand_edits.append(edit)
        _apply_hand_edit(self._hand, edit)

    def _note(self, section: str, row_id: str) -> None:
        text = f"In-game check {self.build}, row {row_id} (docs/checklists/m1.md)."
        if text not in self._hand[section]["source"]:
            self._stage_hand(SourceNote(section, text))

    def _refines(self, row_id: str, key: str, entry: dict, e: Any) -> bool:
        """A saved `L` measurement of the same row and path, measured again (`L`: a new mean; `C`: now certain).

        A mean moves with every new sample, so it replaces the entry instead of conflicting with it."""
        return (isinstance(e, Measured) and e.confidence in ("L", "C") and key in self._saved
                and key not in self._touched and entry.get("confidence") == "L" and entry.get("row") == row_id
                and entry.get("value") != DELETE_TEXT and not key.startswith("hand:")
                and entry.get("value") != canonical(e)
                # only over ingest's own value: a value edited by hand since then stays a conflict
                and self._stored(e.path) == entry.get("new")
                and self.ctx.label(e.path) == entry.get("confidence"))

    def _stored(self, path: str) -> Any:
        """The value as written: an Overrides.lua line's own value (the generated tables may not be rebuilt yet)."""
        if path in self.ctx.overrides:
            return _norm(self.ctx.overrides[path].value)
        return _norm(_current(self.ctx, path, self._hand))

    def _hotfix(self, e: Measured | HandValue) -> str | None:
        """The id of the latest hotfix touching the edit's path (entries without one count as None)."""
        return self.ctx.hotfixes.latest_id(e.path) if isinstance(e, Measured) else None

    def apply(self, row_id: str, edits: list) -> tuple[list[str], bool]:
        conflicts: list[str] = []
        any_correct = False
        for e in edits:
            key = ledger_key(e)
            c = e.confidence if isinstance(e, Measured) else "C"
            hotfix = self._hotfix(e)
            entry = self.ledger.get(key)
            if entry is not None and entry.get("hotfix") != hotfix:
                entry = None   # written before the latest hotfix touching the path: void, as if absent
            refine = entry is not None and self._refines(row_id, key, entry, e)
            if entry is not None and not refine:
                if entry["value"] == canonical(e):
                    any_correct = any_correct or bool(entry["correct"])
                else:
                    conflicts.append(
                        '%s: ingest set %s (%s) in row %s, the evidence now says %s (%s); to let ingest redo it, '
                        'delete the "%s" entry from %s' % (
                            key, _shown(entry["new"], entry["value"] == DELETE_TEXT), entry["confidence"],
                            entry["row"], _shown(e.value, e.value is DELETE), c, key, self.ledger_path))
                continue
            value = _norm(e.value)
            if isinstance(e, HandValue):
                sec = self._hand.get(e.section)
                if not isinstance(sec, dict) or not isinstance(sec.get("data"), dict) or not e.keys:
                    raise GenError(f"hand_data.json: {key}: no such hand section or key")
                cur = _norm(_hand_get(self._hand, e.section, e.keys))
                same = cur is None if value is DELETE else cur == value
                if same:
                    continue
                self._stage_hand(("set", e.section, e.keys, value))
                self._note(e.section, row_id)
            else:
                target = hand_target(e.path)
                if target is not None and len(target[1]) > 1 and not isinstance(
                        _hand_get(self._hand, target[0], target[1][:-1]), dict):
                    conflicts.append("%s: no hand entry %s.%s; edit it by hand"
                                     % (e.path, target[0], ".".join(target[1][:-1])))
                    continue
                cur = _norm(_current(self.ctx, e.path, self._hand))
                if not (cur == value and self.ctx.label(e.path) == e.confidence):
                    self._stage_measured(row_id, key, e, value, cur, target)
                elif not refine:
                    continue
            old = entry["old"] if refine else cur   # a refinement keeps the value the data had before ingest
            correct = (old is not None) if value is DELETE else old != value
            self.ledger[key] = {
                "value": canonical(e), "old": old,
                "new": None if value is DELETE else copy.deepcopy(value),
                "confidence": c, "correct": correct, "row": row_id, "build": self.build, "hotfix": hotfix,
            }
            self._touched[key] = row_id
            any_correct = any_correct or correct
        self.conflicts.extend(conflicts)
        return conflicts, any_correct

    def _stage_measured(self, row_id: str, key: str, e: Measured, value: Any, cur: Any,
                        target: tuple[str, tuple[str, ...]] | None) -> None:
        if e.path not in self.ctx.overrides and self.ctx.hotfix_set(e.path) is not None:
            # the build applies the hotfix value and label over hand data: only an override beats them. Its `seen`
            # comes from the build's REVIEW and includes hotfix=<value>, so it holds until the hotfix changes.
            self._overrides.append(_Override(row_id, key, e.path, value, e.confidence, e.reason, None))
        elif target is not None:
            if cur != value:
                self._stage_hand(("set", target[0], target[1], value))
            self._stage_hand(("conf", e.path, e.confidence))
            self._note(target[0], row_id)
            self._note("confidence", row_id)
        elif e.path in self.ctx.overrides:
            seen = dict(self.ctx.overrides[e.path].seen)
            self._overrides.append(_Override(row_id, key, e.path, value, e.confidence, e.reason, seen))
        elif cur == value:
            self._stage_hand(("conf", e.path, e.confidence))
            self._note("confidence", row_id)
        else:
            self._overrides.append(_Override(row_id, key, e.path, value, e.confidence, e.reason, None))

    # -- writing -------------------------------------------------------------------------------------------

    def finish(self) -> list[str]:
        """Write the staged edits (hand data, then Overrides.lua, then the ledger); return the written labels.

        If the hand data cannot be written, nothing is written and every entry this run added or refined is
        undone (`rolled_back`). If anything fails after the hand data was written, the entries of this run's
        Overrides.lua edits are undone (`rolled_back`), the ledger is saved for the hand edits already on disk, and
        the error propagates.
        """
        try:
            try:
                self._write_hand()
            except Exception:
                for key, row in list(self._touched.items()):
                    self._undo(key, row)
                raise
            try:
                self._write_overrides()
            except Exception:
                for o in self._overrides:
                    self._undo(o.key, o.row)
                try:
                    self._save_ledger()
                except Exception:   # the original error matters more; the hand edits stay on disk
                    pass
                raise
            self._save_ledger()
        finally:
            self._hand_edits = []
            self._overrides = []
        return list(self.written)

    def _ours(self, key: str) -> bool:
        """The entry was made or refined in this run (a saved entry is otherwise never rewritten or removed)."""
        return key in self._touched

    def _undo(self, key: str, row: str | None = None) -> None:
        """Put a ledger entry of this run back as it was saved (or remove it); a rolled-back one is listed."""
        if not self._ours(key):
            return
        del self._touched[key]
        if key in self._saved:
            self.ledger[key] = copy.deepcopy(self._saved[key])
        else:
            self.ledger.pop(key, None)
        if row is not None:
            self.rolled_back.append((row, key))

    def _write_hand(self) -> None:
        if not self._hand_edits:
            return
        path = Path(self.paths.hand)
        old = _read(path, HAND_LABEL)
        try:
            doc = json.loads(old)
        except ValueError as e:
            raise GenError(f"{HAND_LABEL}: cannot read: {e}") from e
        for edit in self._hand_edits:
            _apply_hand_edit(doc, edit)
        new = json.dumps(doc, indent=2, ensure_ascii=True) + "\n"
        if new != old:
            _write(path, new, HAND_LABEL)
            self.written.append(HAND_LABEL)

    def _write_overrides(self) -> None:
        if not self._overrides:
            return
        path = Path(self.paths.data) / "Overrides.lua"
        old = _read(path, OVERRIDES_LABEL)
        lines = old.split("\n")
        for o in self._overrides:
            if o.seen is None:
                continue
            prefix = '  ["%s"] = ' % o.path
            hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            if len(hits) != 1:
                raise GenError("Data/Overrides.lua: %s: expected one line, found %d" % (o.path, len(hits)))
            lines[hits[0]] = render_override(o.path, o.value, o.confidence, o.reason, o.seen)
        closing = [i for i, line in enumerate(lines) if line == "}"]
        if not closing:
            raise GenError("Data/Overrides.lua: no closing } line for the Overrides table")
        head, tail = lines[:closing[-1]], lines[closing[-1]:]

        new = [o for o in self._overrides if o.seen is None]
        pending = list(new)

        def candidate() -> str:
            added = [render_override(o.path, o.value, o.confidence, o.reason, o.seen or {}) for o in new]
            return "\n".join(head + added + tail)

        last = None
        handled: set[str] = set()
        for _ in range(MAX_PASSES if pending else 0):
            last = build_mod.build(
                sources_file=self.paths.sources, cache=self.paths.cache, data_dir=self.paths.data,
                hand_file=self.paths.hand, verify_hashes=self.paths.verify_hashes, overrides_text=candidate(),
                hotfix_file=self.paths.hotfixes)
            by_path: dict[str, Any] = {}
            for p in last.problems:
                by_path.setdefault(p.path, p)
            handled = set()
            for o in list(pending):
                p = by_path.get(o.path)
                if p is None:
                    continue
                if p.kind == "REVIEW":
                    o.seen = dict(p.seen)
                elif p.kind == "UNKNOWN":
                    self._drop(o, "%s: no source has this path; edit it by hand" % o.path)
                    new.remove(o)
                else:
                    continue
                pending.remove(o)
                handled.add(o.path)
            if not pending or not handled:
                break
        if pending:
            rest = sorted((p for p in last.problems if p.path not in handled), key=lambda p: p.path)
            if rest:
                why = rest[0].text
            else:
                why = next((w for o in pending for w in last.warnings if w.endswith(": " + o.path)),
                           "no problem reported")
            for o in pending:
                self._drop(o, "%s: the build stopped before reaching this path (%s); edit it by hand"
                           % (o.path, why))
                new.remove(o)
        text = candidate()
        if text != old:
            _write(path, text, OVERRIDES_LABEL)
            self.written.append(OVERRIDES_LABEL)

    def _drop(self, o: _Override, conflict: str) -> None:
        self.conflicts.append(conflict)
        self.dropped.append((o.row, conflict))
        self._undo(o.key)

    def _save_ledger(self) -> None:
        if self.ledger == self._saved:
            return
        text = json.dumps({"version": 1, "entries": self.ledger}, indent=1, sort_keys=True, ensure_ascii=True) + "\n"
        _write(self.ledger_path, text, str(self.ledger_path))
        self._saved = copy.deepcopy(self.ledger)
