"""Warlune/forever-waylaid-addon (MIT): crates and writs from `data/catalog.json`.

Raw schema (pinned ref 92c6316f): `metadata.clientBuild`; `crates[]` with
`id, name, tier, level, favor (int or null), options[] {itemId, name, qty}`;
`writs[]` with `id, name, questId, targetId, targetName, qty, rep, level`.
The writ tier is not stored; it follows from `rep` (before or after the 2026-12-08 hotfix). `rep` itself is
not provided: the build takes it from `Rewards[tier].rep`.

`data/recipes.json` (the cross-check for the wago recipes; fields relied on, from the real file):
`metadata.leaves{<id>: {itemId, vendorCopper?}}` and `recipes{<itemId>: <variant> or [<variant>, ...]}`
where a variant is `{itemId, spellId, profession, outputMin, outputMax, reagents[] {itemId, qty}}`.
`profession` is the profession name ("Mining", "Alchemy", ...) and must equal a `wago.PROFESSIONS`
name. `vendorCopper` is the price of one vendor stack (not one unit). Other fields are ignored.
"""
from __future__ import annotations

from pathlib import Path

from ..model import Recipe, SourceData
from . import wago
from .common import Where

NAME = "warlune"
CATALOG = "data/catalog.json"
RECIPES = "data/recipes.json"
TIER_BY_REP = {75: "Journeyman", 125: "Expert", 200: "Artisan",
               175: "Journeyman", 225: "Expert", 300: "Artisan"}

PROVIDES = {
    "Crates": frozenset({"name", "tier", "level", "favor", "options"}),
    "Writs": frozenset({"name", "quest", "tier", "item", "qty"}),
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


def load_recipes(root: Path, excluded_spells) -> tuple[list[Recipe], SourceData]:
    """Recipes (sorted by spell, excluded spells dropped) and the Vendor source from `data/recipes.json`."""
    where = Where(NAME, RECIPES)
    doc = where.load(root)
    by_name = {name: pid for pid, name in wago.PROFESSIONS.items()}
    entries = where.object_field(doc, "recipes")

    found: dict[int, Recipe] = {}
    for key, value in entries.items():
        variants = value if isinstance(value, list) else [value]
        for i, rec in enumerate(variants):
            label = f"recipe {key}" if not isinstance(value, list) else f"recipe {key}[{i}]"
            w = where.at(label)
            if not isinstance(rec, dict):
                raise w.error("expected an object")
            spell = w.integer(rec, "spellId")
            profession = w.field(rec, "profession")
            if profession not in by_name:
                raise w.error(f"field 'profession' is not a known profession: {profession!r}")
            reagents = []
            for j, r in enumerate(w.list_field(rec, "reagents")):
                rw = where.at(f"{label} reagents[{j}]")
                if not isinstance(r, dict):
                    raise rw.error("expected an object")
                reagents.append((rw.integer(r, "itemId"), rw.integer(r, "qty")))
            if spell in found:
                raise w.error(f"duplicate spell {spell}")
            if spell in excluded_spells:
                continue
            found[spell] = Recipe(spell, w.integer(rec, "itemId"), profession,
                                  w.integer(rec, "outputMin"), w.integer(rec, "outputMax"), tuple(reagents))

    meta = where.object_field(doc, "metadata")
    leaves = where.at("metadata").object_field(meta, "leaves")
    vendor = {}
    for key, leaf in leaves.items():
        lw = where.at(f"leaf {key}")
        if not isinstance(leaf, dict):
            raise lw.error("expected an object")
        if "vendorCopper" in leaf:
            vendor[lw.integer(leaf, "itemId")] = {"price": lw.integer(leaf, "vendorCopper")}
    return ([found[s] for s in sorted(found)],
            SourceData(NAME, {"Vendor": vendor}, {"Vendor": wago.VENDOR_FIELDS}))
