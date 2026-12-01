"""Hand-maintained data (`tools/hand_data.json`): AH zones, fees, reward IDs, faction writs,
vendor list, excluded spells and confidence patterns.

Every section is `{"source": "<provenance>", "data": ...}`. Errors read
`<file name>: <section>: <problem>`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..model import GenError, SourceData

NAME = "hand"
LABELS = ("C", "L", "U")
HOUSES = ("Alliance", "Horde", "Neutral")
PROVIDES = {
    "Rewards": frozenset({"favorCurrency", "perFavor", "pouchItem", "sealedWrit"}),
    "Writs": frozenset({"faction"}),
}


@dataclass(frozen=True)
class HandData:
    source: SourceData
    ah_zones: dict[int, dict]
    fees: dict[str, dict]
    vendor_items: frozenset[int]
    excluded_spells: dict[int, str]
    confidence: dict[str, str]
    text: str


class _Errors:
    def __init__(self, file: str):
        self.file = file

    def __call__(self, section: str, problem: str) -> GenError:
        return GenError(f"{self.file}: {section}: {problem}")


class _Obj(dict):
    """A parsed JSON object that remembers duplicate keys (as key paths) found at or below it."""

    dups: list[tuple[str, ...]]


def _object_hook(pairs: list[tuple[str, Any]]) -> _Obj:
    obj = _Obj()
    obj.dups = []
    for k, v in pairs:
        if k in obj:
            obj.dups.append((k,))
        obj[k] = v
        if isinstance(v, _Obj):
            obj.dups.extend((k, *d) for d in v.dups)
    return obj


def _int(value: Any) -> int | None:
    """An integral JSON number (or integer text) as `int`, else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        # canonical decimal only: no sign, underscores, whitespace or leading zeros
        return int(value) if value.isascii() and value.isdigit() and str(int(value)) == value else None
    return None


def _section(doc: dict, name: str, err: _Errors) -> Any:
    sec = doc.get(name)
    if not isinstance(sec, dict) or "data" not in sec:
        raise err(name, "missing section")
    if not isinstance(sec.get("source"), str) or not sec["source"]:
        raise err(name, "missing source")
    return sec["data"]


def _object(data: Any, name: str, err: _Errors) -> dict:
    if not isinstance(data, dict):
        raise err(name, "data must be an object")
    return data


def _id(key: Any, name: str, err: _Errors) -> int:
    n = _int(key)
    if n is None:
        raise err(name, f"{key}: key must be an integer")
    return n


