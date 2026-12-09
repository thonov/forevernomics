"""Cross-source comparator: merge, mismatch report, hand overrides, confidence labels."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Literal

from .luaemit import lua_inline
from .model import GenError, Key, SourceData, make_path
from .overrides import Override

if TYPE_CHECKING:
    from .hotfixes import HotfixLog

IGNORED_FIELDS = frozenset({"name"})
# The advice once a source shows a hotfix value: the entry stays, so its cut-off and the ledger ids under it hold.
CAUGHT_UP = "move the path from set to affects"


@dataclass(frozen=True)
class Problem:
    kind: Literal["MISMATCH", "REVIEW", "UNKNOWN", "HOTFIX"]
    path: str
    text: str
    seen: dict[str, str]
    first_value: Any


@dataclass
class Resolved:
    records: dict[Key, dict] = field(default_factory=dict)
    conf: dict[str, str] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    used: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)


def _text(v: Any) -> str:
    return "nil" if v is None else lua_inline(v)


def _key_order(k: Key) -> tuple:
    return (isinstance(k, str), k)


def _pairs(d: dict[str, str], order: list[str]) -> str:
    names = [n for n in order if n in d] + sorted(n for n in d if n not in order)
    return " ".join("%s=%s" % (n, d[n]) for n in names)


def resolve(
    table: str,
    sources: list[SourceData],
    overrides: dict[str, Override],
    conf_for: Callable[[str], str] = lambda p: "C",
    hotfixes: HotfixLog | None = None,
) -> Resolved:
    """Merge `sources` for `table`, then apply the hotfix log, then `overrides`.

    A hotfixed path takes the hotfix value and label and is never a MISMATCH; its observation map gains
    `hotfix = <value text>`, so an override on it goes to REVIEW until its `seen` includes that.
    A hotfix may add fields, and records in a table no source covers. With `was` given, a source showing
    the hotfix value gives a warning and a source showing neither `was` nor the value a HOTFIX problem.
    """
    out = Resolved()
    order = [s.name for s in sources]
    covering = [s for s in sources if table in s.provides and table not in s.partial]
    partial = [s for s in sources if table in s.partial]

    def recs(s: SourceData) -> dict[Key, dict]:
        return s.tables.get(table, {})

    # 1. Which records exist.
    basis = covering if covering else partial
    keys = sorted({k for s in basis for k in recs(s)}, key=_key_order)
    if covering:
        names = ", ".join(s.name for s in covering)
        known = set(keys)
        dropped_partial = sorted(
            ((k, i, s.name) for i, s in enumerate(partial) for k in recs(s) if k not in known),
            key=lambda t: (_key_order(t[0]), t[1]),
        )
        for k, _i, name in dropped_partial:
            out.warnings.append(
                "ignored %s record %s (no record in %s)" % (name, make_path(table, k), names)
            )

    obs: dict[str, dict[str, str]] = {}
    first: dict[str, Any] = {}
    merged: dict[Key, dict[str, Any]] = {}
    fields_of: dict[Key, list[str]] = {}
    keep: dict[Key, bool] = {}
    mismatches: list[tuple[Key, str]] = []

    for key in keys:
        rpath = make_path(table, key)
        if covering:
            robs = {s.name: ("present" if key in recs(s) else "absent") for s in covering}
            keep[key] = "present" in robs.values()
            if len(set(robs.values())) > 1:
                mismatches.append((key, rpath))
        else:
            robs = {s.name: "present" for s in partial if key in recs(s)}
            keep[key] = True
        obs[rpath] = robs
        first[rpath] = True

        contrib: dict[str, list[tuple[str, Any]]] = {}
        for s in sources:
            rec = recs(s).get(key)
            if rec is None:
                continue
            if table in s.partial:
                names_ = list(rec)
            elif table in s.provides:
                names_ = sorted(s.provides[table])
            else:
                continue
            for f in names_:
                contrib.setdefault(f, []).append((s.name, rec.get(f)))
        merged[key] = {}
        fields_of[key] = sorted(contrib)
        for f in fields_of[key]:
            items = contrib[f]
            fpath = make_path(table, key, f)
            texts = {n: _text(v) for n, v in items}
            obs[fpath] = texts
            nonnull = [v for _n, v in items if v is not None]
            first[fpath] = nonnull[0] if nonnull else None
            if f in IGNORED_FIELDS:
                value = first[fpath]
            else:
                value = items[0][1]
                if len(set(texts.values())) > 1:
                    mismatches.append((key, fpath))
            if value is not None:
                merged[key][f] = value

    # 1b. Hotfixes: privileged values on top of the sources, below the overrides.
    hotfixed: dict[str, str] = {}   # path -> label of the applied hotfix value
    held: set[str] = set()           # paths with a HOTFIX problem (reported once, not as a MISMATCH too)
    for path, (entry, hset) in sorted((hotfixes.setting(table) if hotfixes else {}).items()):
        _t, kpart, f = path.split(".")
        vtext = _text(hset.value)
        key = next((k for k in keys if str(k) == kpart), None)
        if key is None and covering:
            out.problems.append(Problem(
                "HOTFIX", path,
                "HOTFIX %s: hotfix %s sets a field of record %s, which %s do not have"
                % (path, entry.id, make_path(table, kpart), ", ".join(s.name for s in covering)),
                {}, hset.value))
            continue
        now = obs.get(path, {})
        if hset.was is not None:
            odd = {n: t for n, t in now.items() if t not in (hset.was, vtext)}
            if odd:
                out.problems.append(Problem(
                    "HOTFIX", path,
                    "HOTFIX %s: hotfix %s expects was=%s or %s but sources show %s"
                    % (path, entry.id, hset.was, vtext, _pairs(odd, order)),
                    dict(now), hset.value))
                held.add(path)
                continue
            for n in [n for n in order if now.get(n) == vtext]:
                out.warnings.append("hotfix %s %s: value now in %s; %s" % (entry.id, path, n, CAUGHT_UP))
        if key is None:
            key = int(kpart) if kpart.isdigit() else kpart
            keys.append(key)
            rpath = make_path(table, key)
            obs[rpath] = {"hotfix": "present"}
            first[rpath] = True
            keep[key] = True
            merged[key] = {}
            fields_of[key] = []
        if f not in fields_of[key]:
            fields_of[key] = sorted(fields_of[key] + [f])
            first[path] = hset.value
        obs[path] = {**now, "hotfix": vtext}
        merged[key][f] = hset.value
        hotfixed[path] = hset.confidence
    keys.sort(key=_key_order)

    # 2. Overrides.
    settled: set[str] = set()
    prefix = table + "."
    for path in sorted(overrides):
        if not path.startswith(prefix):
            continue
        o = overrides[path]
        settled.add(path)
        now = obs.get(path)
        if now is None:
            out.problems.append(
                Problem("UNKNOWN", path, "UNKNOWN %s (no source has this path)" % path, {}, None)
            )
            continue
        if o.seen != now:
            text = "REVIEW %s seen %s now %s" % (path, _pairs(o.seen, order), _pairs(now, order))
            out.problems.append(Problem("REVIEW", path, text, dict(now), first[path]))
            continue
        rest = path[len(prefix):].split(".")
        if len(rest) == 1 and not isinstance(o.value, bool):
            raise GenError("Data/Overrides.lua: %s: record override value must be true or false" % path)
        out.used.add(path)
        if o.confidence != "C":
            out.conf[path] = o.confidence
        key = next(k for k in keys if str(k) == rest[0])
        if len(rest) == 1:
            keep[key] = bool(o.value)
        elif o.value is None:
            merged[key].pop(rest[1], None)
        else:
            merged[key][rest[1]] = o.value

    # 3. Unresolved mismatches (only for records that survive).
    for key, path in mismatches:
        if path in settled or path in hotfixed or path in held or not keep[key]:
            continue
        text = "MISMATCH %s %s" % (path, _pairs(obs[path], order))
        out.problems.append(Problem("MISMATCH", path, text, dict(obs[path]), first[path]))

    # 4. Confidence without an override, then the final records.
    for key in keys:
        if not keep[key]:
            continue
        out.records[key] = merged[key]
        for f in fields_of[key]:
            fpath = make_path(table, key, f)
            if fpath in overrides:
                continue
            label = hotfixed[fpath] if fpath in hotfixed else conf_for(fpath)
            if label != "C":
                out.conf[fpath] = label
    return out


def stub(problem: Problem) -> str:
    value = "nil" if problem.first_value is None else lua_inline(problem.first_value)
    seen = ", ".join("%s = %s" % (src, lua_inline(v)) for src, v in problem.seen.items())
    seen_text = "{ %s }" % seen if seen else "{}"
    return '  ["%s"] = { value = %s, confidence = "?", reason = "TODO", seen = %s },' % (
        problem.path,
        value,
        seen_text,
    )


def report(problems: list[Problem]) -> str:
    return "\n".join(p.text for p in sorted(problems, key=lambda p: p.path))
