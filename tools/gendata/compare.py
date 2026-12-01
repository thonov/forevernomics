"""Cross-source comparator: merge, mismatch report, hand overrides, confidence labels."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from .luaemit import lua_inline
from .model import GenError, Key, SourceData, make_path
from .overrides import Override

IGNORED_FIELDS = frozenset({"name"})


@dataclass(frozen=True)
class Problem:
    kind: Literal["MISMATCH", "REVIEW", "UNKNOWN"]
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
) -> Resolved:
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
        if path in settled or not keep[key]:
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
            label = conf_for(fpath)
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
