"""Warlune/forever-waylaid-addon (MIT): crates and writs from `data/catalog.json`.

Raw schema (pinned ref 92c6316f): `metadata.clientBuild`; `crates[]` with
`id, name, tier, level, favor (int or null), options[] {itemId, name, qty}`;
`writs[]` with `id, name, questId, targetId, targetName, qty, rep, level`.
The writ tier is not stored; it follows from `rep`.
"""
from __future__ import annotations

from pathlib import Path

from ..model import SourceData
from .common import Where

NAME = "warlune"
CATALOG = "data/catalog.json"
TIER_BY_REP = {75: "Journeyman", 125: "Expert", 200: "Artisan"}

PROVIDES = {
    "Crates": frozenset({"name", "tier", "level", "favor", "options"}),
    "Writs": frozenset({"name", "quest", "tier", "rep", "item", "qty"}),
}


def load_catalog(root: Path) -> SourceData:
    where = Where(NAME, CATALOG)
    doc = where.load(root)
    meta = where.object_field(doc, "metadata")
    client_build = where.at("metadata").field(meta, "clientBuild")

    crates = {}
    for cid, rec, w in where.records(doc, "crates", "crate", "id"):
        crates[cid] = {
            "name": w.field(rec, "name"),
            "tier": w.field(rec, "tier"),
            "level": w.integer(rec, "level"),
            "favor": w.integer(rec, "favor", nullable=True),
            "options": w.options(rec),
        }

    writs = {}
    for wid, rec, w in where.records(doc, "writs", "writ", "id"):
        rep = w.integer(rec, "rep")
        if rep not in TIER_BY_REP:
            raise w.error(f"unknown rep {rep}")
        writs[wid] = {
            "name": w.field(rec, "name"),
            "quest": w.integer(rec, "questId"),
            "tier": TIER_BY_REP[rep],
            "rep": rep,
            "item": w.integer(rec, "targetId"),
            "qty": w.integer(rec, "qty"),
        }

    return SourceData(NAME, {"Crates": crates, "Writs": writs}, dict(PROVIDES),
                      meta={"clientBuild": client_build})