def load(path: Path) -> HandData:
    path = Path(path)
    err = _Errors(path.name)
    try:
        text = path.read_text(encoding="utf-8")
        doc = json.loads(text, object_pairs_hook=_object_hook)
    except (OSError, ValueError) as e:
        raise GenError(f"{path.name}: cannot read: {e}") from e
    if not isinstance(doc, dict):
        raise GenError(f"{path.name}: expected a JSON object")
    if doc.dups:
        d = doc.dups[0]
        raise GenError(f"{path.name}: {d[0]}: duplicate" if len(d) == 1
                       else f"{path.name}: {d[0]}: {d[-1]}: duplicate")

    ah_zones: dict[int, dict] = {}
    for k, z in _object(_section(doc, "ahZones", err), "ahZones", err).items():
        zid = _id(k, "ahZones", err)
        if not isinstance(z, dict):
            raise err("ahZones", f"{k}: expected an object")
        if z.get("house") != "Neutral":
            raise err("ahZones", f"{k}: house must be Neutral")
        for f in ("zone", "subzone"):
            if not isinstance(z.get(f), str) or not z[f]:
                raise err("ahZones", f"{k}: {f} must be a non-empty string")
        ah_zones[zid] = {"house": "Neutral", "zone": z["zone"], "subzone": z["subzone"]}

    fees: dict[str, dict] = {}
    for house, rec in _object(_section(doc, "fees", err), "fees", err).items():
        if house not in HOUSES:
            raise err("fees", f"{house}: house must be Alliance, Horde or Neutral")
        cut = rec.get("cut") if isinstance(rec, dict) else None
        if isinstance(cut, bool) or not isinstance(cut, (int, float)) or not 0 <= cut < 1:
            raise err("fees", f"{house}: cut must be a number from 0 to below 1")
        fees[house] = {"cut": float(cut)}
    for house in HOUSES:
        if house not in fees:
            raise err("fees", f"{house}: missing")

    rewards: dict[str, dict[str, int]] = {}
    for tier, rec in _object(_section(doc, "rewards", err), "rewards", err).items():
        if not isinstance(rec, dict) or not rec:
            raise err("rewards", f"{tier}: expected a non-empty object")
        out = {}
        for f, v in rec.items():
            n = _int(v)
            if n is None or isinstance(v, str):
                raise err("rewards", f"{tier}: {f} must be an integer")
            out[f] = n
        if set(out) - PROVIDES["Rewards"]:
            raise err("rewards", f"{tier}: unknown field {sorted(set(out) - PROVIDES['Rewards'])[0]}")
        rewards[tier] = out
    for tier in ("Journeyman", "Expert", "Artisan"):
        if set(rewards.get(tier, {})) != {"pouchItem", "sealedWrit"}:
            raise err("rewards", f"{tier}: needs pouchItem and sealedWrit")
    if set(rewards.get("currency", {})) != {"favorCurrency"}:
        raise err("rewards", "currency: needs favorCurrency")
    if set(rewards.get("silver", {})) != {"perFavor"}:
        raise err("rewards", "silver: needs perFavor")

    writs: dict[int, dict] = {}
    for k, faction in _object(_section(doc, "factionWrits", err), "factionWrits", err).items():
        wid = _id(k, "factionWrits", err)
        if faction not in ("Alliance", "Horde"):
            raise err("factionWrits", f"{k}: faction must be Alliance or Horde")
        writs[wid] = {"faction": faction}

    items = _section(doc, "vendorItems", err)
    if not isinstance(items, list):
        raise err("vendorItems", "data must be a list")
    vendor: set[int] = set()
    for v in items:
        n = _int(v)
        if n is None or isinstance(v, str):
            raise err("vendorItems", f"{v!r}: must be an integer")
        if n in vendor:
            raise err("vendorItems", f"{n}: duplicate")
        vendor.add(n)

    excluded: dict[int, str] = {}
    for k, reason in _object(_section(doc, "excludedSpells", err), "excludedSpells", err).items():
        if not isinstance(reason, str) or not reason:
            raise err("excludedSpells", f"{k}: reason must be a non-empty string")
        excluded[_id(k, "excludedSpells", err)] = reason

    confidence: dict[str, str] = {}
    for pat, label in _object(_section(doc, "confidence", err), "confidence", err).items():
        if label not in LABELS:
            raise err("confidence", f"{pat}: must be C, L or U")
        confidence[pat] = label

    tables = {"Rewards": rewards, "Writs": writs}
    source = SourceData(NAME, tables, dict(PROVIDES), partial=frozenset({"Rewards", "Writs"}))
    return HandData(source, ah_zones, fees, frozenset(vendor), excluded, confidence, text)


def _matches(pattern: str, path: str) -> bool:
    p, s = pattern.split("."), path.split(".")
    return len(p) == len(s) and all(a == "*" or a == b for a, b in zip(p, s))


def confidence_for(path: str, patterns: dict[str, str]) -> Literal["C", "L", "U"]:
    """Exact key wins; else the matching pattern with the fewest `*`, ties to the lexically
    first; `*` matches exactly one dot-separated segment; default `C`."""
    if path in patterns:
        return patterns[path]  # type: ignore[return-value]
    hits = sorted((pat.count("*"), pat) for pat in patterns if _matches(pat, path))
    return patterns[hits[0][1]] if hits else "C"  # type: ignore[return-value]
